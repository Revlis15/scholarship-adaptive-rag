"""Stage A B2 unified experiment runtime (research venv, PYTHONPATH=/app/src:/opt/harness, application network guard on).

One process runs exactly one experiment of 70_STAGE_A_SIGNING_REGISTER (E011S, E011O, E001, E001L, E002R, E004M, E004Q,
E021O, E021H, E021T). It reuses the E000@GCP runtime (e000_gcp.py, unchanged) for trust, catalog, database layout,
staging, the live ledger, checkpoint restore and the synthetic negative suite, and generalises build and query to the
three experiment shapes of the local official runs:
  * fresh build   new chunks and/or new embeddings in a fresh database (E011S, E011O, E001, E004M, E004Q, E021O, E021T);
  * parent reuse  restore the parent GCP checkpoint (pinned), verify the parent approval and index identity under the
                  live ledger, then seal a new index that reuses the parent's chunks and vectors with document embedding
                  forbidden (E001L, E002R from E000@GCP; E021H from E004M@GCP);
  * query mode    dense (exact pgvector scan), bm25 (lexical, k1/b from the signed pipeline), hybrid_rrf (dense 50 +
                  bm25 50, RRF k=60, top 50), exactly as the local runners.
Every binding is a constant in exp_config.py (real) or synthetic_expect.json (synthetic, never the owner key, never a
real digest or index id). No QREL or Gold answers enter this process; rankings carry no judgments.
Prints one JSON line; never prints corpus text, credentials or query text."""

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import traceback
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, process_time
from unittest.mock import patch

import e000_gcp as base  # noqa: E402  (sets HF/TRANSFORMERS offline and CUDA off before torch is imported)
import psycopg  # noqa: E402
from psycopg import sql  # noqa: E402
from psycopg.conninfo import conninfo_to_dict  # noqa: E402

from exp_config import (CORPUS_LABEL, DOCUMENTS, EPOCH, EXPERIMENTS, GOLD_PARSER_KEY, MANIFEST_SHA256, PARENTS, QUERIES,  # noqa: E402
                        STRUCTURE_BLOB, STRUCTURE_PARSER_KEY, derive_config)
from sarag.adapters.blobstore import LocalBlobStore  # noqa: E402
from sarag.adapters.parsers.gold_json import GoldJsonImporter  # noqa: E402
from sarag.contracts.ids import canonical_json, sha256_hex  # noqa: E402
from sarag.jobs.admission import ApprovalPolicy, verify_allowlist  # noqa: E402
from sarag.jobs.approve import approve_seal  # noqa: E402
from sarag.jobs.elt import parser_key, run_elt  # noqa: E402
from sarag.jobs.gold_integration import integration_controls, manifest_bytes  # noqa: E402
from sarag.pipeline.chunkers import Segment, make_chunker  # noqa: E402
from sarag.pipeline.embedding import LocalModelEmbedder  # noqa: E402
from sarag.pipeline.retrieval import rrf  # noqa: E402
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect, index_identity  # noqa: E402

import measurement  # noqa: E402  SA-06
import metadata_guard  # noqa: E402  SA-03
import reranker as RR  # noqa: E402  E041R cross-encoder (Stage B-R1)
import runtime_inputs  # noqa: E402  SA-10
import stage_b_r1 as R1  # noqa: E402  Stage B-R1 gates (RA-01/RA-02/RA-03)
from ledger_freshness import ApprovalNode, FreshnessGate, FreshRevocationSource, LedgerDenied  # noqa: E402  SA-02

HARNESS = Path(__file__).resolve().parent
GATE: FreshnessGate | None = None  # set in main(); every protected step passes it
PARENT_NODE: ApprovalNode | None = None


def policy_source(repo, step):
    """Revocation source for ApprovalPolicy: authoritative-ledger freshness + dependency chain, then the job database."""
    return repo if GATE is None else FreshRevocationSource(repo, GATE, step)


def gate_check(step):
    if GATE is not None:
        GATE.check(step)


class DeadlineExceeded(Exception):
    """§12: the overall task deadline (absolute, set by the driver) would be passed; ``code`` is content-free."""

    def __init__(self, step):
        super().__init__(f"DENY_TASK_DEADLINE: {step}")
        self.code = "DENY_TASK_DEADLINE"


def remaining_s():
    """Seconds left before the driver's absolute run deadline (RUN_DEADLINE_EPOCH); None outside a bounded run."""
    v = os.environ.get("RUN_DEADLINE_EPOCH")
    return None if not v else float(v) - datetime.now(UTC).timestamp()


def bounded(step, cap):
    """Timeout for one bounded protected operation: min(cap, remaining); no operation starts with no budget left."""
    left = remaining_s()
    if left is None:
        return cap
    if left <= 0:
        raise DeadlineExceeded(step)
    return max(1, int(min(cap, left)))
DB = "sl_exp_gcp"
PARENT_FILES = ("checkpoint.json", "db.dump", "roles.sql", "allowlist.signed.json", "manifest.json")
TOP_LEVEL = base.TOP_LEVEL
IDENTITY = ("binding_sha256", "member_digest", "content_digest", "index_identity")


def git_blob(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def structure_parser():
    data = (HARNESS / "gold_structure.py").read_bytes()
    if not (git_blob(data) == STRUCTURE_BLOB):
        raise AssertionError("vendored structural parser differs from commit 1ec2a893")
    from gold_structure import GoldStructuralJsonImporter
    return GoldStructuralJsonImporter


# ---------------------------------------------------------------- expectations (real: constants; synthetic: labelled file)
def expectation(eid, mode, inputs):
    spec = dict(EXPERIMENTS[eid])
    common = {"corpus_label": CORPUS_LABEL, "manifest_sha256": MANIFEST_SHA256, "epoch": EPOCH, "documents": DOCUMENTS,
              "queries": QUERIES}
    if mode == "real":
        if spec["payload_sha256"] is None:  # E041R before the owner-signed payload digest is a reviewed constant
            raise R1.ScopeDenied("DENY_AUTHORIZATION_PENDING", eid)
        scope = {"root_checkpoints": R1.ROOT_CHECKPOINTS, "dev_queries": R1.DEV_QUERIES} if R1.in_scope(eid) else {}
        return spec | common | {"parent_pins": PARENTS.get(spec["parent"])} | scope
    syn = json.loads((inputs / "synthetic_expect.json").read_bytes())
    real = spec
    if not (syn["experiment"] == eid and syn["synthetic"] is True):
        raise AssertionError()
    if not (syn["payload_sha256"] != real["payload_sha256"] and syn["index_id"] != real["index_id"]):
        raise AssertionError()
    if not (syn["allowlist_id"] != real["allowlist_id"] and syn["pipeline_config_hash"] == real["pipeline_config_hash"]):
        raise AssertionError("synthetic runs must use exactly the signed pipeline of the experiment")
    if spec["parent"]:
        pins = syn["parent_pins"]
        if not (pins["payload_sha256"] not in {p["payload_sha256"] for p in PARENTS.values()}):
            raise AssertionError()
        if not (pins["index_id"] not in {p["index_id"] for p in PARENTS.values()}):
            raise AssertionError()
    keep = {k: syn[k] for k in ("payload_sha256", "allowlist_id", "index_id", "manifest_sha256", "corpus_label", "epoch",
                                "documents", "queries")}
    if R1.in_scope(eid):  # synthetic B-R1 fixture: its own synthetic root and query pins, never the real ones
        if set(syn["root_checkpoints"]) & set(R1.ROOT_CHECKPOINTS):
            raise AssertionError()
        keep |= {"root_checkpoints": syn["root_checkpoints"], "dev_queries": syn["dev_queries"]}
    return spec | keep | {"expected_chunks": None, "parent_pins": syn.get("parent_pins")}


def check_inventory(inputs, mode, parent):
    names = {p.relative_to(inputs).as_posix() for p in inputs.rglob("*") if p.is_file()}
    catalog = {f"catalog/{n}" for n in (base.REAL_CATALOG if mode == "real" else {"synthetic_catalog.json"})}
    parent_files = {f"parent/{n}" for n in PARENT_FILES} if parent else set()
    required = TOP_LEVEL | catalog | parent_files
    allowed = required | (base.SYNTHETIC_ONLY if mode == "synthetic" else set())
    corpus = {n for n in names if n.startswith("corpus/")}
    extra = sorted(names - allowed - corpus)
    if extra:
        raise AssertionError(f"unexpected staged inputs: {extra[:5]}")
    if not (required <= names):
        raise AssertionError(f"missing staged inputs: {sorted(required - names)[:5]}")
    if not (all(n.startswith("corpus/sanitized-extended/") and n.endswith(".json") for n in corpus)):
        raise AssertionError("corpus outside namespace")
    return sorted(names)


def controls(inputs, mode, keys, expect, eid):
    """Every binding recomputed from the catalog and compared with the signed payload, the constants and the staged bytes."""
    spec = EXPERIMENTS[eid]
    envelope = (inputs / "approval.signed.json").read_bytes()
    catalog = base.load_catalog(inputs, mode, expect)
    owner = verify_allowlist(envelope, keys, corpus_label=expect["corpus_label"], min_epoch=expect["epoch"])
    p = owner.payload
    if not (owner.digest == expect["payload_sha256"]):
        raise AssertionError("signed payload digest")
    if not (p.allowlist_id == expect["allowlist_id"] and p.approval_epoch == expect["epoch"]):
        raise AssertionError()
    if not (p.corpus_label == catalog.elt_corpus_label == expect["corpus_label"]):
        raise AssertionError()
    if not (p.corpus_class == "research" and p.remote_embedding is None and p.namespace == "sanitized-extended/"):
        raise AssertionError()
    manifest, base_cfg, original = integration_controls(catalog, issued_at=p.issued_at, expires_at=p.expires_at, epoch=expect["epoch"])
    raw_manifest = (inputs / "corpus" / p.binding.manifest_key).read_bytes()
    if not (raw_manifest == manifest_bytes(manifest)):
        raise AssertionError("staged manifest differs from the catalog-derived manifest")
    if not (sha256_hex(raw_manifest) == p.binding.manifest_sha256 == expect["manifest_sha256"]):
        raise AssertionError()
    if not (len(manifest.documents) == expect["documents"] == len(p.entries)):
        raise AssertionError()
    if not (p.entries == original.entries and p.binding.manifest_key == original.binding.manifest_key):
        raise AssertionError()
    parser = structure_parser()(catalog) if spec["parser"] == "structure" else GoldJsonImporter(catalog)
    if not (p.parsers == {"application/json": parser_key(parser)}):
        raise AssertionError("signed parser key")
    if spec["parser"] == "gold":
        if not (p.parsers == original.parsers):
            raise AssertionError()
    if mode == "real":
        if not (parser_key(parser) == (STRUCTURE_PARSER_KEY if spec["parser"] == "structure" else GOLD_PARSER_KEY)):
            raise AssertionError()
    config = derive_config(base.e000_config(base_cfg), eid)
    if not ((inputs / "pipeline.json").read_bytes() == canonical_json(config.model_dump(mode="json"))):
        raise AssertionError("pipeline bytes")
    if not (config.config_hash == p.binding.pipeline_config_hash == expect["pipeline_config_hash"]):
        raise AssertionError()
    if not (config.retrieval.mode == spec["retrieval_mode"] and config.embedding.model_id == spec["model"]["model_id"]):
        raise AssertionError()
    if spec.get("rerank"):  # E041R: the signed pipeline_id carries exactly this image's reranker specification
        if not (spec["rerank"]["spec_sha256"] == RR.check_spec(config.pipeline_id)):
            raise AssertionError()
    if not (p.binding.index_id == expect["index_id"]):
        raise AssertionError()
    owner.check_run(manifest_key=p.binding.manifest_key, manifest_sha256=sha256_hex(raw_manifest), corpus_label=p.corpus_label,
                    pipeline_config_hash=config.config_hash, index_id=p.binding.index_id)
    return {"envelope": envelope, "catalog": catalog, "manifest": manifest, "raw_manifest": raw_manifest, "config": config,
            "owner": owner, "parser": parser}


# ---------------------------------------------------------------- parent checkpoint (pinned) -> verified database
def drop_restored(admin):
    """RA-01 discard: a parent database restored while authority lapsed is dropped before any reader sees it."""
    try:
        with psycopg.connect(admin, autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DB)))
        return "DROPPED"
    except Exception as e:  # noqa: BLE001  the container is discarded anyway; nothing is published (publication gate)
        return f"DROP_FAILED_{type(e).__name__}"


def restore_parent(admin, migrator_pw, inputs, keys, ledger, expect, receipt, owner=None):
    pdir, pins = inputs / "parent", expect["parent_pins"]
    ev = receipt["parent"] = {"experiment": EXPERIMENTS[receipt["experiment"]]["parent"], "state": "STARTED"}
    raw = (pdir / "checkpoint.json").read_bytes()
    rec = json.loads(raw)
    ev["checkpoint_json_sha256"] = sha256_hex(raw)
    if expect.get("root_checkpoints") is not None:  # B-R1 (RA-02): runtime re-check of the root-only parent
        ev["root_parent"] = R1.check_root_record(ev["checkpoint_json_sha256"], rec, roots=expect["root_checkpoints"],
                                                 legacy_policy=os.environ.get("LEGACY_INTEGRITY_POLICY"))
    if pins.get("checkpoint_json_sha256"):
        if not (ev["checkpoint_json_sha256"] == pins["checkpoint_json_sha256"]):
            raise AssertionError("parent checkpoint record differs from the pin")
    if not (rec["approval_digest"] == pins["payload_sha256"] and rec["allowlist_id"] == pins["allowlist_id"]):
        raise AssertionError()
    if not (rec["index"]["index_id"] == pins["index_id"]):
        raise AssertionError()
    for key in IDENTITY:
        if key in pins:
            if not (rec["index"][key] == pins[key]):
                raise AssertionError(f"parent {key}")
    if pins.get("db_dump_sha256"):
        if not (rec["files"]["db.dump"] == pins["db_dump_sha256"]):
            raise AssertionError()
    if not (set(rec["files"]) == set(PARENT_FILES) - {"checkpoint.json"}):
        raise AssertionError()
    # RA-01 / A-02: the parent approval (a control object) is verified first, so the live gate covers child + parent before
    # any protected parent byte is processed (hashing, pg_restore --list, restore).
    parent = verify_allowlist((pdir / "allowlist.signed.json").read_bytes(), keys, corpus_label=expect["corpus_label"],
                              min_epoch=expect["epoch"])
    if not (parent.digest == pins["payload_sha256"] and parent.payload.binding.index_id == pins["index_id"]):
        raise AssertionError()
    if not (parent.payload.binding.pipeline_config_hash == pins["pipeline_config_hash"]):
        raise AssertionError()
    global PARENT_NODE
    PARENT_NODE = ApprovalNode.from_verified(parent)
    if GATE is not None and owner is not None:
        GATE.node = ApprovalNode.from_verified(owner, PARENT_NODE)
    gate_check("parent_verify_pre")  # before the protected parent files are hashed and listed
    for name, digest in rec["files"].items():
        if not (hashlib.sha256((pdir / name).read_bytes()).hexdigest() == digest):
            raise AssertionError(f"parent checkpoint file {name} tampered")
    if not ((pdir / "manifest.json").read_bytes() == (inputs / "corpus" / "sanitized-extended" / "manifest.json").read_bytes()):
        raise AssertionError()
    subprocess.run(["pg_restore", "--list", str(pdir / "db.dump")], check=True, capture_output=True,
                   timeout=bounded("parent_restore_list", 300))
    gate_check("parent_restore_pre")  # before roles, database creation and pg_restore
    subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=0", "-d", admin, "-f", str(pdir / "roles.sql")], check=True, capture_output=True,
                   timeout=bounded("parent_roles", 120))
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER sl_migrator TEMPLATE template0").format(sql.Identifier(DB)))
        c.execute(sql.SQL("REVOKE CONNECT, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DB)))

    def post_restore(step):
        """A-02: every boundary after the restore drops the restored database on denial (or deadline) before re-raising."""
        try:
            gate_check(step)
            bounded(step, 1)
        except (LedgerDenied, DeadlineExceeded):
            ev["state"] = "DISCARDED_AUTHORITY_LAPSED"
            ev["discard_step"] = step
            ev["discard"] = drop_restored(admin)
            raise

    # bounded in-flight restore (RA-01): the restored database is used only if authority is re-verified afterwards
    try:
        subprocess.run(["pg_restore", "--exit-on-error", "-d", base.url_with(admin, dbname=DB), str(pdir / "db.dump")], check=True,
                       capture_output=True, timeout=bounded("parent_restore", int(os.environ.get("RESTORE_TIMEOUT_S", "1800"))))
    except subprocess.TimeoutExpired:
        ev["state"], ev["discard_step"], ev["discard"] = "DISCARDED_RESTORE_TIMEOUT", "parent_restore", drop_restored(admin)
        raise
    post_restore("parent_restore_post")  # immediately after pg_restore, before ANALYZE, passwords or any reader
    # SA-06 / TB-04: a restored database has no planner statistics; without ANALYZE the dense query plan differs from a
    # fresh build (same results, different latency). Analyse before any timed query; recorded in db_state.
    with psycopg.connect(base.url_with(admin, dbname=DB), autocommit=True) as c:
        c.execute(sql.SQL("SET statement_timeout = {}").format(sql.Literal(f"{bounded('parent_analyze', 300)}s")))
        c.execute("ANALYZE")
    ev["analyzed_after_restore"] = True
    post_restore("parent_analyze_post")
    import secrets
    pws = {k: secrets.token_hex(24) for k in rec["roles"]}
    with psycopg.connect(admin, autocommit=True) as c:
        for k, role in rec["roles"].items():
            c.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(pws[k])))
            c.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(DB), sql.Identifier(role)))
    if not (set(rec["roles"]) == set(base.ROLE_KINDS)):
        raise AssertionError()
    urls = {k: base.url_with(admin, dbname=DB, user=r, password=pws[k]) for k, r in rec["roles"].items()}
    migrator = base.url_with(admin, dbname=DB, user="sl_migrator", password=migrator_pw)
    with psycopg.connect(migrator) as c:
        env = c.execute("SELECT current_setting('server_version'), extversion FROM pg_extension WHERE extname = 'vector'").fetchone()
        applied = [r[0] for r in c.execute("SELECT name FROM public.rag_schema_migrations ORDER BY name")]
    if not (env[0].split()[0] == "17.12" and env[1] == "0.8.7" and [m[:4] for m in applied] == [f"000{i}" for i in range(1, 9)]):
        raise AssertionError()
    ev["live_ledger_applied"] = base.apply_live_ledger(migrator, ledger)
    post_restore("parent_reader_open")  # RA-01: live authority immediately before the first reader on the restored data
    from sarag.jobs.admission import AdmissionDenied
    try:
        reader_checks(urls, parent, pins, rec, ev, expect, pdir)
    except (LedgerDenied, AdmissionDenied, DeadlineExceeded):  # A-02: a denial while the reader verifies also drops the DB
        ev["state"], ev["discard_step"], ev["discard"] = "DISCARDED_AUTHORITY_LAPSED", "parent_reader", drop_restored(admin)
        raise
    ev.update({"state": "RESTORED_VERIFIED", "approval_digest": parent.digest, "index": rec["index"],
               "parent_approval_live": "ALLOWED", "roles": rec["roles"], "environment": {"postgres": env[0], "pgvector": env[1]}})
    return urls, migrator, rec["roles"], {"postgres": env[0], "pgvector": env[1], "migrations": applied}, rec


def reader_checks(urls, parent, pins, rec, ev, expect, pdir):
    """The first reader on the restored parent: live approval, SA-03 document integrity, sealed index identity."""
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        source = RagRepository(conn) if GATE is None else FreshRevocationSource(
            RagRepository(conn), FreshnessGate(GATE.path, PARENT_NODE, max_staleness=GATE.max), "parent")
        ApprovalPolicy(parent, source=source, min_epoch=expect["epoch"]).assert_active()  # live ledger applied
        # SA-03: the parent's documents against its signed manifest (the same manifest bytes as this run's)
        expected_docs = metadata_guard.expected_from_manifest((pdir / "manifest.json").read_bytes(), parent.payload.binding.manifest_sha256)
        ev["document_integrity"] = {
            "checkpoint": metadata_guard.check_checkpoint_integrity(
                rec, expected_docs, checkpoint_sha256=ev["checkpoint_json_sha256"],
                legacy_policy=os.environ.get("LEGACY_INTEGRITY_POLICY")),
            **metadata_guard.verify_documents(conn, pins["index_id"], expected_docs)}
        r = PgIndexSearch(conn, pins["index_id"])
        if not (r.state == "SEALED" and r.binding_sha256 == rec["index"]["binding_sha256"]):
            raise AssertionError()
        if not (r.member_digest == r.members_digest_now() == rec["index"]["member_digest"]):
            raise AssertionError()
        if not (r.content_digest == r.content_digest_now() == rec["index"]["content_digest"]):
            raise AssertionError()
        if not (index_identity(r.binding_sha256, r.member_digest) == rec["index"]["index_identity"]):
            raise AssertionError()
        if not (r.binding["pipeline_config_hash"] == pins["pipeline_config_hash"]):
            raise AssertionError()
        chunks = conn.execute("SELECT count(*) FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s",
                              (pins["index_id"],)).fetchone()[0]
    if not (chunks == rec["index"]["chunks"] == pins.get("chunks", chunks)):
        raise AssertionError()


# ---------------------------------------------------------------- build + seal + independent read-back
def read_segments(segments):
    return [Segment(s["text"], s["locator"], s["kind"], tuple(s["section_path"]), tuple(s.get("source_locators") or ()))
            for s in segments]


def build(inputs, work, ctl, keys, urls, ledger, receipt, expect, parent_rec):
    config, owner, catalog, manifest, parser = ctl["config"], ctl["owner"], ctl["catalog"], ctl["manifest"], ctl["parser"]
    binding = owner.payload.binding
    reuse = parent_rec is not None
    ev = receipt["index"] = {"index_id": binding.index_id, "state": "STARTED", "shape": "parent_reuse" if reuse else "fresh"}
    derived = work / "derived"
    derived.mkdir(parents=True)
    store = LocalBlobStore(derived)
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        floor, revoked = repo.revocations()
        ApprovalPolicy(owner, source=policy_source(repo, "stage"), min_epoch=expect["epoch"]).assert_active()
        raw, _ = base.stage(inputs, work / "input", catalog, manifest, ctl["raw_manifest"], owner, repo)
        if reuse:  # the restored document rows are frozen: this run must stage at the parent's raw location
            have = dict(writer.execute("SELECT document_id, raw_uri FROM rag.documents").fetchall())
            want = {d.document_id: raw.uri(d.raw_key) for d in manifest.documents}
            if not (have == want):
                raise AssertionError("parent raw_uri differs from this run's staging location")
            ev["parent_raw_location"] = "MATCHED"
    ev["revocations_at_start"] = {"floor": floor, "revoked": sorted(revoked)}
    with connect(urls["approver"]) as approver:
        approval = approve_seal(approver, allowlist_bytes=ctl["envelope"], keys=keys, manifest_bytes=ctl["raw_manifest"],
                                manifest_key=binding.manifest_key, config=config, index_id=binding.index_id, min_epoch=expect["epoch"])
    if not (approval.recorded and approval.documents == len(catalog.bindings)):
        raise AssertionError()
    timings, failures, new_vectors = {"embedding_milliseconds": []}, [], [0]

    def log(level, event, **fields):
        if event == "embed DONE":
            timings["embedding_milliseconds"].append(fields["ms"])
            new_vectors[0] += fields["vectors"]
        if level in ("ERROR", "WARNING"):
            failures.append({k: v for k, v in fields.items() if k in ("document_id", "step", "reason", "error")})

    model = LocalModelEmbedder(config.embedding)
    before, started, cpu = base.memory(), perf_counter(), process_time()
    kw = dict(store=store, raw_store=raw, manifest_key=binding.manifest_key, config=config, index_id=binding.index_id,
              allowlist=owner, parsers={"application/json": parser}, log=log)
    with connect(urls["rag"]) as writer:
        repo = RagRepository(writer)
        policy = ApprovalPolicy(owner, source=policy_source(repo, "elt_document"), min_epoch=expect["epoch"])  # before every read
        if reuse:  # the parent's chunks and vectors only: any document embedding is a failure
            with patch.object(model, "embed_documents", side_effect=AssertionError("document embedding on parent reuse")) as emb:
                run = run_elt(repo=repo, embedder=model, policy=policy, **kw)
            if not (emb.call_count == 0):
                raise AssertionError("parent reuse embedded documents")
        else:
            run = run_elt(repo=repo, embedder=model, policy=policy, **kw)
    timings["total_elapsed_seconds"] = perf_counter() - started
    timings["process_cpu_seconds"] = process_time() - cpu
    timings["embed_stage_seconds_rounded"] = sum(timings.pop("embedding_milliseconds")) / 1000
    ev.update(run=asdict(run), failures=failures, new_document_vectors=new_vectors[0])
    if not (run.status == "SUCCEEDED" and run.index_state == "SEALED"):
        raise AssertionError("elt run")
    n_docs = len(manifest.documents)
    if not (run.counts["documents:indexed"] == n_docs):
        raise AssertionError()
    if reuse:
        if not (run.counts["chunk:REUSED"] == run.counts["embed:REUSED"] == n_docs and new_vectors[0] == 0):
            raise AssertionError()
    pkey = owner.payload.parsers["application/json"]
    ids, docs, chunk_lengths, token_lengths, scopes = set(), set(catalog.bindings), [], [], {"EXPLICIT": 0, "UNKNOWN": 0}
    count_tokens = config.retrieval.mode != "bm25"  # bm25 loads no model
    with connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        ApprovalPolicy(owner, source=policy_source(RagRepository(conn), "reader_open"), min_epoch=expect["epoch"]).assert_active()
        reader = PgIndexSearch(conn, binding.index_id)
        if not (reader.state == "SEALED" and reader.corpus_label == owner.payload.corpus_label):
            raise AssertionError()
        # SA-03: documents of the sealed index against the signed manifest, at the reader boundary
        ev["document_integrity"] = metadata_guard.verify_documents(
            conn, binding.index_id, metadata_guard.expected_from_manifest(ctl["raw_manifest"], binding.manifest_sha256))
        if not (reader.binding_sha256 == approval.binding_sha256):
            raise AssertionError()
        if not (reader.binding["manifest_sha256"] == binding.manifest_sha256):
            raise AssertionError()
        if not (reader.binding["pipeline_config_hash"] == config.config_hash):
            raise AssertionError()
        if not (reader.binding["namespace"] == owner.payload.namespace):
            raise AssertionError()
        if not (reader.model_key == config.embedding.model_key and reader._dim == config.embedding.dimension):
            raise AssertionError()
        if not (reader.chunking_hash == config.chunking.config_hash):
            raise AssertionError()
        if not (reader.member_digest is not None and reader.member_digest == reader.members_digest_now()):
            raise AssertionError()
        if not (reader.content_digest is not None and reader.content_digest == reader.content_digest_now()):
            raise AssertionError()
        if reuse:  # same chunk sets and vectors as the parent index
            if not (reader.member_digest == parent_rec["index"]["member_digest"]):
                raise AssertionError()
            if not (reader.content_digest == parent_rec["index"]["content_digest"]):
                raise AssertionError()
        registry = {row[0]: row[1:] for row in conn.execute(
            "SELECT d.document_id,d.source_sha256,d.metadata,s.parser_key,m.added_run::text FROM rag.index_members m"
            " JOIN rag.chunk_sets s USING(chunk_set_id) JOIN rag.documents d USING(document_id) WHERE m.index_id=%s", (binding.index_id,))}
        if not (set(registry) == docs and len(registry) == n_docs):
            raise AssertionError()
        chunker = make_chunker(config.chunking)
        for doc in manifest.documents:
            if not (registry[doc.document_id][:3] == (doc.sha256, doc.metadata.model_dump(mode="json", exclude_none=True), pkey)):
                raise AssertionError()
            segments = parser.import_segments((work / "input" / doc.raw_key).read_bytes(), doc.document_id)
            if not (json.loads(store.read(f"parsed/{doc.sha256}/{pkey}.json"))["segments"] == segments):
                raise AssertionError()
            segs = read_segments(segments)
            chunks = chunker.chunk(doc.document_id, pkey, segs)
            expected = {c.chunk_id: c for c in chunks}
            if not (expected and not ids.intersection(expected)):
                raise AssertionError()
            if not (reader.authorize(list(expected), [doc.document_id]) == (set(expected), {doc.document_id})):
                raise AssertionError()
            if not (reader.hydrate(list(expected)) == expected):
                raise AssertionError()
            if config.chunking.strategy == "section_aware":
                for c in chunks:
                    paths = {tuple(segs[a["block_ordinal"]].section_path) for a in c.locators}
                    if not (len(paths) == 1):
                        raise AssertionError("section-aware chunk crosses a section scope")
                    scopes["UNKNOWN" if next(iter(paths))[0] == "section:UNKNOWN" else "EXPLICIT"] += 1
            ids.update(expected)
            chunk_lengths.extend(len(c.text) for c in chunks)
            if count_tokens:
                if model._inner is None:  # parent reuse: load the query model now (needed for the queries anyway)
                    model.embed_query("synthetic tokenizer warmup")
                token_lengths.extend(len(t) for t in model._inner._model.tokenizer(
                    [config.embedding.passage_prefix + c.text for c in chunks], truncation=False)["input_ids"])
        vectors = conn.execute(
            "SELECT e.chunk_id,vector_dims(e.embedding),vector_norm(e.embedding),e.embedding::text FROM rag.chunk_embeddings e"
            " JOIN rag.chunks c USING(chunk_id) JOIN rag.index_members m USING(chunk_set_id) WHERE m.index_id=%s AND e.model_key=%s"
            " ORDER BY e.chunk_id", (binding.index_id, reader.model_key)).fetchall()
        if not (len(vectors) == len(ids) and {v[0] for v in vectors} == ids):
            raise AssertionError()
        dim = config.embedding.dimension
        if not (all(n == dim and math.isfinite(norm) and abs(norm - 1) < 1e-6 for _, n, norm, _ in vectors)):
            raise AssertionError()
        if expect["expected_chunks"] is not None:
            if not (len(ids) == expect["expected_chunks"]):
                raise AssertionError("chunk count differs from the local official run")
        if not reuse:
            inner = model._inner
            if not (inner is not None and inner._model.device.type == "cpu"):
                raise AssertionError()
            if not (new_vectors[0] == len(ids) == inner.embedded_inputs):
                raise AssertionError()
            if not (inner.truncated_inputs == sum(n > config.embedding.max_seq_length for n in token_lengths)):
                raise AssertionError()
            with (work / "chunk_vectors.jsonl").open("w", encoding="utf-8") as out:
                for cid, _, norm, text in vectors:
                    out.write(json.dumps({"chunk_id": cid, "norm": norm, "embedding": json.loads(text)}) + "\n")
        identity = index_identity(reader.binding_sha256, reader.member_digest)
        ev.update({
            "state": "SEALED_VERIFIED", "index_identity": identity, "binding_sha256": reader.binding_sha256,
            "member_digest": reader.member_digest, "content_digest": reader.content_digest, "documents": len(docs), "chunks": len(ids),
            "vectors": len(vectors), "model_key": reader.model_key, "chunking_hash": reader.chunking_hash,
            "manifest_sha256": binding.manifest_sha256, "pipeline_config_hash": config.config_hash, "parser_key": pkey,
            "chunk_ids_sha256": sha256_hex(canonical_json(sorted(ids))), "sanitized_locator_round_trip": "EXACT",
            "section_scopes": scopes if config.chunking.strategy == "section_aware" else None,
            "signature_sha256": sha256_hex(ctl["envelope"]), "owner_payload_sha256": owner.digest, "timing": timings,
            "chunk_characters": base.stats(chunk_lengths), "document_input_tokens": base.stats(token_lengths),
            "truncated_chunks": sum(n > config.embedding.max_seq_length for n in token_lengths) if count_tokens else None,
            "memory_before": before, "memory_after": base.memory(),
            "database_bytes": conn.execute("SELECT pg_database_size(current_database())").fetchone()[0],
        })
    return model, approval


def model_runtime(model, spec):
    """Precision and pooling of the loaded model, against the local official run (E004Q bf16 last-token, others fp32)."""
    if model is None or model._inner is None:
        return None
    import torch
    st = model._inner._model
    dtype = str(next(st.parameters()).dtype)
    pooling = getattr(st[1], "pooling_mode", None)
    out = {"dtype": dtype, "device": st.device.type, "batch_size": model._inner._batch_size, "max_seq_length": st.max_seq_length,
           "torch_threads": torch.get_num_threads(), "pooling_mode": pooling}
    if spec["model"]["model_id"].startswith("Qwen/"):
        if not (dtype == "torch.bfloat16" and pooling == "lasttoken"):
            raise AssertionError("E004Q must run bf16 last-token like local")
    else:
        if not (dtype == "torch.float32"):
            raise AssertionError()
    if not (model._inner._batch_size == 4 and st.max_seq_length == 512):
        raise AssertionError()
    return out


# ---------------------------------------------------------------- query loop (no QREL in this process)
def run_queries(work, urls, record, model, owner, config, queries, expect, expected_docs=None, origin="fresh", scorer=None):
    """``scorer`` (E041R): the cross-encoder; the dense top-50 stays the control and the same 50 chunk IDs are reranked."""
    mode, rcfg = config.retrieval.mode, config.retrieval
    rows, errors = [], []
    if not (scorer is None or mode == "dense"):
        raise AssertionError("E041R reranks the dense candidates only")
    start_cpu, start_wall, before = process_time(), perf_counter(), base.memory()
    with (work / "rankings.jsonl").open("xb") as out, connect(urls["reader"]) as conn:
        conn.execute("SET default_transaction_read_only=on")
        conn.execute("SET enable_indexscan=off")
        conn.execute("SET enable_bitmapscan=off")
        reader = PgIndexSearch(conn, record["index_id"], k1=rcfg.bm25_k1, b=rcfg.bm25_b)
        if not (reader.state == "SEALED" and reader.members_digest_now() == reader.member_digest):
            raise AssertionError()
        if not (reader.content_digest_now() == reader.content_digest == record["content_digest"]):
            raise AssertionError()
        integrity = None if expected_docs is None else metadata_guard.verify_documents(conn, record["index_id"], expected_docs)
        db_profile = measurement.db_state(conn, origin=origin)
        doc_map = dict(conn.execute("SELECT c.chunk_id,c.document_id FROM rag.chunks c JOIN rag.index_members m USING(chunk_set_id)"
                                    " WHERE m.index_id=%s", (record["index_id"],)))
        if not (len(doc_map) == record["chunks"]):
            raise AssertionError()
        depth = min(rcfg.dense_k, len(doc_map))
        if not ((rcfg.dense_k, rcfg.bm25_k, rcfg.rrf_k, rcfg.top_k) == (50, 50, 60, 10)):
            raise AssertionError()
        policy = ApprovalPolicy(owner, source=policy_source(RagRepository(conn), "query"), min_epoch=expect["epoch"])
        policy.assert_active()

        def search(text, clock):
            vec, dense, lexical, fused = None, [], [], []
            if mode in ("dense", "hybrid_rrf"):
                with clock.stage("encode"):
                    vec = model.embed_query(text)
                with clock.stage("dense"):
                    dense = reader.search_dense(vec, rcfg.dense_k)
            if mode in ("bm25", "hybrid_rrf"):
                with clock.stage("lexical"):
                    lexical = reader.search_lexical(text, rcfg.bm25_k)
            if mode == "hybrid_rrf":
                with clock.stage("fusion"):
                    fused = [(h.chunk_id, h.score) for h in rrf({"dense": dense, "bm25": lexical}, rcfg.rrf_k)[:rcfg.dense_k]]
            final = {"dense": dense, "bm25": lexical, "hybrid_rrf": fused}[mode]
            return vec, dense, lexical, fused, final

        def checked(ranked, exact):
            if not (len({cid for cid, _ in ranked}) == len(ranked) and (len(ranked) == depth if exact else len(ranked) <= rcfg.dense_k)):
                raise AssertionError()
            if not (all(math.isfinite(s) and cid in doc_map for cid, s in ranked)):
                raise AssertionError()
            if not (all(a[1] >= b[1] for a, b in zip(ranked, ranked[1:]))):
                raise AssertionError()

        for warm in base.WARMUPS:  # untimed
            r = search(warm, measurement.QueryClock())
            if mode != "bm25":
                if not (len(r[1]) == depth):
                    raise AssertionError()
        qvec = (work / "query_vectors.jsonl").open("w", encoding="utf-8") if mode != "bm25" else None
        for q in queries:
            try:
                clock = measurement.QueryClock()
                with clock.stage("policy_pre"):
                    policy.assert_active()
                vec, dense, lexical, fused, final = search(q["question"], clock)
                if mode != "bm25":
                    checked(dense, True)
                if mode != "dense":
                    checked(lexical, False)
                if mode == "hybrid_rrf":
                    checked(fused, False)
                hits = {cid for leg in (dense, lexical, fused) for cid, _ in leg}
                sources = {doc_map[c] for c in hits}
                with clock.stage("authorize"):
                    granted = reader.authorize(sorted(hits), sorted(sources))
                if not (granted == (hits, sources)):
                    raise AssertionError()
                with clock.stage("policy_post"):
                    policy.assert_active()
                treatment = None
                if scorer is not None:  # E041R: control = this dense ranking; treatment = the same 50 IDs reranked
                    control_latency = clock.record()
                    with clock.stage("rerank"):
                        h0 = perf_counter()
                        texts = {cid: c.text for cid, c in reader.hydrate([cid for cid, _ in dense]).items()}
                        hydrate_ms = (perf_counter() - h0) * 1000
                        treatment = RR.rerank_query(q["question"], dense, texts, scorer.score, gate_check)
                    treatment["timing"]["hydrate_ms"] = hydrate_ms
                    # A-02: the diagnostic tokenization touches protected text, so it is a protected operation with its own
                    # pre/post authorization and a bounded duration (outside the timed rerank stage; result discarded on deny)
                    gate_check("rerank_diag_pre")
                    bounded("rerank_diag", RR.DIAGNOSTIC_MAX_S)
                    d0 = perf_counter()
                    truncated = sum(n > RR.SPEC["max_length"] for n in scorer.pair_lengths(
                        q["question"], [texts[cid] for cid, _ in dense]))
                    diag_s = perf_counter() - d0
                    if diag_s > RR.DIAGNOSTIC_MAX_S:
                        raise RR.RerankIntegrityError("RERANK_DIAGNOSTIC_DEADLINE")
                    gate_check("rerank_diag_post")
                    treatment["pairs_truncated"] = truncated
                    treatment["timing"]["diagnostic_ms"] = diag_s * 1000

                def shape(ranked, key):
                    return [{"chunk_id": cid, "document_id": doc_map[cid], key: s} for cid, s in ranked]

                top = shape(final, "cosine" if mode == "dense" else "score")
                # SA-10: no evaluator label in the runtime row (the evaluator joins labels by qid offline)
                row = {"qid": q["qid"], "status": "OK", "retrieval_mode": mode, "chunk_top50": top,
                       "chunk_top10": top[:rcfg.top_k], "union_chunk_depth": len(hits), "latency_ms": clock.record()}
                if treatment is not None:
                    ranked = [{**r, "document_id": doc_map[r["chunk_id"]]} for r in treatment["chunk_top50"]]
                    if not (reranked_membership_ok(top, ranked)):
                        raise AssertionError()
                    row["control_latency_ms"] = control_latency
                    row["rerank"] = {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": ranked, "chunk_top10": ranked[:rcfg.top_k],
                                     **{k: treatment[k] for k in ("membership_sha256", "pairs", "pairs_truncated", "ties", "timing")}}
                if not (runtime_inputs.ranking_row_is_label_free(row)):
                    raise AssertionError()
                if mode != "dense":
                    row["legs"] = {"dense": shape(dense, "cosine"), "lexical": shape(lexical, "score"), "fused": shape(fused, "score")}
                if model is not None and mode != "bm25":
                    row["query_tokens_before_truncation"] = len(model._inner._model.tokenizer(
                        [config.embedding.query_prefix + q["question"]], truncation=False)["input_ids"][0])
                rows.append(row)
                out.write(canonical_json(row) + b"\n")
                out.flush()
                if qvec:
                    qvec.write(json.dumps({"qid": q["qid"], "embedding": [float(x) for x in vec]}) + "\n")
            except Exception as error:
                errors.append(f"{q['qid']}:{type(error).__name__}")
                failed = {"qid": q["qid"], "status": "FAILED", "failure_type": type(error).__name__}
                if getattr(error, "code", None):  # pre-registered integrity/authority code (no text)
                    failed["failure_code"] = error.code
                out.write(canonical_json(failed) + b"\n")
                raise
        if qvec:
            qvec.close()
    if scorer is not None:
        gate_check("rerank_complete")  # RA-01: authority after the last batch, before the summary is written
    elapsed, cpu = perf_counter() - start_wall, process_time() - start_cpu
    toks = [r["query_tokens_before_truncation"] for r in rows if "query_tokens_before_truncation" in r]
    keys = (*measurement.STAGES, "search_legs", "total")
    lat = {k: base.stats([r["latency_ms"][k] for r in rows if r["latency_ms"][k] is not None]) for k in keys
           if any(r["latency_ms"][k] is not None for r in rows)}
    return {"status": "COMPLETED" if len(rows) == expect["queries"] and not errors else "INCOMPLETE", "retrieval_mode": mode,
            "expected": expect["queries"], "successful": len(rows), "failed": errors, "warmups_untimed": len(base.WARMUPS),
            "latency_ms": lat, "measurement_contract": measurement.CONTRACT, "db_state": db_profile,
            "document_integrity": integrity,
            "query_input_tokens": base.stats(toks), "truncated_queries": sum(n > 512 for n in toks),
            "lexical_shortfalls_at_50": sum(len(r["legs"]["lexical"]) < 50 for r in rows) if mode != "dense" else None,
            "lexical_shortfalls_at_10": sum(len(r["legs"]["lexical"]) < 10 for r in rows) if mode != "dense" else None,
            "wall_seconds": elapsed, "cpu_seconds": cpu, "memory_before": before, "memory_after": base.memory(),
            "query_mode": {"dense": "pgvector exact cosine, index/bitmap scans disabled, tie by chunk ID",
                           "bm25": "PgIndexSearch.search_lexical k1=1.2 b=0.75, top 50",
                           "hybrid_rrf": "dense 50 + bm25 50, RRF k=60, top 50"}[mode] + ", sequential, warm model",
            "rerank": None if scorer is None else rerank_summary(rows),
            "peak_rss_kb": peak_rss_kb(),
            "qrel_in_runtime": False}


def peak_rss_kb():
    try:
        import resource  # Linux runtime; absent on the Windows unit-test host
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    except ImportError:
        return None


def reranked_membership_ok(control, treatment):
    """Exact candidate identity between the branches: same 50 chunk IDs (and documents), no addition/removal/replacement."""
    a = {(c["chunk_id"], c["document_id"]) for c in control}
    b = {(c["chunk_id"], c["document_id"]) for c in treatment}
    return len(control) == len(treatment) == len(a) == len(b) and a == b


def rerank_summary(rows):
    pairs = sum(r["rerank"]["pairs"] for r in rows)
    trunc = sum(r["rerank"]["pairs_truncated"] for r in rows)
    timing = {k: base.stats([r["rerank"]["timing"][k] for r in rows]) for k in
              ("tokenize_ms", "inference_ms", "sort_ms", "authorize_ms", "hydrate_ms")}
    return {"spec_sha256": RR.SPEC_SHA256, "queries": len(rows), "pairs": pairs, "pairs_truncated": trunc,
            "pairs_truncated_share": trunc / pairs if pairs else None,
            "truncation_material": bool(pairs) and trunc / pairs > 0.05, "ties": sum(r["rerank"]["ties"] for r in rows),
            "batches": sum(r["rerank"]["timing"]["batches"] for r in rows), "timing_ms": timing,
            "control_total_ms": base.stats([r["control_latency_ms"]["total"] for r in rows]),
            "treatment_total_ms": base.stats([r["latency_ms"]["total"] for r in rows]),
            "membership_identical_all_queries": len(rows) > 0}  # asserted per row (rerank_query + reranked_membership_ok)


# ---------------------------------------------------------------- checkpoint export (one MVCC snapshot)
def export_checkpoint(admin, ck, roles, record, owner, approval, ctl, trusted, eid, parent_rec):
    ck.mkdir()
    subprocess.run(["pg_dump", "-Fc", "--create", "-f", str(ck / "db.dump"), base.url_with(admin, dbname=DB)], check=True)
    subprocess.run(["pg_dumpall", "--roles-only", "--no-role-passwords", "-f", str(ck / "roles.sql"), "-d", admin], check=True)
    (ck / "allowlist.signed.json").write_bytes(ctl["envelope"])
    (ck / "manifest.json").write_bytes(ctl["raw_manifest"])
    rec = {"checkpoint_kind": "pg_dump_custom_create+roles_only", "database": DB, "roles": roles, "experiment": eid,
           "index": {k: record[k] for k in ("index_id", "binding_sha256", "member_digest", "content_digest", "index_identity",
                                            "chunk_ids_sha256", "chunks")},
           "approval_digest": owner.digest, "allowlist_id": owner.payload.allowlist_id, "seal_binding_sha256": approval.binding_sha256,
           "pipeline_config_hash": ctl["config"].config_hash, "trusted_key_ids": sorted(trusted),
           "document_integrity": {k: record["document_integrity"][k] for k in ("version", "digest")},
           "parent": None if parent_rec is None else {"approval_digest": parent_rec["approval_digest"], "index": parent_rec["index"]},
           "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ck.iterdir())}}
    (ck / "checkpoint.json").write_text(json.dumps(rec, indent=1, sort_keys=True), "utf-8")
    return rec


def load_reranker(receipt):
    """E041R scorer from the HF cache view staged by the driver (pinned revision); load and synthetic warm-up timed apart."""
    from models import PASSAGES, QUERIES  # invented text only
    snap = Path(os.environ["HF_HOME"]) / "hub" / f"models--{RR.MODEL_ID.replace('/', '--')}" / "snapshots" / RR.REVISION
    scorer = RR.CrossEncoderScorer(snap)
    t0, timing = perf_counter(), {"tokenize_ms": 0.0, "inference_ms": 0.0}
    for qtext in QUERIES[:2]:
        scorer.score(qtext, PASSAGES[:RR.SPEC["batch_size"]], timing)
    receipt["reranker_runtime"] = {**scorer.runtime(), "warmup_seconds": perf_counter() - t0, "warmup_batches": 2,
                                   "warmup_text": "synthetic (models.PASSAGES/QUERIES)"}
    return scorer


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", choices=sorted(EXPERIMENTS), required=True)
    ap.add_argument("--mode", choices=("real", "synthetic"), required=True)
    ap.add_argument("--inputs", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--phase", choices=("run", "restore"), default="run")
    ap.add_argument("--checkpoint", type=Path)
    args = ap.parse_args()
    if args.phase == "restore":
        return restore_main(args)
    if not __debug__:
        raise AssertionError()
    admin = os.environ["E000_ADMIN_URL"]
    if not (conninfo_to_dict(admin)["host"] == "127.0.0.1"):
        raise AssertionError()
    eid, spec = args.exp, EXPERIMENTS[args.exp]
    receipt = {"status": "STARTED", "experiment": eid, "mode": args.mode, "harness": "b2-unified", "candidate": base.CANDIDATE,
               "structure_parser_blob": STRUCTURE_BLOB if spec["parser"] == "structure" else None,
               "started_at": datetime.now(UTC).isoformat(), "runtime_profile": base.pin_cpu()}
    try:
        scoped = R1.assert_route("exp", eid)  # re-checked in the subprocess (declared scope must match the experiment)
        receipt["scope"] = R1.SCOPE if scoped else None
        if scoped and not os.environ.get("LEDGER_STATE"):
            raise LedgerDenied("DENY_LEDGER_UNAVAILABLE", "B-R1 requires the live authority monitor")
        expect = expectation(eid, args.mode, args.inputs)
        receipt["expect"] = {k: expect[k] for k in ("payload_sha256", "allowlist_id", "index_id", "pipeline_config_hash", "parent",
                                                     "retrieval_mode", "parser", "expected_chunks")}
        receipt["input_inventory"] = check_inventory(args.inputs, args.mode, spec["parent"])
        keys, trusted = base.load_trust(args.inputs, args.mode)
        receipt["trust_anchor_keys"] = trusted
        ledger = json.loads((args.inputs / "ledger.json").read_bytes())
        if not (ledger.get("schema") == "sl26-revocation-ledger-v1"):
            raise AssertionError()
        receipt["live_ledger_entries"] = ledger["entries"]
        ctl = controls(args.inputs, args.mode, keys, expect, eid)
        receipt["controls"] = "VERIFIED"
        global GATE
        if os.environ.get("LEDGER_STATE"):  # SA-02: driver-side authoritative ledger monitor
            GATE = FreshnessGate(Path(os.environ["LEDGER_STATE"]), ApprovalNode.from_verified(ctl["owner"]),
                                 max_staleness=float(os.environ.get("LEDGER_MAX_STALENESS_S", "60")))
            GATE.check("controls")
        # SA-10: the runtime sees qid/question only; Stage B objects must carry nothing else
        if scoped:  # RA-03: mandatory strict contract with the image-pinned digest and qid set; no fallback
            queries = R1.load_dev_queries(args.inputs / "queries.jsonl", expect["dev_queries"])
        elif os.environ.get("RUNTIME_QUERIES_STRICT") == "1":
            queries = runtime_inputs.load_runtime_queries(args.inputs / "queries.jsonl", expect["queries"])
        else:  # historical Stage A object (qid/question/groups): project before anything reaches the runtime
            queries = [{"qid": r["qid"], "question": r["question"]} for r in base.load_queries(args.inputs, expect)]
        receipt["runtime_query_fields"] = sorted({k for q in queries for k in q})
        receipt["host_profile"] = measurement.host_profile()
        migrator_pw = base.setup_cluster(admin)
        if spec["parent"]:
            urls, migrator, roles, environment, parent_rec = restore_parent(admin, migrator_pw, args.inputs, keys, ledger, expect, receipt,
                                                                            owner=ctl["owner"])
            if GATE is not None:  # from here on the child depends on its parent's approval as well
                GATE.node = ApprovalNode.from_verified(ctl["owner"], PARENT_NODE)
        else:
            urls, migrator, roles, environment = base.setup_db(admin, migrator_pw, DB)
            receipt["live_ledger_applied"] = base.apply_live_ledger(migrator, ledger)
            parent_rec = None
        receipt["environment"] = environment
        model, approval = build(args.inputs, args.work, ctl, keys, urls, ledger, receipt, expect, parent_rec)
        query_model = None if ctl["config"].retrieval.mode == "bm25" else model
        gate_check("inference")
        scorer = None
        if spec.get("rerank"):  # E041R: pinned local snapshot only (verified file by file before loading)
            scorer = load_reranker(receipt)
            gate_check("rerank_model_ready")
        expected_docs = metadata_guard.expected_from_manifest(ctl["raw_manifest"], ctl["owner"].payload.binding.manifest_sha256)
        receipt["inference"] = run_queries(args.work, urls, receipt["index"], query_model, ctl["owner"], ctl["config"], queries, expect,
                                           expected_docs=expected_docs, origin="parent_restored" if parent_rec else "fresh",
                                           scorer=scorer)
        if not (receipt["inference"]["status"] == "COMPLETED"):
            raise AssertionError()
        receipt["model_runtime"] = model_runtime(query_model, spec)
        ck = args.work / "checkpoint"
        gate_check("checkpoint_export")
        if scoped and args.mode == "real":  # RA-02/§9: B-R1 creates no checkpoint; its outputs can never become a parent
            receipt["checkpoint"] = {"status": "NOT_EXPORTED_BY_SCOPE", "scope": R1.SCOPE}
        else:  # synthetic B-R1 keeps a container-local checkpoint for the negative suite only (never published in scope)
            receipt["checkpoint"] = export_checkpoint(admin, ck, roles, receipt["index"], ctl["owner"], approval, ctl, trusted, eid,
                                                      parent_rec)
        if args.mode == "synthetic":
            t = (ctl["envelope"], ctl["catalog"], ctl["manifest"], ctl["raw_manifest"], ctl["config"], ctl["owner"])
            # The unsealed-index negative builds with the experiment's signed parser (structural for E001/E021T).
            with patch.object(base, "GoldJsonImporter", type(ctl["parser"])):
                receipt["negatives"], neg_ok = base.negatives(args.inputs, keys, t, urls, admin, expect, receipt["index"],
                                                              ctl["config"], ck, receipt["checkpoint"], keys)
            if not neg_ok:
                raise AssertionError("negative suite")
        receipt["status"] = "EXP_INFERENCE_COMPLETED"
    except Exception as error:  # failure receipt: type and location only
        tb = traceback.extract_tb(error.__traceback__)[-1]
        receipt.update(status="STOPPED_BEFORE_COMPLETION", error_type=type(error).__name__,
                       error_location=f"{Path(tb.filename).name}:{tb.lineno}", error_detail=str(error)[:200])
    finally:
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        receipt["freshness_checks"] = None if GATE is None else GATE.checks
        base.save(args.out / "exp_receipt.json", receipt)
    print(json.dumps({"exp": eid, "status": receipt["status"], "error": receipt.get("error_type"), "where": receipt.get("error_location")}))
    return 0 if receipt["status"] == "EXP_INFERENCE_COMPLETED" else 1


def restore_main(args):
    """New execution: restore the experiment checkpoint (downloaded by pinned generation), apply the live ledger, open it
    through the serving path. If the live ledger revokes this approval: checkpoint-only ALLOWED, live DENIED."""
    from sarag.pipeline.config import PipelineConfig
    eid = args.exp
    R1.assert_route("exprestore", eid)  # RA-01: code-level exclusion of the standalone restore route in the B-R1 scope
    admin = os.environ["E000_ADMIN_URL"]
    rec_raw = (args.checkpoint / "checkpoint.json").read_bytes()
    rec = json.loads(rec_raw)
    ev = {"experiment": eid, "mode": args.mode, "checkpoint_json_sha256": sha256_hex(rec_raw)}
    try:
        expect = expectation(eid, args.mode, args.inputs)
        keys, trusted = base.load_trust(args.inputs, args.mode)
        ledger = json.loads((args.inputs / "ledger.json").read_bytes())
        if not (ledger.get("schema") == "sl26-revocation-ledger-v1"):
            raise AssertionError()
        config = PipelineConfig.model_validate_json((args.inputs / "pipeline.json").read_bytes())
        if not (config.config_hash == expect["pipeline_config_hash"] == rec["pipeline_config_hash"]):
            raise AssertionError()
        if not (rec["experiment"] == eid and rec["approval_digest"] == expect["payload_sha256"]):
            raise AssertionError()
        if not (rec["index"]["index_id"] == expect["index_id"] and rec["allowlist_id"] == expect["allowlist_id"]):
            raise AssertionError()
        ev.update({"trust_anchor_keys": trusted, "live_ledger_entries": ledger["entries"]})
        with psycopg.connect(admin, autocommit=True) as c:
            import secrets
            c.execute(sql.SQL("CREATE ROLE sl_migrator LOGIN CREATEROLE PASSWORD {}").format(sql.Literal(secrets.token_hex(24))))
        expected_docs = metadata_guard.expected_from_manifest((args.checkpoint / "manifest.json").read_bytes(), expect["manifest_sha256"])
        ev["document_integrity_checkpoint"] = metadata_guard.check_checkpoint_integrity(
            rec, expected_docs, checkpoint_sha256=ev["checkpoint_json_sha256"],
            legacy_policy=os.environ.get("LEGACY_INTEGRITY_POLICY"))

        def documents_before_open(dbname):  # SA-03 / D-4C: before any approval check or reader open on the restored DB
            with psycopg.connect(base.url_with(admin, dbname=dbname)) as c:
                ev["document_integrity"] = metadata_guard.verify_documents(c, rec["index"]["index_id"], expected_docs)

        ev.update(base.restore_check(admin, args.checkpoint, rec, keys, ledger, expect, config, "sl_exp_restored", False,
                                     before_open=documents_before_open))
        revoked = any(e["kind"] == "ALLOWLIST" and e["value"] == rec["allowlist_id"] for e in ledger["entries"])
        if revoked:
            ok = (ev["checkpoint_ledger_only"] == "ALLOWED" and ev["live_policy"] == "DENIED_DENY_REVOKED"
                  and ev["serving_open"] == "DENIED_INDEX_APPROVAL_REVOKED")
        else:
            ok = ev["live_policy"] == "ALLOWED" and ev["serving_open"] == "ALLOWED"
        ok = ok and ev["signature_live_window"] and ev["identity_matches"]
        ev["live_ledger_revokes_this_approval"] = revoked
        ev["status"] = "PASS" if ok else "FAIL"
    except Exception as error:  # noqa: BLE001
        tb = traceback.extract_tb(error.__traceback__)[-1]
        ev.update(status="FAIL", error_type=type(error).__name__, error_location=f"{Path(tb.filename).name}:{tb.lineno}",
                  error_detail=str(error)[:200])
    base.save(args.out / "exp_restore.json", ev)
    print(json.dumps({"exp_restore": ev["status"], "exp": eid, "error": ev.get("error_type")}))
    return 0 if ev["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
