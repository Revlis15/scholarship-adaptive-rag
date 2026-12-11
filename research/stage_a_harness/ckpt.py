"""B0 approval-role isolation and PostgreSQL checkpoint/restore (synthetic only, app venv).

save():   cluster roles + isolated DB (migrations 0001-0008, runtime roles, restrict_connect),
          synthetic allowlist signed with an EPHEMERAL synthetic key (never the owner key),
          approver seals, ELT builds, reader verifies; SQL privilege negatives; verifier negatives;
          pg_dump -Fc (one MVCC snapshot) + roles-only dump; binding record for the checkpoint.
restore(): fresh cluster, restore roles + DB from verified bytes, then open through the serving
          code path (PgRag._verify: SEALED, members, content, policy), live expiry/revocation,
          tamper and unsealed-index negatives."""

import hashlib
import json
import os
import secrets
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from sarag.adapters.blobstore import LocalBlobStore
from sarag.app.pg_rag import IndexBindingError, PgRag
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AdmissionDenied, ApprovalPolicy, generate_key, sign_allowlist, trusted_keys, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.cli import load_pipeline
from sarag.jobs.elt import default_parsers, parser_key, run_elt
from sarag.pipeline.embedding import make_embedder
from sarag.storage.postgres import PgIndexSearch, RagRepository, bootstrap_runtime_roles, connect, index_identity, migrate

ADMIN = os.environ.get("SARAG_TEST_RAG_ADMIN_URL", "")
WORK = Path(os.environ.get("WORK", "/work"))
FIXTURES = Path("/app/fixtures/synthetic")
DB = "sl_b0_synth"
INDEX, UNSEALED, REVOKE_PROBE = "sl26-gcp-b0-synthetic-v1", "sl26-gcp-b0-unsealed-v1", "b0-revoke-probe"
KEY_ID, EPOCH, LABEL, NS, MKEY = "b0-synthetic-ephemeral", 8, "synthetic-b0", "raw/synthetic/", "raw/manifests/b0.json"
DOCS = [("SYN-PDF-1", "pdf/t06_table_ok.pdf", "application/pdf"), ("SYN-PDF-2", "pdf/r3_prose_control.pdf", "application/pdf"),
        ("SYN-HTML-1", "html/t32_lists_complete.html", "text/html")]
ROLE_KINDS = ("app", "rag", "reader", "approver")


def _url(base, **kw):
    return make_conninfo(**(conninfo_to_dict(base) | kw))


def _outcome(fn):
    try:
        fn()
        return "ALLOWED"
    except psycopg.errors.InsufficientPrivilege:
        return "DENIED_PRIVILEGE"
    except AdmissionDenied as e:
        return f"DENIED_{e.code}" if hasattr(e, "code") else "DENIED_ADMISSION"
    except IndexBindingError as e:
        return f"DENIED_{e}"
    except psycopg.OperationalError as e:
        return "DENIED_CONNECT" if "permission denied" in str(e) or "not permitted" in str(e) else f"ERROR_{type(e).__name__}"
    except psycopg.Error as e:
        return f"BLOCKED_{type(e).__name__}"


def harden_cluster():
    """Maintenance databases: runtime roles must not reach postgres/template1 (RESEARCH_ENVIRONMENT
    maintenance-DB control; found open in the first local B0 rehearsal). Superuser access unchanged."""
    with psycopg.connect(ADMIN, autocommit=True) as c:
        for db in ("postgres", "template1"):
            c.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db)))


def _cluster(migrator_pw):
    harden_cluster()
    with psycopg.connect(ADMIN, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname='sl_migrator'").fetchone():
            c.execute(sql.SQL("CREATE ROLE sl_migrator LOGIN CREATEROLE PASSWORD {}").format(sql.Literal(migrator_pw)))
        else:
            c.execute(sql.SQL("ALTER ROLE sl_migrator PASSWORD {}").format(sql.Literal(migrator_pw)))


def _payload(manifest_bytes, index_id, allowlist_id="b0-synthetic", issued=None, expires=None, epoch=EPOCH):
    now = datetime.now(UTC)
    manifest = json.loads(manifest_bytes)
    return {
        "schema": "sarag-elt-allowlist-v2", "allowlist_id": allowlist_id, "corpus_label": LABEL, "corpus_class": "synthetic",
        "namespace": NS, "approval_epoch": epoch,
        "issued_at": (issued or now - timedelta(minutes=5)).isoformat(), "expires_at": (expires or now + timedelta(days=2)).isoformat(),
        "binding": {"manifest_key": MKEY, "manifest_sha256": sha256_hex(manifest_bytes),
                    "pipeline_config_hash": load_pipeline("smoke-hashing").config_hash, "index_id": index_id},
        "parsers": {m: parser_key(a) for m, a in default_parsers().items()},
        "entries": [{"document_id": d["document_id"], "input_ref": d["raw_key"], "sha256": d["sha256"], "mime": d["mime"],
                     "edition": None, "admission": "ADMITTED", "privacy": "APPROVED"} for d in manifest["documents"]],
    }


def save(out: Path):
    ev = {"step": "roles_and_checkpoint_save"}
    mig_pw = secrets.token_hex(24)
    _cluster(mig_pw)
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER sl_migrator TEMPLATE template0").format(sql.Identifier(DB)))
    with psycopg.connect(_url(ADMIN, dbname=DB), autocommit=True) as c:
        c.execute("CREATE EXTENSION vector")
    migrator = _url(ADMIN, dbname=DB, user="sl_migrator", password=mig_pw)
    with connect(migrator) as c:
        c.execute("CREATE TABLE public.web_schema_migrations (name text PRIMARY KEY)")
        ev["postgres"], ev["pgvector"] = c.execute(
            "SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname='vector'").fetchone()
    ev["migrations"] = migrate(migrator)
    roles = {k: f"sl_{k}_b0" for k in ROLE_KINDS}
    pws = {k: secrets.token_hex(24) for k in ROLE_KINDS}
    bootstrap_runtime_roles(migrator, **{f"{k}_role": r for k, r in roles.items()}, **{f"{k}_password": pws[k] for k in ROLE_KINDS},
                            restrict_connect=True)
    urls = {k: _url(ADMIN, dbname=DB, user=roles[k], password=pws[k]) for k in ROLE_KINDS}

    store_root = WORK / "b0store"
    docs = []
    for doc_id, rel, mime in DOCS:
        data = (FIXTURES / rel).read_bytes()
        key = f"raw/synthetic/{Path(rel).name}"
        (store_root / key).parent.mkdir(parents=True, exist_ok=True)
        (store_root / key).write_bytes(data)
        docs.append({"document_id": doc_id, "raw_key": key, "sha256": hashlib.sha256(data).hexdigest(), "mime": mime,
                     "admission": "ADMITTED", "title": doc_id})
    manifest_bytes = json.dumps({"manifest_version": 1, "corpus_label": LABEL, "documents": docs}).encode()
    (store_root / MKEY).parent.mkdir(parents=True, exist_ok=True)
    (store_root / MKEY).write_bytes(manifest_bytes)
    private, public = generate_key()
    keys = trusted_keys(f"{KEY_ID}={public}")
    config = load_pipeline("smoke-hashing")

    def sign(**kw):
        return sign_allowlist(_payload(manifest_bytes, **kw), private, KEY_ID)

    envelope = sign(index_id=INDEX)
    seal_kw = dict(keys=keys, manifest_bytes=manifest_bytes, manifest_key=MKEY, config=config, min_epoch=EPOCH)
    with connect(urls["approver"]) as c:
        approval = approve_seal(c, allowlist_bytes=envelope, index_id=INDEX, **seal_kw)
    owner = verify_allowlist(envelope, keys, corpus_label=LABEL, min_epoch=EPOCH)

    def elt(index_id, allow):
        with connect(urls["rag"]) as c:
            repo = RagRepository(c)
            return run_elt(store=LocalBlobStore(store_root), repo=repo, manifest_key=MKEY, config=config,
                           embedder=make_embedder(config.embedding, {}), index_id=index_id, allowlist=allow,
                           policy=ApprovalPolicy(allow, source=repo, min_epoch=EPOCH), log=lambda *a, **k: None)

    run = elt(INDEX, owner)
    ev["sealed_build"] = {"status": run.status, "index_state": run.index_state, "counts": run.counts,
                          "approval_recorded": approval.recorded, "approval_documents": approval.documents}
    unsealed_env = sign(index_id=UNSEALED, allowlist_id="b0-unsealed")
    try:
        r2 = elt(UNSEALED, verify_allowlist(unsealed_env, keys, corpus_label=LABEL, min_epoch=EPOCH))
        ev["unsealed_build_without_approver"] = {"status": r2.status, "index_state": r2.index_state}
    except Exception as e:  # noqa: BLE001
        ev["unsealed_build_without_approver"] = {"refused": type(e).__name__, "code": getattr(e, "code", str(e)[:120])}

    with connect(urls["reader"]) as c:
        s = PgIndexSearch(c, INDEX)
        reader_ok = (s.state == "SEALED" and s.binding_sha256 == approval.binding_sha256
                     and s.member_digest == s.members_digest_now() and s.content_digest == s.content_digest_now())
        binding = {"index_id": INDEX, "state": s.state, "binding_sha256": s.binding_sha256, "member_digest": s.member_digest,
                   "content_digest": s.content_digest, "model_key": s.model_key, "index_identity": index_identity(s.binding_sha256, s.member_digest),
                   "manifest_sha256": s.binding.get("manifest_sha256"), "pipeline_config_hash": s.binding.get("pipeline_config_hash"),
                   "approval_epoch": s.binding.get("approval_epoch"), "allowlist_id": s.binding.get("allowlist_id"),
                   "chunk_ids_sha256": sha256_hex(canonical_json(sorted(r[0] for r in c.execute(
                       "SELECT c.chunk_id FROM rag.index_members m JOIN rag.chunks c USING(chunk_set_id) WHERE m.index_id=%s", (INDEX,)).fetchall())))}
    ev["reader_verification"] = reader_ok
    serving = PgRag(urls["reader"], INDEX, config)
    ev["serving_open_sealed"] = _outcome(lambda: serving._open())

    # SQL privilege negatives: what each runtime role must not do.
    def as_role(kind, stmt, db=DB):
        def f():
            with psycopg.connect(_url(urls[kind], dbname=db), autocommit=True) as c:
                c.execute(stmt)
        return f
    neg = {
        "elt_insert_seal_approval": as_role("rag", "INSERT INTO rag.seal_approvals DEFAULT VALUES"),
        "elt_update_seal_approval": as_role("rag", "UPDATE rag.seal_approvals SET index_id=index_id"),
        "elt_delete_seal_approval": as_role("rag", "DELETE FROM rag.seal_approvals"),
        "elt_insert_revocation": as_role("rag", "INSERT INTO rag.approval_revocations(kind,value) VALUES('ALLOWLIST','x')"),
        "elt_reopen_sealed_index": as_role("rag", f"UPDATE rag.indexes SET state='BUILDING' WHERE index_id='{INDEX}'"),
        "elt_edit_sealed_chunk_text": as_role("rag", f"UPDATE rag.chunks SET text=text||'x' WHERE chunk_set_id IN (SELECT chunk_set_id FROM rag.index_members WHERE index_id='{INDEX}')"),
        "elt_delete_sealed_members": as_role("rag", f"DELETE FROM rag.index_members WHERE index_id='{INDEX}'"),
        "approver_write_chunks": as_role("approver", "UPDATE rag.chunks SET text=text"),
        "approver_update_seal_approval": as_role("approver", "UPDATE rag.seal_approvals SET index_id=index_id"),
        "approver_delete_seal_approval": as_role("approver", "DELETE FROM rag.seal_approvals"),
        "reader_write_chunks": as_role("reader", "UPDATE rag.chunks SET text=text"),
        "reader_insert_seal_approval": as_role("reader", "INSERT INTO rag.seal_approvals DEFAULT VALUES"),
        "app_read_rag_chunks": as_role("app", "SELECT count(*) FROM rag.chunks"),
        "elt_connect_postgres_db": as_role("rag", "SELECT 1", db="postgres"),
        "reader_connect_postgres_db": as_role("reader", "SELECT 1", db="postgres"),
        "approver_connect_template1": as_role("approver", "SELECT 1", db="template1"),
    }
    ev["sql_privilege_negatives"] = {k: _outcome(f) for k, f in neg.items()}

    # Approval verifier negatives (verifier code unchanged; synthetic keys only).
    other_priv, other_pub = generate_key()
    past = datetime.now(UTC) - timedelta(days=3)
    wrong_model = config.model_copy(update={"embedding": config.embedding.model_copy(update={"revision": "0" * 40})})
    def approver_call(env, **over):
        def f():
            with connect(urls["approver"]) as c:
                approve_seal(c, allowlist_bytes=env, **({**seal_kw, "index_id": INDEX} | over))
        return f
    revoke_env = sign(index_id=INDEX, allowlist_id=REVOKE_PROBE)
    vneg = {
        "expired_approval": lambda: verify_allowlist(sign(index_id=INDEX, issued=past, expires=past + timedelta(days=1)), keys, corpus_label=LABEL, min_epoch=EPOCH),
        "epoch_below_scoped_floor": lambda: verify_allowlist(sign(index_id=INDEX, epoch=7), keys, corpus_label=LABEL, min_epoch=EPOCH),
        "untrusted_signing_key": lambda: verify_allowlist(sign_allowlist(_payload(manifest_bytes, INDEX), other_priv, KEY_ID), keys, corpus_label=LABEL, min_epoch=EPOCH),
        "wrong_model_binding_seal": approver_call(envelope, config=wrong_model),
        "wrong_index_binding_seal": approver_call(envelope, index_id="sl26-gcp-b0-other-v1"),
        "wrong_manifest_binding_seal": approver_call(envelope, manifest_bytes=manifest_bytes + b" "),
        "wrong_model_binding_run": lambda: owner.check_run(manifest_key=MKEY, manifest_sha256=sha256_hex(manifest_bytes), corpus_label=LABEL,
                                                         pipeline_config_hash=wrong_model.config_hash, index_id=INDEX),
        "wrong_index_binding_run": lambda: owner.check_run(manifest_key=MKEY, manifest_sha256=sha256_hex(manifest_bytes), corpus_label=LABEL,
                                                         pipeline_config_hash=config.config_hash, index_id="sl26-gcp-b0-other-v1"),
        "wrong_manifest_binding_run": lambda: owner.check_run(manifest_key=MKEY, manifest_sha256="0" * 64, corpus_label=LABEL,
                                                            pipeline_config_hash=config.config_hash, index_id=INDEX),
    }
    ev["approval_verifier_negatives"] = {k: _outcome(f) for k, f in vneg.items()}
    with connect(migrator) as c:  # revocation is written by the operator role, never by ELT/approver
        rev_writer = "sl_migrator"
        try:
            c.execute("INSERT INTO rag.approval_revocations(kind,value,reason) VALUES('ALLOWLIST',%s,'B0 synthetic revocation probe')", (REVOKE_PROBE,))
        except psycopg.errors.InsufficientPrivilege:
            rev_writer = "postgres(admin)"
            with psycopg.connect(_url(ADMIN, dbname=DB), autocommit=True) as a:
                a.execute("INSERT INTO rag.approval_revocations(kind,value,reason) VALUES('ALLOWLIST',%s,'B0 synthetic revocation probe')", (REVOKE_PROBE,))
    revoked_owner = verify_allowlist(revoke_env, keys, corpus_label=LABEL, min_epoch=EPOCH)
    def revoked_active():
        with connect(urls["rag"]) as c:
            ApprovalPolicy(revoked_owner, source=RagRepository(c), min_epoch=EPOCH).assert_active()
    ev["revocation"] = {"writer": rev_writer, "revoked_allowlist_assert_active": _outcome(revoked_active),
                        "revoked_allowlist_seal": _outcome(approver_call(revoke_env)),
                        "sealed_index_still_active": _outcome(lambda: ApprovalPolicy(owner, source=RagRepository(connect(urls["rag"])), min_epoch=EPOCH).assert_active())}

    # Checkpoint: one consistent MVCC snapshot (pg_dump) + role definitions without passwords.
    ck = WORK / "checkpoint"
    ck.mkdir()
    subprocess.run(["pg_dump", "-Fc", "--create", "-f", str(ck / "db.dump"), _url(ADMIN, dbname=DB)], check=True)
    subprocess.run(["pg_dumpall", "--roles-only", "--no-role-passwords", "-f", str(ck / "roles.sql"), "-d", ADMIN], check=True)
    (ck / "allowlist.synthetic.signed.json").write_bytes(envelope)
    (ck / "manifest.json").write_bytes(manifest_bytes)
    shutil.copytree(store_root / "raw", ck / "raw")
    record = {"checkpoint_kind": "pg_dump_custom_create+roles_only", "database": DB, "postgres": ev["postgres"], "pgvector": ev["pgvector"],
              "migrations": ev["migrations"], "index": binding, "approval_digest": owner.digest, "seal_binding_sha256": approval.binding_sha256,
              "trusted_key": f"{KEY_ID}={public}", "synthetic_private_key_persisted": False, "roles": roles,
              "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ck.iterdir()) if p.is_file()}}
    (ck / "checkpoint.json").write_text(json.dumps(record, indent=1, sort_keys=True), "utf-8")
    ev["checkpoint_record"] = record
    ok = (reader_ok and run.index_state == "SEALED" and ev["serving_open_sealed"] == "ALLOWED"
          and all(v != "ALLOWED" for k, v in ev["sql_privilege_negatives"].items() if k != "app_read_rag_chunks")
          and all(v.startswith("DENIED") for v in ev["approval_verifier_negatives"].values())
          and ev["revocation"]["revoked_allowlist_assert_active"].startswith("DENIED")
          and ev["revocation"]["sealed_index_still_active"] == "ALLOWED"
          and ev["unsealed_build_without_approver"].get("index_state") != "SEALED")
    ev["status"] = "PASS" if ok else "FAIL"
    (out / "b0_roles_checkpoint.json").write_text(json.dumps(ev, indent=1, sort_keys=True, default=str), "utf-8")
    return ok, ck


REVOCATION_POLICY = {
    "ALLOWLIST": "revokes that approval: new ELT runs and seals under it are denied, and an index already "
                 "sealed under it is no longer served (PgRag policy read on every request)",
    "EPOCH_FLOOR": "every approval and sealed index whose approval_epoch is below the floor is denied",
    "unrelated_allowlist": "revoking another allowlist does not affect this sealed index",
    "authority": "the live ledger outside the checkpoint (operator/owner-written object, latest generation); "
                 "the ledger inside a checkpoint is history only and can only be added to (append-only)",
}


def _db_ledger(dbname):
    with psycopg.connect(_url(ADMIN, dbname=dbname)) as c:
        return sorted(tuple(r) for r in c.execute("SELECT kind, value FROM rag.approval_revocations").fetchall())


def restore(ck: Path, out: Path, record: dict, trust: dict, live_ledger: dict, expect_live_revoked: bool = False):
    """trust: authoritative trust anchor read outside the checkpoint ({"keys": [...], "source", "generation", "sha256"}).
    live_ledger: current revocation ledger read outside the checkpoint ({"entries": [...], "source", "generation", "sha256"})."""
    ev = {"step": "checkpoint_restore", "revocation_policy": REVOCATION_POLICY, "expect_live_revoked": expect_live_revoked,
          "trust_anchor": {k: trust[k] for k in ("source", "generation", "sha256")},
          "live_revocation_ledger": {k: live_ledger[k] for k in ("source", "generation", "sha256")} | {"entries": live_ledger["entries"]},
          "object_generations_verified": record.get("_generations_verified")}
    files_ok = all(hashlib.sha256((ck / n).read_bytes()).hexdigest() == h for n, h in record["files"].items())
    ev["bytes_verified"] = files_ok
    if not files_ok:
        (out / "b0_restore.json").write_text(json.dumps({**ev, "status": "FAIL"}, indent=1), "utf-8")
        return False
    harden_cluster()
    subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=0", "-d", ADMIN, "-f", str(ck / "roles.sql")], check=True, capture_output=True)
    subprocess.run(["pg_restore", "--create", "--exit-on-error", "-d", ADMIN, str(ck / "db.dump")], check=True)
    pws = {k: secrets.token_hex(24) for k in ROLE_KINDS}
    mig_pw = secrets.token_hex(24)
    with psycopg.connect(ADMIN, autocommit=True) as c:
        for k, role in record["roles"].items():
            c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(pws[k])))
        c.execute(sql.SQL("ALTER ROLE sl_migrator PASSWORD {}").format(sql.Literal(mig_pw)))
    urls = {k: _url(ADMIN, dbname=DB, user=r, password=pws[k]) for k, r in record["roles"].items()}
    # Trust: only the independent anchor decides. The key named in the checkpoint must be one of its keys.
    anchored = record["trusted_key"] in trust["keys"]
    ev["checkpoint_key_in_trust_anchor"] = anchored
    keys = trusted_keys(",".join(trust["keys"]))
    envelope = (ck / "allowlist.synthetic.signed.json").read_bytes()
    config = load_pipeline("smoke-hashing")
    try:
        owner = verify_allowlist(envelope, keys, corpus_label=LABEL, min_epoch=EPOCH)  # signature + live window + scoped epoch
        ev["signature_and_live_expiry"] = anchored and owner.digest == record["approval_digest"]
        ev["approval"] = {"allowlist_id": owner.payload.allowlist_id, "key_id": owner.key_id, "approval_epoch": EPOCH,
                          "scoped_epoch_floor": EPOCH, "expires_at": str(getattr(owner.payload, "expires_at", None))}
    except AdmissionDenied as e:
        ev["signature_and_live_expiry"] = False
        ev["approval_error"] = getattr(e, "code", str(e))
        (out / "b0_restore.json").write_text(json.dumps({**ev, "status": "FAIL"}, indent=1, default=str), "utf-8")
        return False
    # Revocation: the checkpoint's own ledger is history; the live ledger is applied append-only by the operator role.
    ev["checkpoint_ledger"] = _db_ledger(DB)
    with connect(urls["rag"]) as c:
        ev["revocation_check_checkpoint_ledger_only"] = _outcome(lambda: ApprovalPolicy(owner, source=RagRepository(c), min_epoch=EPOCH).assert_active())
    have = set(ev["checkpoint_ledger"])
    applied = []
    with psycopg.connect(_url(ADMIN, dbname=DB, user="sl_migrator", password=mig_pw), autocommit=True) as m:
        for e in live_ledger["entries"]:
            if (e["kind"], str(e["value"])) not in have:
                m.execute("INSERT INTO rag.approval_revocations(kind,value,reason) VALUES(%s,%s,%s)",
                          (e["kind"], str(e["value"]), e.get("reason", "live ledger")))
                applied.append([e["kind"], str(e["value"])])
    ev["live_entries_applied"] = applied
    ev["ledger_after_apply"] = _db_ledger(DB)
    ev["checkpoint_ledger_preserved"] = set(ev["checkpoint_ledger"]) <= set(ev["ledger_after_apply"])
    with connect(urls["rag"]) as c:
        ev["revocation_check"] = _outcome(lambda: ApprovalPolicy(owner, source=RagRepository(c), min_epoch=EPOCH).assert_active())
    with connect(urls["reader"]) as c:
        s = PgIndexSearch(c, INDEX)
        ev["index_matches_record"] = (s.state == "SEALED" and s.binding_sha256 == record["index"]["binding_sha256"]
                                      and s.member_digest == record["index"]["member_digest"] == s.members_digest_now()
                                      and s.content_digest == record["index"]["content_digest"] == s.content_digest_now()
                                      and index_identity(s.binding_sha256, s.member_digest) == record["index"]["index_identity"])
    ev["serving_open_restored"] = _outcome(lambda: PgRag(urls["reader"], INDEX, config)._open())
    ev["serving_open_unsealed_checkpoint_index"] = _outcome(lambda: PgRag(urls["reader"], UNSEALED, config)._open())
    ev["maintenance_db_connect_after_restore"] = {k: _outcome(lambda u=u: psycopg.connect(_url(u, dbname="postgres")).close()) for k, u in urls.items()}
    ev["reader_write_after_restore"] = _outcome(lambda: psycopg.connect(urls["reader"], autocommit=True).execute("UPDATE rag.chunks SET text=text"))
    # Tamper: an administrator edits one chunk inside the restored DB; the open must refuse it.
    with psycopg.connect(_url(ADMIN, dbname=DB), autocommit=True) as a:
        try:
            a.execute("SET session_replication_role = replica")  # bypass immutability triggers as a superuser would
            a.execute(f"UPDATE rag.chunks SET text = text || ' tampered' WHERE chunk_id = (SELECT c.chunk_id FROM rag.index_members m JOIN rag.chunks c USING(chunk_set_id) WHERE m.index_id='{INDEX}' LIMIT 1)")
            ev["tamper_applied"] = True
        except psycopg.Error as e:
            ev["tamper_applied"] = f"refused:{type(e).__name__}"
    ev["serving_open_after_tamper"] = _outcome(lambda: PgRag(urls["reader"], INDEX, config)._open())
    if expect_live_revoked:  # the live ledger revokes this approval; the checkpoint alone would still allow it
        live_ok = (ev["revocation_check_checkpoint_ledger_only"] == "ALLOWED" and ev["revocation_check"] == "DENIED_DENY_REVOKED"
                   and ev["serving_open_restored"] != "ALLOWED")
    else:
        live_ok = ev["revocation_check"] == "ALLOWED" and ev["serving_open_restored"] == "ALLOWED"
    ev["live_revocation_outcome_as_expected"] = live_ok
    ok = (ev["signature_and_live_expiry"] and live_ok and ev["index_matches_record"] and ev["checkpoint_ledger_preserved"]
          and ev["serving_open_unsealed_checkpoint_index"] != "ALLOWED"
          and ev["reader_write_after_restore"] != "ALLOWED"
          and all(v != "ALLOWED" for v in ev["maintenance_db_connect_after_restore"].values())
          and (ev["tamper_applied"] is True and ev["serving_open_after_tamper"] != "ALLOWED"))
    ev["status"] = "PASS" if ok else "FAIL"
    (out / "b0_restore.json").write_text(json.dumps(ev, indent=1, sort_keys=True, default=str), "utf-8")
    return ok
