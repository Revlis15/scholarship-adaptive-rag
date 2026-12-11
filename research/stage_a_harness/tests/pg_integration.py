#!/usr/bin/env python3
"""D-5: local PostgreSQL integration of the Stage A remediation (synthetic inputs only).

Runs as root inside research-cpu-v1:stagea-b2-r2 (PostgreSQL 17.12 + pgvector 0.8.7, the Stage A image) with the remediated
harness mounted read-only at /opt/harness, ``--network none``. It mirrors driver.step_exp / step_exp_restore: pre-download
admission over an observed in-memory bucket (the GCS double of the unit tests, loaded with the real synthetic B2 objects),
staging only after ALLOWED, the authoritative-ledger monitor thread (real 15 s refresh), the experiment subprocess as the
``research`` user against a fresh PostgreSQL cluster, and the publication gate. It also runs the SA-03 document-integrity
matrix against real restored databases. Synthetic keys and an isolated test ledger only; no real corpus, no Dev queries.

Mounts: /syn (B2 synthetic sets, ro), /r1 (B2 local rehearsal r1 outputs: synthetic E000 parent checkpoint, ro),
/hf (HF cache, ro), /out (evidence, rw).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

sys.path[:0] = ["/opt/harness", "/opt/harness/tests", "/app/src"]
import admission_gate as ag  # noqa: E402
import exp_config as C  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import metadata_guard as mg  # noqa: E402
from fixtures import FakeBucket  # noqa: E402

SYN, R1, OUT, WORK = Path("/syn"), Path("/r1"), Path("/out"), Path("/work")
TRUST_OBJ, LEDGER_OBJ = "b0/remediation/trust.json", "b0/remediation/test-ledger.json"
REFRESH = float(os.environ.get("LEDGER_REFRESH_S", "15"))
STALE = float(os.environ.get("LEDGER_MAX_STALENESS_S", "60"))
ACTION_AFTER = float(os.environ.get("ACTION_AFTER_S", "5"))
B = FakeBucket()
RESULTS: list[dict] = []
PG_ENV: dict[str, str] = {}


def utc(t=None):
    return datetime.fromtimestamp(t or time.time(), UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def note(case, **kw):
    rec = {"case": case, **kw}
    RESULTS.append(rec)
    print(json.dumps({"case": case, "outcome": kw.get("outcome"), "pass": kw.get("pass")}), flush=True)
    (OUT / "pg_integration_results.json").write_text(json.dumps({"schema": "sl26-remediation-pg-integration-v1",
                                                                 "cases": RESULTS}, indent=1, sort_keys=True, default=str))


# ---------------------------------------------------------------- PostgreSQL (fresh cluster per scenario)
PG_RESET = r"""set -e
gosu postgres pg_ctl -D /work/pgdata -m fast stop >/dev/null 2>&1 || true
rm -rf /work/pgdata /work/pglog
install -d -o postgres -m 700 /work/pgdata /work/pglog
pw="$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
install -o postgres -m 600 /dev/null /work/.pgpw; printf '%s' "$pw" > /work/.pgpw
gosu postgres initdb -D /work/pgdata -U postgres -E UTF8 --locale=en_US.utf8 --auth-local=scram-sha-256 --auth-host=scram-sha-256 \
  --pwfile=/work/.pgpw >/work/initdb.log; rm -f /work/.pgpw
gosu postgres pg_ctl -D /work/pgdata -w -l /work/pglog/pg.log -o "-c listen_addresses=127.0.0.1 -c port=5432" start >/dev/null
printf '%s' "$pw"
"""


def pg_fresh():
    pw = subprocess.run(["bash", "-c", PG_RESET], check=True, capture_output=True, text=True).stdout.strip()
    PG_ENV.update(E000_ADMIN_URL=f"postgresql://postgres:{pw}@127.0.0.1:5432/postgres", PGPASSWORD=pw)
    return PG_ENV["E000_ADMIN_URL"]


def run_env(extra=None):
    env = {"PATH": os.environ["PATH"], "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONUTF8": "1",
           "PYTHONPATH": "/opt/harness/netguard:/app/src:/opt/harness", "NETGUARD": "1", "HF_HOME": "/hf",
           "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "OMP_NUM_THREADS": "2", "MKL_NUM_THREADS": "2", **PG_ENV}
    env.update(extra or {})
    return [f"{k}={v}" for k, v in env.items()]


def research(cmd, extra=None, timeout=1800):
    subprocess.run(["chown", "research", str(WORK)], check=True)
    for p in WORK.iterdir():
        if p.name not in ("pgdata", "pglog"):
            subprocess.run(["chown", "-R", "research", str(p)], check=True)
    return subprocess.run(["gosu", "research", "env", "-i", *run_env(extra), *cmd], capture_output=True, text=True,
                          timeout=timeout)


def reset_work():
    pg_stop()
    for p in WORK.iterdir() if WORK.exists() else []:
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    (WORK / "evidence").mkdir(parents=True)


def pg_stop():
    subprocess.run(["bash", "-c", "gosu postgres pg_ctl -D /work/pgdata -m fast stop >/dev/null 2>&1 || true"])


# ---------------------------------------------------------------- bucket objects
def put_tree(root: Path, prefix: str, names=None) -> dict:
    pins = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            name = p.relative_to(root).as_posix()
            if names is not None and name not in names:
                continue
            B.put(prefix + name, p.read_bytes())
            pins[name] = B.pin(prefix + name)
    return pins


def set_ledger(entries):
    B.put(LEDGER_OBJ, json.dumps({"schema": "sl26-revocation-ledger-v1",
                                  "entries": [{"kind": k, "value": v, "reason": "D-5 synthetic"} for k, v in entries]},
                                 sort_keys=True).encode())


def ledger_entries():
    g = max(B.objects[LEDGER_OBJ])
    return [(e["kind"], e["value"]) for e in json.loads(B.objects[LEDGER_OBJ][g])["entries"]]


def revoke(value):
    set_ledger(ledger_entries() + [("ALLOWLIST", value)])


def blob_bytes(pin):
    return B.objects[pin["object"]][int(pin["generation"])]


def expectation(eid, pins, legacy=None):
    spec = C.EXPERIMENTS[eid]
    syn = json.loads(blob_bytes(pins["synthetic_expect.json"]))
    return ag.Expectation(eid, "synthetic", syn["payload_sha256"], syn["allowlist_id"], syn["index_id"], spec["pipeline_config_hash"],
                          syn["manifest_sha256"], syn["corpus_label"], syn["epoch"], syn["documents"],
                          parent=syn.get("parent_pins") if spec["parent"] else None, owner_fingerprint=C.OWNER_FINGERPRINT,
                          legacy_policy=legacy)


def admit(pins, expect, restore=None):
    classes = ag.classify_pins(pins, {TRUST_OBJ: "authority", LEDGER_OBJ: "authority"})
    if restore:
        for n, c in (("checkpoint.json", "control"), ("allowlist.signed.json", "control"), ("db.dump", "protected"),
                     ("roles.sql", "protected"), ("manifest.json", "protected")):
            classes[restore["prefix"] + n] = c
    ob = ag.ObservedBucket(B, classes)
    d = ag.admit(ob, pins, expect, trust_pin=B.pin(TRUST_OBJ),
                 ledger=lf.AuthoritativeLedger(ag.gcs_ledger_source(ob, LEDGER_OBJ)), restore_checkpoint=restore)
    return d, ob


def write_authority(inp: Path):
    inp.mkdir(parents=True, exist_ok=True)
    (inp / "trust.json").write_bytes(B.objects[TRUST_OBJ][max(B.objects[TRUST_OBJ])])
    (inp / "ledger.json").write_bytes(B.objects[LEDGER_OBJ][max(B.objects[LEDGER_OBJ])])


def upload_checkpoint(ck: Path, prefix: str) -> dict:
    """As driver.step_exp: files first, then the record with their generations."""
    gens = {}
    for p in sorted(ck.iterdir()):
        if p.is_file() and p.name != "checkpoint.json":
            gens[p.name] = B.put(prefix + p.name, p.read_bytes())
    rec = json.loads((ck / "checkpoint.json").read_text())
    rec["object_generations"] = gens
    data = json.dumps(rec, indent=1, sort_keys=True).encode()
    B.put(prefix + "checkpoint.json", data)
    return {"record_pin": B.pin(prefix + "checkpoint.json"), "prefix": prefix}


# ---------------------------------------------------------------- one experiment execution (driver.step_exp)
def run_exp(case, eid, pins, wd, *, during=None, legacy=None, upload_as=None, expect_pub="ALLOWED", expect_code="ALLOWED"):
    reset_work()
    expect = expectation(eid, pins, legacy)
    t_start = time.time()
    d, ob = admit(pins, expect)
    out = {"experiment": eid, "admission": {k: v for k, v in d.record().items() if k != "checks"},
           "reads_before_decision": ob.summary()["content_reads_by_class"], "protected_reads_before_decision": len(ob.protected_reads())}
    if d.status != "ALLOWED" or expect_code != "ALLOWED":
        out.update(outcome=d.code, subprocess_started=False, staged=False)
        out["pass"] = d.code == expect_code and len(ob.protected_reads()) == 0
        return note(case, **out)
    decided = time.time()
    staged = ag.stage_after_admission(ob, pins, WORK / "in", d)
    reads = ob.protected_reads()
    out["first_protected_read_after_decision_s"] = round(min(r["t"] for r in reads) - decided, 4) if reads else None
    write_authority(WORK / "in")
    pg_fresh()
    state = WORK / "ledger_state.json"
    mon_ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(B, LEDGER_OBJ), max_staleness=STALE)
    mon = lf.LedgerMonitor(mon_ledger, state, interval=REFRESH)
    mon.start()
    act = {}
    if during:
        def later():
            time.sleep(during["after"])
            act["at"] = time.time()
            during["do"]()
        threading.Thread(target=later, daemon=True).start()
    env = {"LEDGER_STATE": str(state), "LEDGER_MAX_STALENESS_S": str(STALE)}
    if legacy:
        env["LEGACY_INTEGRITY_POLICY"] = legacy
    r = research(["/opt/rvenv/bin/python", "/opt/harness/exp_gcp.py", "--exp", eid, "--mode", "synthetic", "--inputs",
                  str(WORK / "in"), "--out", str(WORK / "evidence"), "--work", str(WORK / wd)], env)
    t_end = time.time()
    if during and "at" not in act:  # the run ended before the scheduled action: do it now, before publication
        act["at"] = time.time()
        during["do"]()
        act["after_subprocess"] = True
    mon.stop()
    receipt = json.loads((WORK / "evidence" / "exp_receipt.json").read_text())
    try:  # publication gate (driver.publication_gate): one authoritative refresh + the whole approval chain
        snap = mon_ledger.refresh()
        lf.chain_decision(d.node, snap)
        pub = "ALLOWED"
    except lf.LedgerDenied as e:
        pub = e.code
    checks = receipt.get("freshness_checks") or []
    denied = [c for c in checks if c["outcome"] != "ALLOWED"]
    out.update(outcome=receipt["status"], error=receipt.get("error_detail"), error_location=receipt.get("error_location"),
               publication=pub, wall_s=round(t_end - t_start, 1), staged_objects=len(staged),
               freshness_checks=checks, monitor_errors=mon.errors, returncode=r.returncode,
               document_integrity=(receipt.get("inference") or {}).get("document_integrity") or
               (receipt.get("parent") or {}).get("document_integrity"),
               parent_state=(receipt.get("parent") or {}).get("state"))
    if act:
        out["action_at_utc"] = utc(act["at"])
        out["action_after_subprocess"] = act.get("after_subprocess", False)
        if denied:
            first = datetime.strptime(denied[0]["at_utc"], "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=UTC).timestamp()
            out["detected_in_run_after_s"] = round(first - act["at"], 3)
            out["detected_by"] = denied[0]["step"]
    published = pub == "ALLOWED" and receipt["status"] == "EXP_INFERENCE_COMPLETED"
    if published:
        shutil.copytree(WORK / "evidence", OUT / case, dirs_exist_ok=True)
        if upload_as and (WORK / wd / "checkpoint").exists():
            out["checkpoint"] = upload_checkpoint(WORK / wd / "checkpoint", upload_as)
            shutil.copytree(WORK / wd / "checkpoint", OUT / case / "checkpoint", dirs_exist_ok=True)
    else:
        (OUT / case).mkdir(exist_ok=True)
        (OUT / case / "exp_receipt.json").write_text(json.dumps(receipt, indent=1, default=str))
    out["published"] = published
    out["pass"] = pub == expect_pub and published == (expect_pub == "ALLOWED")
    return note(case, **out)


# ---------------------------------------------------------------- restore (driver.step_exp_restore)
def run_restore(case, eid, set_pins, ck, *, legacy=None, expect="PASS"):
    reset_work()
    pins = {n: set_pins[n] for n in ("pipeline.json", "synthetic_expect.json")}
    ex = expectation(eid, set_pins, legacy)
    d, ob = admit(pins, ex, restore=ck)
    out = {"experiment": eid, "admission": {k: v for k, v in d.record().items() if k != "checks"},
           "checkpoint_integrity_class": d.checks.get("checkpoint_record", {}).get("integrity"),
           "reads": ob.summary()["objects_read"], "protected_reads_before_decision": len(ob.protected_reads())}
    if d.status != "ALLOWED":
        out.update(outcome="DENIED_BEFORE_DOWNLOAD", code=d.code, subprocess_started=False,
                   db_dump_read=any(r["object"].endswith("db.dump") for r in ob.content_reads()))
        out["pass"] = expect == d.code and not out["db_dump_read"]
        return note(case, **out)
    decided = time.time()
    rec = json.loads(blob_bytes(ck["record_pin"]))
    (WORK / "ck").mkdir()
    (WORK / "ck" / "checkpoint.json").write_bytes(blob_bytes(ck["record_pin"]))
    for name, g in rec["object_generations"].items():
        (WORK / "ck" / name).write_bytes(ag.read_pinned(ob, {"object": ck["prefix"] + name, "generation": g,
                                                              "sha256": rec["files"][name]}, name))
    out["first_protected_read_after_decision_s"] = round(min(r["t"] for r in ob.protected_reads()) - decided, 4)
    inp = WORK / "in"
    inp.mkdir()
    for n in pins:
        (inp / n).write_bytes(blob_bytes(pins[n]))
    write_authority(inp)
    pg_fresh()
    env = {"LEGACY_INTEGRITY_POLICY": legacy} if legacy else {}
    r = research(["/opt/rvenv/bin/python", "/opt/harness/exp_gcp.py", "--exp", eid, "--mode", "synthetic", "--phase", "restore",
                  "--inputs", str(inp), "--checkpoint", str(WORK / "ck"), "--out", str(WORK / "evidence"), "--work", str(WORK)], env)
    ev = json.loads((WORK / "evidence" / "exp_restore.json").read_text())
    out.update(outcome=ev["status"], error=ev.get("error_detail"), error_location=ev.get("error_location"),
               document_integrity_checkpoint=ev.get("document_integrity_checkpoint"),
               document_integrity=ev.get("document_integrity"), serving_open=ev.get("serving_open"),
               identity_matches=ev.get("identity_matches"), returncode=r.returncode)
    out["pass"] = (ev["status"] == "PASS") if expect == "PASS" else (ev["status"] != "PASS" and expect in json.dumps(ev))
    return note(case, **out)


# ---------------------------------------------------------------- SA-03 matrix on real restored databases
def restore_db(ck_dir: Path, dbname: str, admin: str, owners: bool = False) -> str:
    import psycopg
    from psycopg import sql
    subprocess.run(["psql", "-q", "-v", "ON_ERROR_STOP=0", "-d", admin, "-f", str(ck_dir / "roles.sql")], capture_output=True)
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(sql.Identifier(dbname)))
    url = admin.rsplit("/", 1)[0] + "/" + dbname
    subprocess.run(["pg_restore", *([] if owners else ["--no-owner"]), "-d", url, str(ck_dir / "db.dump")], capture_output=True)
    return url


def matrix(ck_dir: Path, rec: dict, manifest_raw: bytes, signed_manifest_sha: str):
    import psycopg
    admin = pg_fresh()
    idx = rec["index"]["index_id"]
    expected = mg.expected_from_manifest(manifest_raw, signed_manifest_sha)
    docs = sorted(expected["records"])
    d0, d1 = docs[0], docs[1]
    vi = "Học bổng Khuyến khích học tập — Đợt 2 năm 2026 (Trường Đại học Bách khoa Hà Nội)"
    vi_nfd = unicodedata.normalize("NFD", vi)
    assert vi != vi_nfd

    def with_title(exp, doc, title):
        recs = {k: dict(v) for k, v in exp["records"].items()}
        recs[doc]["title"] = title
        return {"version": exp["version"], "records": recs, "digest": mg.digest(list(recs.values()))}

    def without(exp, doc):
        recs = {k: v for k, v in exp["records"].items() if k != doc}
        return {"version": exp["version"], "records": recs, "digest": mg.digest(list(recs.values()))}

    # (case, SQL applied as superuser with triggers disabled, expectation override, expected outcome)
    T = "ALTER TABLE rag.documents DISABLE TRIGGER ALL; ALTER TABLE rag.chunks DISABLE TRIGGER ALL; "
    cases = [
        ("clean", "", None, "VERIFIED"),
        ("metadata_value_changed", T + f"UPDATE rag.documents SET metadata = jsonb_set(metadata, '{{edition}}', '\"tampered\"') WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("metadata_key_added", T + f"UPDATE rag.documents SET metadata = metadata || '{{\"cycle\":\"2027\"}}' WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("metadata_explicit_null_added", T + f"UPDATE rag.documents SET metadata = metadata || '{{\"cycle\":null}}' WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("metadata_key_order_rewritten", T + f"UPDATE rag.documents SET metadata = (SELECT jsonb_object_agg(k, v) FROM (SELECT * FROM jsonb_each(metadata) ORDER BY key DESC) e(k, v)) WHERE document_id='{d0}'", None, "VERIFIED"),
        ("metadata_number_type_changed", T + f"UPDATE rag.documents SET metadata = metadata || '{{\"edition\": 2026}}' WHERE document_id='{d1}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("mime_changed", T + f"UPDATE rag.documents SET mime='text/html' WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("admission_changed", T + f"UPDATE rag.documents SET admission='PENDING' WHERE document_id='{d0}'", None, "DENY_DOCUMENT_ADMISSION"),
        ("title_null_vs_empty", T + f"UPDATE rag.documents SET title = CASE WHEN title IS NULL THEN '' ELSE NULL END WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("source_url_changed", T + f"UPDATE rag.documents SET source_url='https://evil.invalid/' WHERE document_id='{d0}'", None, "DENY_DOCUMENT_INTEGRITY"),
        ("vietnamese_title_roundtrip", T + f"UPDATE rag.documents SET title='{vi}' WHERE document_id='{d0}'", ("title", vi), "VERIFIED"),
        ("vietnamese_title_nfd_vs_nfc", T + f"UPDATE rag.documents SET title='{vi_nfd}' WHERE document_id='{d0}'", ("title", vi), "DENY_DOCUMENT_INTEGRITY"),
        ("document_missing_from_index", "ALTER TABLE rag.index_members DISABLE TRIGGER ALL; DELETE FROM rag.index_members m USING rag.chunk_sets s WHERE m.chunk_set_id = s.chunk_set_id "
         f"AND s.document_id='{d1}'", None, "DENY_DOCUMENT_SET"),
        ("extra_document_in_index", "", ("without", d1), "DENY_DOCUMENT_SET"),
        ("document_id_changed", T + "ALTER TABLE rag.chunk_sets DISABLE TRIGGER ALL; "
         f"UPDATE rag.documents SET document_id='{d0}-X' WHERE document_id='{d0}'; UPDATE rag.chunk_sets SET document_id='{d0}-X' WHERE document_id='{d0}'",
         None, "DENY_DOCUMENT_SET"),
    ]
    for case, stmt, override, want in cases:
        db = "m_" + case[:40]
        url = restore_db(ck_dir, db, admin)
        if stmt:
            with psycopg.connect(url, autocommit=True) as c:
                c.execute(stmt)
        exp = expected
        if override and override[0] == "title":
            exp = with_title(expected, d0, override[1])
        elif override and override[0] == "without":
            exp = without(expected, override[1])
        try:
            with psycopg.connect(url) as c:
                res = mg.verify_documents(c, idx, exp)
            got, detail = res["status"], None
        except mg.IntegrityDenied as e:
            got, detail = e.code, e.detail
        note(f"sa03_pg_{case}", outcome=got, detail=detail, expected=want, **{"pass": got == want})
    # chunk text / locator: not document fields; the 0003 content seal must change
    for case, stmt in (("chunk_text_changed", T + "UPDATE rag.chunks SET text = text || ' x' WHERE chunk_id = (SELECT min(chunk_id) FROM rag.chunks)"),
                       ("chunk_locator_changed", T + "UPDATE rag.chunks SET locators = locators || '[\"#x\"]'::jsonb WHERE chunk_id = (SELECT min(chunk_id) FROM rag.chunks)")):
        url = restore_db(ck_dir, "m_" + case, admin)
        from sarag.storage.postgres import PgIndexSearch
        with psycopg.connect(url, autocommit=True) as c:
            c.execute(stmt)
        with psycopg.connect(url) as c:
            s = PgIndexSearch(c, idx)
            sealed, now = s.content_digest, s.content_digest_now()
            try:
                mg.verify_documents(c, idx, expected)
                guard = "VERIFIED"
            except mg.IntegrityDenied as e:
                guard = e.code
        note(f"sa03_pg_{case}", outcome="SEAL_MISMATCH" if sealed != now else "SEAL_UNCHANGED", document_guard=guard,
             **{"pass": sealed != now})
    # trusted reference
    for case, raw, signed, want in (("manifest_not_signed", manifest_raw + b" ", signed_manifest_sha, "DENY_MANIFEST_NOT_SIGNED"),
                                    ("wrong_manifest_binding", manifest_raw, "0" * 64, "DENY_MANIFEST_NOT_SIGNED")):
        try:
            mg.expected_from_manifest(raw, signed)
            got = "ACCEPTED"
        except mg.IntegrityDenied as e:
            got = e.code
        note(f"sa03_{case}", outcome=got, **{"pass": got == want})
    pg_stop()


# ---------------------------------------------------------------- scenario list
def main():
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    B.put(TRUST_OBJ, (SYN / "trust.json").read_bytes())
    base_entries = [(e["kind"], e["value"]) for e in json.loads((SYN / "ledger.json").read_bytes())["entries"]]
    set_ledger(base_entries)
    sets = {e: put_tree(SYN / "sets" / e, f"b0/remediation/sets/{e}/") for e in ("E011S", "E011O", "E001L", "E002R")}
    only = set(os.environ.get("ONLY", "").split(",")) - {""}

    def want(name):
        return not only or name in only

    # 1. fresh build, publication allowed, checkpoint with integrity evidence
    if want("fresh"):
        run_exp("fresh_E011S_allowed", "E011S", sets["E011S"], "exp_work", upload_as="db-state/exp/e011s/rem-local-1/")
    e011s_ck = next((r.get("checkpoint") for r in RESULTS if r["case"] == "fresh_E011S_allowed"), None)

    # 2. SA-03 matrix on databases restored from that checkpoint
    if want("matrix") and e011s_ck:
        ck = OUT / "fresh_E011S_allowed" / "checkpoint"
        rec = json.loads((ck / "checkpoint.json").read_text())
        man = (ck / "manifest.json").read_bytes()
        matrix(ck, rec, man, json.loads(blob_bytes(sets["E011S"]["synthetic_expect.json"]))["manifest_sha256"])

    # 3. restore: authorized, revoked, tampered metadata (operator re-pinned bytes), tampered integrity record
    if want("restore") and e011s_ck:
        run_restore("restore_E011S_authorized", "E011S", sets["E011S"], e011s_ck)
        tampered = tamper_checkpoint(OUT / "fresh_E011S_allowed" / "checkpoint", "db-state/exp/e011s/rem-local-tampered/")
        run_restore("restore_E011S_tampered_metadata_repinned", "E011S", sets["E011S"], tampered, expect="DENY_DOCUMENT_INTEGRITY")
        bad_digest = rewrite_record(OUT / "fresh_E011S_allowed" / "checkpoint", "db-state/exp/e011s/rem-local-baddigest/",
                                    lambda r: r["document_integrity"].update(digest="0" * 64))
        run_restore("restore_E011S_checkpoint_digest_tampered", "E011S", sets["E011S"], bad_digest, expect="DENY_DOCUMENT_INTEGRITY")
        no_ev = rewrite_record(OUT / "fresh_E011S_allowed" / "checkpoint", "db-state/exp/e011s/rem-local-noev/",
                               lambda r: r.pop("document_integrity"))
        run_restore("restore_E011S_without_integrity_evidence", "E011S", sets["E011S"], no_ev, expect="DENY_INTEGRITY_EVIDENCE_MISSING")
        run_restore("restore_E011S_without_evidence_legacy_policy", "E011S", sets["E011S"], no_ev, legacy=mg.LEGACY_POLICY,
                    expect="DENY_LEGACY_NOT_PINNED")
        syn = json.loads(blob_bytes(sets["E011S"]["synthetic_expect.json"]))
        revoke(syn["allowlist_id"])
        run_restore("restore_E011S_revoked", "E011S", sets["E011S"], e011s_ck, expect="DENY_REVOKED")
        set_ledger(base_entries)

    # 4. parent reuse (E000 synthetic parent from the B2 local rehearsal r1)
    if want("reuse"):
        legacy_parent = put_tree(R1 / "E000" / "checkpoint", "db-state/exp/e000/r1-legacy/")
        legacy_pins = {**sets["E001L"], **{f"parent/{n}": p for n, p in legacy_parent.items()}}
        legacy_pins["parent/checkpoint.json"] = with_generations(legacy_parent, "db-state/exp/e000/r1-legacy/")
        run_exp("reuse_E001L_parent_without_integrity", "E001L", legacy_pins, "w", expect_code="DENY_INTEGRITY_EVIDENCE_MISSING")
        run_exp("reuse_E001L_parent_without_integrity_legacy_policy", "E001L", legacy_pins, "w", legacy=mg.LEGACY_POLICY,
                expect_code="DENY_LEGACY_NOT_PINNED")
        fix = versioned_parent(R1 / "E000" / "checkpoint", "db-state/exp/e000/rem-fixture/", sets["E001L"])
        pins_l = {**sets["E001L"], **fix}
        pins_r = {**sets["E002R"], **fix}
        parent_id = json.loads(blob_bytes(sets["E001L"]["synthetic_expect.json"]))["parent_pins"]["allowlist_id"]
        run_exp("reuse_E002R_allowed", "E002R", pins_r, "w")
        run_exp("reuse_E002R_unrelated_revocation_mid_run", "E002R", pins_r, "w",
                during={"after": ACTION_AFTER, "do": lambda: revoke("sl26-unrelated-synthetic-allow")})
        set_ledger(base_entries)
        run_exp("reuse_E001L_parent_revoked_mid_run", "E001L", pins_l, "w",
                during={"after": ACTION_AFTER, "do": lambda: revoke(parent_id)}, expect_pub="DENY_PARENT_REVOKED")
        set_ledger(base_entries)
        revoke(parent_id)
        run_exp("reuse_E001L_parent_revoked_before_run", "E001L", pins_l, "w", expect_code="DENY_PARENT_REVOKED")
        set_ledger(base_entries)

    # 5. ledger: unavailable mid-run, child revoked mid-run (fresh E011O)
    if want("ledger"):
        run_exp("fresh_E011O_ledger_unavailable_mid_run", "E011O", sets["E011O"], "exp_work",
                during={"after": ACTION_AFTER, "do": lambda: B.unavailable.add(LEDGER_OBJ)}, expect_pub="DENY_LEDGER_UNAVAILABLE")
        B.unavailable.discard(LEDGER_OBJ)
        syn = json.loads(blob_bytes(sets["E011O"]["synthetic_expect.json"]))
        run_exp("fresh_E011O_child_revoked_mid_run", "E011O", sets["E011O"], "exp_work",
                during={"after": ACTION_AFTER, "do": lambda: revoke(syn["allowlist_id"])}, expect_pub="DENY_REVOKED")
        set_ledger(base_entries)
    pg_stop()
    print(json.dumps({"cases": len(RESULTS), "failed": [r["case"] for r in RESULTS if not r.get("pass")]}))


def with_generations(parent_pins: dict, prefix: str) -> dict:
    """The B2 rehearsal record has no object_generations (it was never uploaded): add them as the driver does at upload."""
    rec = json.loads(blob_bytes(parent_pins["checkpoint.json"]))
    rec["object_generations"] = {n: int(parent_pins[n]["generation"]) for n in rec["files"]}
    B.put(prefix + "checkpoint.json", json.dumps(rec, indent=1, sort_keys=True).encode())
    return B.pin(prefix + "checkpoint.json")


def versioned_parent(ck: Path, prefix: str, child_pins: dict) -> dict:
    """TEST FIXTURE: the synthetic E000 rehearsal checkpoint re-recorded with document_integrity computed from the signed
    synthetic manifest (as the remediated export_checkpoint writes it). Bytes of db.dump/roles.sql/manifest/allowlist unchanged."""
    syn = json.loads(blob_bytes(child_pins["synthetic_expect.json"]))
    exp = mg.expected_from_manifest((ck / "manifest.json").read_bytes(), syn["manifest_sha256"])
    gens = {}
    for n in ("db.dump", "roles.sql", "manifest.json", "allowlist.signed.json"):
        gens[n] = B.put(prefix + n, (ck / n).read_bytes())
    rec = json.loads((ck / "checkpoint.json").read_text())
    rec["document_integrity"] = {"version": mg.INTEGRITY_VERSION, "digest": exp["digest"]}
    rec["object_generations"] = gens
    B.put(prefix + "checkpoint.json", json.dumps(rec, indent=1, sort_keys=True).encode())
    return {f"parent/{n}": B.pin(prefix + n) for n in ("checkpoint.json", *gens)}


def rewrite_record(ck: Path, prefix: str, mutate) -> dict:
    tmp = WORK.parent / "tmp_ck"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(ck, tmp)
    rec = json.loads((tmp / "checkpoint.json").read_text())
    rec.pop("object_generations", None)
    mutate(rec)
    (tmp / "checkpoint.json").write_text(json.dumps(rec, indent=1, sort_keys=True))
    return upload_checkpoint(tmp, prefix)


def tamper_checkpoint(ck: Path, prefix: str) -> dict:
    """An operator-consistent tampered checkpoint: restore, change one document's metadata as superuser, dump again and
    record the new dump digest, so every byte/generation check passes and only the runtime document check can deny."""
    import psycopg
    admin = pg_fresh()
    url = restore_db(ck, "tamper_src", admin, owners=True)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("ALTER TABLE rag.documents DISABLE TRIGGER ALL")
        c.execute("UPDATE rag.documents SET metadata = metadata || '{\"programme_id\":\"P-tampered\"}' "
                  "WHERE document_id = (SELECT min(document_id) FROM rag.documents)")
        c.execute("ALTER TABLE rag.documents ENABLE TRIGGER ALL")
    tmp = WORK.parent / "tmp_ck"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(ck, tmp)
    rec = json.loads((tmp / "checkpoint.json").read_text())
    subprocess.run(["pg_dump", "-Fc", "--create", "-f", str(tmp / "db.dump"), url],
                   check=True)
    rec.pop("object_generations", None)
    rec["files"]["db.dump"] = sha((tmp / "db.dump").read_bytes())
    (tmp / "checkpoint.json").write_text(json.dumps(rec, indent=1, sort_keys=True))
    pg_stop()
    return upload_checkpoint(tmp, prefix)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        note("orchestrator_error", outcome="ERROR", **{"pass": False, "trace": traceback.format_exc()[-2000:]})
        sys.exit(1)
