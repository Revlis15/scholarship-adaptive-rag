"""OPS-01 local rehearsal (Stage B). Disposable PostgreSQL 17 + pgvector on 127.0.0.1:55440.

Reproduces the GCP dev state of scholarlens_synth (RAG migration 0001 applied by 9e3934a, Phase 7
index dev-synthetic-phase7, web migrations, web data) with the Cloud SQL role topology, then runs
the OPS-01 sequence with e50dce2, with failure injection, backup/restore and reconcile.
Synthetic fixtures only; local passwords are random throwaway values of this container.

    python rehearse.py <phase> ...     phases: setup prestate backup migrate checks seal restore
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psycopg

S = Path(__file__).resolve().parent
EV = S / "evidence"
EV.mkdir(exist_ok=True)
STORE = S / "store"
KEYS = S / "keys"
WT = Path(r"D:\VSC\Đồ án 2026\ScholarLens-Dev")
OLD, NEW = S / "old", S / "new"
CONTAINER = "sl-ops01-rehearsal"
HOST = "127.0.0.1:55440"
# Throwaway passwords of the disposable container: generated on the first run and kept next to the
# script (passwords.local.json, never committed), so no credential literal lives in this file.
_PW_FILE = S / "passwords.local.json"
if not _PW_FILE.exists():
    _roles = ("postgres", "sl_migrator", "sl_synth_app", "sl_synth_rag", "sl_synth_reader", "sl_synth_replay",
              "sl_synth_approver", "sl_app", "sl_rag")
    _PW_FILE.write_text(json.dumps({r: secrets.token_urlsafe(18) for r in _roles}), "utf-8")
PW = json.loads(_PW_FILE.read_text("utf-8"))
SYN, MAIN, RESTORE = "scholarlens_synth", "scholarlens", "scholarlens_synth_restore"
OLD_INDEX, NEW_INDEX = "dev-synthetic-phase7", "dev-synthetic-v2-e50dce2"
MANIFEST_KEY = "raw/manifests/dev-synthetic-phase7.json"
ALLOWLIST_KEY = f"raw/manifests/{NEW_INDEX}.allowlist.json"
KEY_ID = "rehearsal-owner"


if (S / "reader_pw.txt").exists():  # after the rotation phase
    PW["sl_synth_reader"] = (S / "reader_pw.txt").read_text("utf-8")


def url(user: str, db: str) -> str:
    return f"postgresql://{user}:{PW[user]}@{HOST}/{db}"


def log(step: str, ok: bool, **detail) -> None:
    rec = {"t": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "step": step, "ok": ok, **detail}
    line = json.dumps(rec, ensure_ascii=False, default=str)
    print(line)
    with open(EV / "rehearsal.jsonl", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def clean_env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SARAG_", "GEMINI_", "OPENAI_", "APP_PW", "RAG_PW", "READER_PW", "REPLAY_PW", "APPROVER_PW"))}
    env.update(extra)
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run(cmd: list[str], env: dict[str, str], cwd: Path | None = None) -> tuple[int, str, str]:
    p = subprocess.run(cmd, env=env, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout.strip(), p.stderr.strip()[-600:]


def job(tree: Path, args: list[str], **env: str) -> tuple[int, str, str]:
    return run([str(tree / ".venv/Scripts/sarag-job.exe"), *args], clean_env(**env))


def sql(u: str, db: str, q: str, *p, fetch: bool = True):
    with psycopg.connect(url(u, db), autocommit=True) as c:
        cur = c.execute(q, p)
        return cur.fetchall() if fetch and cur.description else None


def try_sql(u: str, db: str, q: str, *p) -> str:
    try:
        sql(u, db, q, *p)
        return "OK"
    except psycopg.Error as e:
        return e.sqlstate or type(e).__name__


def probe(tree: Path, index: str, db: str = SYN) -> dict:
    code, out, err = run([str(tree / ".venv/Scripts/python.exe"), str(S / "probe_rag.py"), url("sl_synth_reader", db), index], clean_env())
    try:
        return json.loads(out.splitlines()[-1])
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "probe crashed", "stderr": err}


def readout(db: str) -> dict:
    q = lambda s, *p: sql("sl_migrator", db, s, *p)  # noqa: E731
    reg = lambda n: q("SELECT to_regclass(%s) IS NOT NULL", n)[0][0]  # noqa: E731
    out = {"db": db, "rag_migrations": [r[0] for r in q("SELECT name FROM public.rag_schema_migrations ORDER BY 1")],
           "web_migrations": [r[0] for r in q("SELECT name FROM public.web_schema_migrations ORDER BY 1")]}
    cols = [r[0] for r in q("SELECT column_name FROM information_schema.columns WHERE table_schema='rag' AND table_name='indexes'")]
    sel = ["index_id"] + [c for c in ("state", "sealed_at") if c in cols] + (["content_digest IS NOT NULL"] if "content_digest" in cols else [])
    out["indexes"] = q(f"SELECT {', '.join(sel)} FROM rag.indexes ORDER BY created_at")
    out["members"] = dict(q("SELECT index_id, count(*) FROM rag.index_members GROUP BY 1"))
    out["runs"] = q("SELECT index_id, status, finished_at IS NOT NULL FROM rag.ingestion_runs ORDER BY started_at")
    for t in ("users", "chat_threads", "chat_messages", "saved_programmes", "chat_reservations", "chat_budget_days"):
        out[t] = q(f"SELECT count(*) FROM public.{t}")[0][0]
    if reg("rag.seal_approvals"):
        out["seal_approvals"] = q("SELECT index_id, recorded_by FROM rag.seal_approvals ORDER BY approval_id")
    return out


def dump(db: str, path: Path | None = None) -> str:
    p = subprocess.run(["docker", "exec", CONTAINER, "pg_dump", "-U", "postgres", "-d", db], capture_output=True)
    if p.returncode:
        raise SystemExit(p.stderr.decode()[-400:])
    if path:
        path.write_bytes(p.stdout)
    # pg_dump 17 writes a random \restrict token per dump; the content hash ignores those lines
    body = b"\n".join(l for l in p.stdout.splitlines() if not l.startswith((b"\\restrict", b"\\unrestrict")))
    return hashlib.sha256(body).hexdigest()


# ---------------------------------------------------------------- phases

def setup() -> None:
    with psycopg.connect(url("postgres", "postgres"), autocommit=True) as c:
        for db in (SYN, MAIN, RESTORE):
            c.execute(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        for r in ("sl_synth_app", "sl_synth_rag", "sl_synth_reader", "sl_synth_replay", "sl_synth_approver", "sl_app", "sl_rag", "sl_migrator", "cloudsqlsuperuser"):
            c.execute(f'DROP ROLE IF EXISTS "{r}"')
        # Cloud SQL topology: cloudsqlsuperuser (not a real superuser) owns the databases; sl_migrator
        # is CREATEROLE/CREATEDB and a member of it, like the instance's built-in user.
        c.execute("CREATE ROLE cloudsqlsuperuser NOLOGIN CREATEROLE CREATEDB")
        c.execute(f"CREATE ROLE sl_migrator LOGIN CREATEROLE CREATEDB PASSWORD '{PW['sl_migrator']}' IN ROLE cloudsqlsuperuser")
        for db in (SYN, MAIN):
            c.execute(f'CREATE DATABASE "{db}" OWNER cloudsqlsuperuser ENCODING UTF8 TEMPLATE template0')
    for db in (SYN, MAIN):
        with psycopg.connect(url("postgres", db), autocommit=True) as c:
            c.execute("CREATE EXTENSION IF NOT EXISTS vector")  # on Cloud SQL: cloudsqlsuperuser may
    shutil.rmtree(STORE, ignore_errors=True)
    log("setup", True, server=sql("postgres", "postgres", "SHOW server_version")[0][0],
        vector=sql("postgres", SYN, "SELECT extversion FROM pg_extension WHERE extname='vector'")[0][0])


def stage_store() -> None:
    syn = NEW / "fixtures/dev_synthetic"
    manifest = json.loads((syn / "elt_manifest.json").read_text("utf-8"))
    for d in manifest["documents"]:
        t = STORE / d["raw_key"]
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(syn / "html" / f"{d['document_id']}.html", t)
    t = STORE / MANIFEST_KEY
    t.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(syn / "elt_manifest.json", t)  # exact file bytes, as Publish-SynthRaw uploads them


def prestate() -> None:
    node_env = clean_env()
    for db in (SYN, MAIN):
        code, out, err = run(["node", str(WT / "web/scripts/migrate.mjs")], clean_env(SARAG_DATABASE_URL=url("sl_migrator", db)), cwd=WT / "web")
        log(f"prestate.web_migrate.{db}", code == 0, out=out[-300:], err=err)
        code, out, err = job(OLD, ["migrate"], SARAG_RAG_DATABASE_URL=url("sl_migrator", db))
        log(f"prestate.rag_migrate_9e3934a.{db}", code == 0, out=out, err=err)
    code, out, err = job(OLD, ["bootstrap-roles"], SARAG_RAG_DATABASE_URL=url("sl_migrator", SYN), SARAG_APP_ROLE="sl_synth_app",
                         SARAG_RAG_ROLE="sl_synth_rag", SARAG_READER_ROLE="sl_synth_reader", SARAG_RESTRICT_CONNECT="1",
                         APP_PW=PW["sl_synth_app"], RAG_PW=PW["sl_synth_rag"], READER_PW=PW["sl_synth_reader"])
    log("prestate.bootstrap_9e3934a.synth", code == 0, out=out, err=err)
    code, out, err = job(OLD, ["bootstrap-roles"], SARAG_RAG_DATABASE_URL=url("sl_migrator", MAIN), APP_PW=PW["sl_app"], RAG_PW=PW["sl_rag"])
    log("prestate.bootstrap_9e3934a.main", code == 0, out=out, err=err)
    stage_store()
    code, out, err = job(OLD, ["elt", "--manifest", MANIFEST_KEY, "--pipeline", "smoke-hashing", "--index-id", OLD_INDEX],
                         SARAG_RAG_DATABASE_URL=url("sl_synth_rag", SYN), SARAG_ARTIFACT_STORE=str(STORE))
    log("prestate.elt_9e3934a", code == 0, out=out[-400:], err=err)
    # web data as the GCP synth DB has it (synthetic accounts, one thread, legacy RAG answers, ledger)
    with psycopg.connect(url("sl_synth_app", SYN), autocommit=True) as c:
        u1 = c.execute("INSERT INTO users (google_sub, email, name) VALUES ('pre-synthetic-1','syn-pre-1@example.invalid','[SYNTHETIC] Pre 1') RETURNING id").fetchone()[0]
        c.execute("INSERT INTO users (google_sub, email, name) VALUES ('pre-synthetic-2','syn-pre-2@example.invalid','[SYNTHETIC] Pre 2')")
        th = c.execute("INSERT INTO chat_threads (user_id, title) VALUES (%s, '[SYNTHETIC] thread') RETURNING id", (u1,)).fetchone()[0]
        for role, content, prov, meta in (("user", "Hạn nộp Meridian?", None, {}),
                                          ("assistant", "20/01/2027 [1]", "rag", {"sources": [{"label": "1", "source": "SYN-DOC-MERIDIAN-GUIDE", "doc": "SYN-DOC-MERIDIAN-GUIDE"}]}),
                                          ("user", "Còn Aurora?", None, {}),
                                          ("assistant", "Không đủ bằng chứng.", "rag", {"sources": []})):
            c.execute("INSERT INTO chat_messages (thread_id, role, content, provider, metadata) VALUES (%s,%s,%s,%s,%s)", (th, role, content, prov, json.dumps(meta)))
        c.execute("INSERT INTO saved_programmes (user_id, programme_id) VALUES (%s, 'SYN-PRG-AURORA')", (u1,))
        c.execute("INSERT INTO chat_budget_days (day, used_tokens) VALUES ('2026-11-24', 56730), ('2026-11-25', 28340)")
    # an interrupted ELT job: a RUNNING run left behind (GCP has none; the procedure is rehearsed)
    sha = hashlib.sha256((STORE / MANIFEST_KEY).read_bytes()).hexdigest()
    with psycopg.connect(url("sl_synth_rag", SYN), autocommit=True) as c:
        cfg = c.execute("SELECT pipeline_config_hash FROM rag.ingestion_runs LIMIT 1").fetchone()[0]
        c.execute("INSERT INTO rag.ingestion_runs (run_id, status, manifest_uri, manifest_sha256, pipeline_config_hash, index_id) "
                  "VALUES (gen_random_uuid(), 'RUNNING', %s, %s, %s, %s)", ((STORE / MANIFEST_KEY).as_uri(), sha, cfg, OLD_INDEX))
    with psycopg.connect(url("sl_app", MAIN), autocommit=True) as c:
        c.execute("INSERT INTO users (google_sub, email, name) VALUES ('owner-main','owner@example.invalid','main db user')")
    log("prestate.readout", True, synth=readout(SYN), main=readout(MAIN))
    log("prestate.old_reader_old_index", True, probe=probe(OLD, OLD_INDEX))


def backup() -> None:
    bdir = S / "backup"
    bdir.mkdir(exist_ok=True)
    stamp = sql("postgres", "postgres", "SELECT clock_timestamp()")[0][0]
    h = dump(SYN, bdir / "scholarlens_synth.pre.sql")
    hm = dump(MAIN, bdir / "scholarlens.pre.sql")
    (bdir / "backup_time.txt").write_text(stamp.isoformat(), "utf-8")
    log("backup.export", True, synth_sha256=h, main_sha256=hm, at=stamp, bytes=(bdir / "scholarlens_synth.pre.sql").stat().st_size)


def migrate() -> None:
    m = url("sl_migrator", SYN)
    code, out, err = job(NEW, ["migrate", "--dry-run"], SARAG_RAG_DATABASE_URL=m)
    log("migrate.dry_run", code == 0, out=out, err=err)
    # failure injection: an object 0005 creates already exists -> 0005 aborts in its own transaction
    sql("sl_migrator", SYN, "CREATE TABLE rag.seal_approvals (injected int)", fetch=False)
    code, out, err = job(NEW, ["migrate"], SARAG_RAG_DATABASE_URL=m)
    led = [r[0] for r in sql("sl_migrator", SYN, "SELECT name FROM public.rag_schema_migrations ORDER BY 1")]
    log("migrate.inject_fail_0005", code != 0 and led[-1].startswith("0004"), exit=code, ledger=led, err=err[-200:])
    log("migrate.partial_state_new_reader_new_code", True, probe=probe(NEW, OLD_INDEX))
    sql("sl_migrator", SYN, "DROP TABLE rag.seal_approvals", fetch=False)
    code, out, err = job(NEW, ["migrate"], SARAG_RAG_DATABASE_URL=m)
    log("migrate.forward_resume", code == 0, out=out, err=err)
    code, out, err = run(["node", str(WT / "web/scripts/migrate.mjs")], clean_env(SARAG_DATABASE_URL=m), cwd=WT / "web")
    log("migrate.web_noop", code == 0, out=out[-300:], err=err)
    benv = dict(SARAG_RAG_DATABASE_URL=m, SARAG_APP_ROLE="sl_synth_app", SARAG_RAG_ROLE="sl_synth_rag", SARAG_READER_ROLE="sl_synth_reader",
                SARAG_REPLAY_ROLE="sl_synth_replay", SARAG_APPROVER_ROLE="sl_synth_approver", SARAG_RESTRICT_CONNECT="1",
                APP_PW=PW["sl_synth_app"], RAG_PW=PW["sl_synth_rag"], READER_PW=PW["sl_synth_reader"],
                REPLAY_PW=PW["sl_synth_replay"], APPROVER_PW=PW["sl_synth_approver"])
    for i in (1, 2):
        code, out, err = job(NEW, ["bootstrap-roles"], **benv)
        log(f"migrate.bootstrap_e50dce2.run{i}", code == 0, out=out, err=err)
    code, out, err = job(NEW, ["migrate"], SARAG_RAG_DATABASE_URL=m)
    log("migrate.idempotent_rerun", code == 0 and '"names": []' in out, out=out)


def checks() -> None:
    r = readout(SYN)
    log("checks.readout_after_migrate", True, synth=r)
    log("checks.old_index_is_legacy", any(i[0] == OLD_INDEX and i[1] == "LEGACY" for i in r["indexes"]), indexes=r["indexes"])
    # misconfiguration: the new API pointed at the pre-authority index must refuse it
    p = probe(NEW, OLD_INDEX)
    log("checks.misconfig_new_reader_old_index_refused", not p["ok"] and "INDEX_PROVENANCE_MISSING" in p.get("detail", ""), probe=p)
    # compatibility: the old reader (9e3934a image) against the migrated schema
    log("checks.compat_old_reader_migrated_schema", True, probe=probe(OLD, OLD_INDEX))
    # old ELT (9e3934a image) against the migrated schema must not be able to build/serve
    code, out, err = job(OLD, ["elt", "--manifest", MANIFEST_KEY, "--pipeline", "smoke-hashing", "--index-id", "old-elt-after-migrate"],
                         SARAG_RAG_DATABASE_URL=url("sl_synth_rag", SYN), SARAG_ARTIFACT_STORE=str(STORE))
    st = sql("sl_migrator", SYN, "SELECT state FROM rag.indexes WHERE index_id='old-elt-after-migrate'")
    log("checks.compat_old_elt_migrated_schema", code != 0 or not st or st[0][0] != "SEALED", exit=code, state=st, err=err[-300:])
    # stale RUNNING runs: (on GCP: no active job execution first) mark FAILED, never reopen
    stale = sql("sl_migrator", SYN, "SELECT run_id FROM rag.ingestion_runs WHERE status='RUNNING'")
    done = sql("sl_migrator", SYN, "UPDATE rag.ingestion_runs SET status='FAILED', finished_at=clock_timestamp() WHERE status='RUNNING' RETURNING run_id")
    reopen = try_sql("sl_migrator", SYN, "UPDATE rag.ingestion_runs SET status='RUNNING', finished_at=NULL WHERE run_id=%s", done[0][0]) if done else "n/a"
    rename = try_sql("sl_synth_rag", SYN, "UPDATE rag.ingestion_runs SET index_id='x' WHERE run_id=%s", done[0][0]) if done else "n/a"
    log("checks.stale_running_marked_failed", len(stale) == len(done) and reopen == "23514", stale=len(stale), marked=len(done), reopen=reopen, elt_rename=rename)
    # privilege matrix (real roles)
    pm = {
        "elt_insert_seal_approvals": try_sql("sl_synth_rag", SYN, "INSERT INTO rag.seal_approvals (index_id) VALUES ('x')"),
        "elt_insert_indexes": try_sql("sl_synth_rag", SYN, "INSERT INTO rag.indexes (index_id) VALUES ('x')"),
        "approver_exec_seal_index": try_sql("sl_synth_approver", SYN, "SELECT rag.seal_index(NULL,NULL,NULL,NULL)"),
        "approver_update_documents": try_sql("sl_synth_approver", SYN, "UPDATE rag.documents SET title=title"),
        "reader_insert_runs": try_sql("sl_synth_reader", SYN, "INSERT INTO rag.ingestion_runs (run_id) VALUES (gen_random_uuid())"),
        "reader_select_public_users": try_sql("sl_synth_reader", SYN, "SELECT 1 FROM public.users"),
        "app_use_rag": try_sql("sl_synth_app", SYN, "SELECT 1 FROM rag.indexes"),
        "replay_select_rag": try_sql("sl_synth_replay", SYN, "SELECT 1 FROM rag.indexes"),
        "replay_insert_assertions": "see e2e",
        "approver_member_of_elt": sql("postgres", SYN, "SELECT pg_has_role('sl_synth_approver','sl_synth_rag','MEMBER') OR pg_has_role('sl_synth_rag','sl_synth_approver','MEMBER')")[0][0],
    }
    expected_denied = [k for k, v in pm.items() if k.endswith(("seal_approvals", "indexes", "seal_index", "documents", "runs", "users", "rag")) and k != "approver_member_of_elt"]
    log("checks.privilege_matrix", all(pm[k] == "42501" for k in expected_denied) and pm["approver_member_of_elt"] is False, matrix=pm)


def seal() -> None:
    KEYS.mkdir(exist_ok=True)
    keyfile = KEYS / f"{KEY_ID}.key"
    if keyfile.exists():
        keyfile.unlink()
    code, out, err = job(NEW, ["keygen", "--out", str(keyfile)])
    pub = json.loads(out)["public_key"]
    trusted = f"{KEY_ID}={pub}"
    log("seal.keygen", code == 0, key_id=KEY_ID, public_key=pub)
    payload = S / "payload.json"
    if payload.exists():
        payload.unlink()
    code, out, err = run([str(NEW / ".venv/Scripts/python.exe"), str(WT / "scripts/gcp/synthetic_allowlist_payload.py"), "--manifest", str(STORE / MANIFEST_KEY),
                          "--manifest-key", MANIFEST_KEY, "--namespace", "raw/dev-synthetic-phase7/", "--index-id", NEW_INDEX,
                          "--allowlist-id", f"{NEW_INDEX}.a1", "--valid-hours", "48", "--out", str(payload)], clean_env())
    log("seal.payload_tool", code == 0, out=out, err=err)
    # the tool refuses a non-synthetic manifest
    fake = S / "fake_manifest.json"
    m = json.loads((STORE / MANIFEST_KEY).read_text("utf-8"))
    m["documents"][0]["sha256"] = "0" * 64
    fake.write_text(json.dumps(m), "utf-8")
    code2, out2, err2 = run([str(NEW / ".venv/Scripts/python.exe"), str(WT / "scripts/gcp/synthetic_allowlist_payload.py"), "--manifest", str(fake),
                             "--manifest-key", MANIFEST_KEY, "--namespace", "raw/dev-synthetic-phase7/", "--index-id", NEW_INDEX,
                             "--allowlist-id", "x", "--out", str(S / "fake_payload.json")], clean_env())
    log("seal.payload_tool_refuses_non_synthetic", code2 != 0 and "refused" in (out2 + err2), exit=code2)
    target = STORE / ALLOWLIST_KEY
    if target.exists():
        target.unlink()
    code, out, err = job(NEW, ["sign-allowlist", "--payload", str(payload), "--key", str(keyfile), "--key-id", KEY_ID, "--out", str(target)])
    log("seal.sign", code == 0, out=out, err=err)
    common = ["--manifest", MANIFEST_KEY, "--allowlist", ALLOWLIST_KEY, "--pipeline", "smoke-hashing", "--index-id", NEW_INDEX]
    elt_env = dict(SARAG_RAG_DATABASE_URL=url("sl_synth_rag", SYN), SARAG_ARTIFACT_STORE=str(STORE), SARAG_ELT_TRUSTED_KEYS=trusted)
    # injection 1: ELT before the authority approved -> DENY_APPROVAL_MISSING, index stays BUILDING
    code, out, err = job(NEW, ["elt", *common], **elt_env)
    st = sql("sl_migrator", SYN, "SELECT state, member_digest IS NULL, content_digest IS NULL FROM rag.indexes WHERE index_id=%s", NEW_INDEX)
    log("seal.inject_elt_before_approval", code != 0 and "DENY_APPROVAL_MISSING" in (out + err) and st and st[0][0] == "BUILDING", exit=code, state=st, out=out[-300:])
    # injection 2: approve-seal with the ELT credential
    code, out, err = job(NEW, ["approve-seal", *common], SARAG_APPROVER_DATABASE_URL=url("sl_synth_rag", SYN), SARAG_RAW_STORE=str(STORE), SARAG_APPROVER_TRUSTED_KEYS=trusted)
    log("seal.inject_approve_with_elt_credential", code != 0 and "InsufficientPrivilege" in err, exit=code, err=err[-200:])
    # injection 3: the authority trusts a different key
    code, out, err = job(NEW, ["keygen", "--out", str(KEYS / "other.key")]) if not (KEYS / "other.key").exists() else (0, json.dumps({"public_key": (KEYS / "other.pub").read_text()}), "")
    other = json.loads(out)["public_key"]
    (KEYS / "other.pub").write_text(other)
    code, out, err = job(NEW, ["approve-seal", *common], SARAG_APPROVER_DATABASE_URL=url("sl_synth_approver", SYN), SARAG_RAW_STORE=str(STORE), SARAG_APPROVER_TRUSTED_KEYS=f"{KEY_ID}={other}")
    log("seal.inject_untrusted_key", code == 2 and "refused" in out, out=out)
    # injection 4: an approval for the OLD index ID with this allowlist (binding names the new one)
    code, out, err = job(NEW, ["approve-seal", "--manifest", MANIFEST_KEY, "--allowlist", ALLOWLIST_KEY, "--pipeline", "smoke-hashing", "--index-id", OLD_INDEX],
                         SARAG_APPROVER_DATABASE_URL=url("sl_synth_approver", SYN), SARAG_RAW_STORE=str(STORE), SARAG_APPROVER_TRUSTED_KEYS=trusted)
    log("seal.inject_approval_for_old_index", code == 2, out=out)
    n_before = sql("sl_migrator", SYN, "SELECT count(*) FROM rag.seal_approvals")[0][0]
    t0 = time.perf_counter()
    code, out, err = job(NEW, ["approve-seal", *common], SARAG_APPROVER_DATABASE_URL=url("sl_synth_approver", SYN), SARAG_RAW_STORE=str(STORE), SARAG_APPROVER_TRUSTED_KEYS=trusted)
    log("seal.approve", code == 0 and n_before == 0, out=out, ms=round((time.perf_counter() - t0) * 1000))
    t0 = time.perf_counter()
    code, out, err = job(NEW, ["elt", *common], **elt_env)
    log("seal.elt_retry_after_approval", code == 0, out=out[-400:], ms=round((time.perf_counter() - t0) * 1000))
    code, out, err = job(NEW, ["elt", *common], **elt_env)
    log("seal.elt_repeat_reused", code == 0, out=out[-300:])
    # verification of the sealed identity, store, run binding
    q = lambda s, *p: sql("sl_migrator", SYN, s, *p)  # noqa: E731
    idx = q("SELECT state, binding_sha256, member_digest, content_digest IS NOT NULL, binding->>'corpus_class' FROM rag.indexes WHERE index_id=%s", NEW_INDEX)[0]
    runs = q("SELECT run_id, status FROM rag.ingestion_runs WHERE index_id=%s ORDER BY started_at", NEW_INDEX)
    added = q("SELECT DISTINCT added_run FROM rag.index_members WHERE index_id=%s", NEW_INDEX)
    root = STORE.as_uri()
    bad_uri = q("""SELECT count(*) FROM rag.index_members m JOIN rag.chunk_sets cs USING (chunk_set_id)
                   JOIN rag.documents d ON d.document_id = cs.document_id
                   WHERE m.index_id=%s AND d.raw_uri NOT LIKE %s""", NEW_INDEX, root + "/raw/dev-synthetic-phase7/%")[0][0]
    man = q("SELECT DISTINCT manifest_uri FROM rag.ingestion_runs WHERE index_id=%s", NEW_INDEX)
    appr = q("SELECT index_id, recorded_by, allowlist_id FROM rag.seal_approvals")
    succeeded = [r[0] for r in runs if r[1] == "SUCCEEDED"]
    ok = (idx[0] == "SEALED" and idx[3] and idx[4] == "synthetic" and len(added) == 1 and added[0][0] in succeeded
          and bad_uri == 0 and man == [(f"{root}/{MANIFEST_KEY}",)] and appr == [(NEW_INDEX, "sl_synth_approver", f"{NEW_INDEX}.a1")])
    log("seal.verify_identity", ok, state=idx[0], binding_sha256=idx[1], member_digest=idx[2], runs=[r[1] for r in runs],
        added_run_is_succeeded_run=bool(added and added[0][0] in succeeded), raw_uri_outside_store=bad_uri, manifest_uri=man, approvals=appr)
    p = probe(NEW, NEW_INDEX)
    log("seal.new_reader_new_index", p.get("ok") and p.get("action") == "ANSWER" and p.get("has_deadline"), probe=p)
    (S / "trusted_keys.txt").write_text(trusted, "utf-8")


def rotate() -> None:
    """Fail-closed for stale API revisions: bootstrap again with a NEW reader password (secret
    version :2 on GCP). A revision pinned to the old DSN can no longer connect; the new one can."""
    old_url = url("sl_synth_reader", SYN)
    PW["sl_synth_reader"] = secrets.token_urlsafe(18)  # the rotated reader password
    benv = dict(SARAG_RAG_DATABASE_URL=url("sl_migrator", SYN), SARAG_APP_ROLE="sl_synth_app", SARAG_RAG_ROLE="sl_synth_rag", SARAG_READER_ROLE="sl_synth_reader",
                SARAG_REPLAY_ROLE="sl_synth_replay", SARAG_APPROVER_ROLE="sl_synth_approver", SARAG_RESTRICT_CONNECT="1",
                APP_PW=PW["sl_synth_app"], RAG_PW=PW["sl_synth_rag"], READER_PW=PW["sl_synth_reader"],
                REPLAY_PW=PW["sl_synth_replay"], APPROVER_PW=PW["sl_synth_approver"])
    code, out, err = job(NEW, ["bootstrap-roles"], **benv)
    code_o, out_o, err_o = run([str(OLD / ".venv/Scripts/python.exe"), str(S / "probe_rag.py"), old_url, OLD_INDEX], clean_env())
    stale = json.loads(out_o.splitlines()[-1])
    fresh = probe(NEW, NEW_INDEX)
    log("rotate.reader_credential", code == 0 and not stale["ok"] and fresh.get("action") == "ANSWER",
        stale_revision_old_dsn=stale, new_revision_new_dsn=fresh)
    (S / "reader_pw.txt").write_text(PW["sl_synth_reader"], "utf-8")


def restore() -> None:
    bdir = S / "backup"
    stamp = (bdir / "backup_time.txt").read_text("utf-8")
    with psycopg.connect(url("postgres", "postgres"), autocommit=True) as c:
        c.execute(f'DROP DATABASE IF EXISTS "{RESTORE}" WITH (FORCE)')
        c.execute(f'CREATE DATABASE "{RESTORE}" OWNER cloudsqlsuperuser ENCODING UTF8 TEMPLATE template0')
    subprocess.run(["docker", "cp", str(bdir / "scholarlens_synth.pre.sql"), f"{CONTAINER}:/tmp/pre.sql"], check=True)
    p = subprocess.run(["docker", "exec", CONTAINER, "psql", "-v", "ON_ERROR_STOP=1", "-q", "-U", "postgres", "-d", RESTORE, "-f", "/tmp/pre.sql"], capture_output=True, text=True)
    log("restore.import", p.returncode == 0, err=p.stderr[-300:])
    with psycopg.connect(url("postgres", RESTORE), autocommit=True) as c:
        c.execute(f'GRANT CONNECT ON DATABASE "{RESTORE}" TO sl_migrator, sl_synth_reader')
    pre = json.loads([l for l in (EV / "rehearsal.jsonl").read_text("utf-8").splitlines() if '"prestate.readout"' in l][-1])["synth"]
    got = json.loads(json.dumps(readout(RESTORE), default=str))
    same = {k: pre[k] == got[k] for k in pre if k != "db"}
    log("restore.equals_prestate", all(same.values()), compare=same)
    log("restore.old_reader_on_restored_db", True, probe=probe(OLD, OLD_INDEX, RESTORE))
    # post-backup changes (written to the migrated DB after the backup): reconcile web data forward
    with psycopg.connect(url("sl_synth_app", SYN), autocommit=True) as c:
        u = c.execute("INSERT INTO users (google_sub, email, name) VALUES ('post-backup-1','syn-post-1@example.invalid','[SYNTHETIC] Post') ON CONFLICT (google_sub) DO UPDATE SET updated_at=now() RETURNING id").fetchone()[0]
        th = c.execute("INSERT INTO chat_threads (user_id, title) VALUES (%s,'[SYNTHETIC] post-backup') RETURNING id", (u,)).fetchone()[0]
        c.execute("INSERT INTO chat_messages (thread_id, role, content) VALUES (%s,'user','post-backup question')", (th,))
        c.execute("INSERT INTO chat_budget_days (day, used_tokens) VALUES ('2026-12-07', 1234) ON CONFLICT (day) DO UPDATE SET used_tokens = chat_budget_days.used_tokens + 1234")
    moved = reconcile(stamp)
    after = readout(RESTORE)
    log("restore.reconcile_post_backup_web_rows", moved["users"] >= 1 and moved["chat_messages"] >= 1, moved=moved,
        restored_counts={k: after[k] for k in ("users", "chat_threads", "chat_messages", "chat_budget_days")})
    pre_main = b"\n".join(l for l in (bdir / "scholarlens.pre.sql").read_bytes().splitlines() if not l.startswith((b"\\restrict", b"\\unrestrict")))
    now_main = dump(MAIN)
    log("restore.main_db_unchanged", now_main == hashlib.sha256(pre_main).hexdigest(), sha256=now_main)


def reconcile(since: str) -> dict:
    """Copy web rows created after the backup from the migrated DB into the restored DB (the web
    schema is identical in both: this deployment changes no web migration). RAG rows are never
    copied: the restored DB keeps its pre-migration RAG state."""
    tables = [("users", "created_at", "id"), ("chat_threads", "created_at", "id"), ("chat_messages", "created_at", "id"),
              ("saved_programmes", "saved_at", "user_id, programme_id")]
    moved = {}
    with psycopg.connect(url("sl_migrator", SYN)) as src, psycopg.connect(url("sl_migrator", RESTORE)) as dst:
        for t, ts, pk in tables:
            cur = src.execute(f"SELECT * FROM public.{t} WHERE {ts} > %s", (since,))
            cols = [d.name for d in cur.description]
            rows = cur.fetchall()
            for r in rows:
                dst.execute(f"INSERT INTO public.{t} ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) ON CONFLICT ({pk}) DO NOTHING",
                            [json.dumps(v) if isinstance(v, (dict, list)) else v for v in r])
            moved[t] = len(rows)
        days = src.execute("SELECT day, used_tokens FROM public.chat_budget_days").fetchall()
        for day, used in days:  # the ledger never goes down: keep the larger value per day
            dst.execute("INSERT INTO public.chat_budget_days (day, used_tokens) VALUES (%s,%s) ON CONFLICT (day) DO UPDATE SET used_tokens = GREATEST(chat_budget_days.used_tokens, EXCLUDED.used_tokens)", (day, used))
        moved["chat_budget_days_merged"] = len(days)
        dst.commit()
    return moved


if __name__ == "__main__":
    for phase in sys.argv[1:]:
        globals()[phase]()
