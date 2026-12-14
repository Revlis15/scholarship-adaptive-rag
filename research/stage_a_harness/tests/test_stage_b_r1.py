"""Stage B-R1 minimal gates: RA-01 freshness across staging / parent restore / reader / rerank / publication and route
exclusion, RA-02 root-only parent, RA-03 strict label-free runtime queries, RA-04 destination allowlist.

Run: python -m unittest tests.test_stage_b_r1 -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Synthetic fixtures only (tests/fixtures.py). The optional real-projection case reads the local label-free file named by
$SL26_DEV_PROJECTION (qid/question only) and never prints its content. Evidence: $B_R1_EVIDENCE (JSON), content-free.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import admission_gate as ag  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import metadata_guard as mg  # noqa: E402
import runtime_inputs as ri  # noqa: E402
import stage_b_r1 as R1  # noqa: E402
from fixtures import TEST_LEDGER, World, ledger_bytes  # noqa: E402

EVIDENCE: list[dict] = []


def note(finding, case, **kw):
    EVIDENCE.append({"finding": finding, "case": case, **kw})


def tearDownModule():
    out = os.environ.get("B_R1_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-b-r1-test-evidence-v1", "cases": EVIDENCE}, indent=1, sort_keys=True,
                                        default=str), "utf-8")


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def decide(w, expect, pins=None, restore=None):
    pins = w.pins if pins is None else pins
    classes = ag.classify_pins(pins, {"b0/remediation/trust.json": "authority", TEST_LEDGER: "authority"})
    ob = ag.ObservedBucket(w.bucket, classes)
    ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(ob, TEST_LEDGER))
    return ag.admit(ob, pins, expect, trust_pin=w.trust_pin(), ledger=ledger, restore_checkpoint=restore), ob, ledger


# ======================================================================== RA-01 staging under live authority
class StagingFreshness(unittest.TestCase):
    """stage_after_admission with LiveAuthority on a monitored ledger (fake monotonic clock)."""

    def setUp(self):
        self.w = World(with_parent=True)
        self.clock = Clock()
        self.d, self.ob, _ = decide(self.w, self.w.expectation())
        self.assertEqual(self.d.status, "ALLOWED", self.d.detail)
        self.ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER), clock=self.clock)
        self.ledger.refresh()
        self.auth = lf.LiveAuthority(self.ledger, self.d.node)
        self.tmp = tempfile.TemporaryDirectory()
        self.dest = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, ob=None, **kw):
        return ag.stage_after_admission(ob or self.ob, self.w.pins, self.dest, self.d, authorize=self.auth.check,
                                        clock=self.clock, **kw)

    def written(self):
        return sorted(p.relative_to(self.dest).as_posix() for p in self.dest.rglob("*") if p.is_file())

    def test_all_allowed(self):
        receipt = self.stage()
        note("RA-01", "staging_allowed", staged=len(receipt), checks=len(self.auth.checks))
        self.assertEqual(len(receipt), len(self.w.pins))
        self.assertEqual(len(self.auth.checks), 2 * len(self.w.pins))

    def test_revocation_mid_staging_discards_inflight_bytes(self):
        """The parent is revoked while the 3rd object is being read; the monitor refreshes during the read."""
        w, ledger = self.w, self.ledger
        reads = {"n": 0}

        class Revoking(ag.ObservedBucket):
            def get_blob(inner, name, generation=None, **kw):  # noqa: N805
                blob = ag.ObservedBucket.get_blob(inner, name, generation, **kw)
                reads["n"] += 1
                if reads["n"] == 3:
                    w.revoke("ALLOWLIST", w.parent["allowlist_id"])
                    ledger.refresh()  # monitor tick during the in-flight read
                return blob

        ob = Revoking(w.bucket, self.ob.classes)
        with self.assertRaises(ag.AdmissionStop) as e:
            self.stage(ob=ob)
        files = self.written()
        note("RA-01", "revocation_mid_staging", code=e.exception.code, step=e.exception.detail, files_written=len(files),
             objects_read=len(ob.content_reads()))
        self.assertEqual(e.exception.code, "DENY_PARENT_REVOKED")
        self.assertEqual(e.exception.detail, "stage_post_read")
        self.assertEqual(len(files), 2)  # the object read during the revocation was never written

    def test_ledger_stale_before_protected_download(self):
        self.clock.t += 61  # no successful refresh for > 60 s (monitor failing)
        with self.assertRaises(ag.AdmissionStop) as e:
            self.stage()
        note("RA-01", "stale_before_download", code=e.exception.code, protected_reads=len(self.ob.protected_reads()))
        self.assertEqual(e.exception.code, "DENY_LEDGER_STALE")
        self.assertEqual(self.ob.protected_reads(), [])
        self.assertEqual(self.written(), [])

    def test_ledger_unavailable_before_protected_download(self):
        self.w.bucket.unavailable.add(TEST_LEDGER)
        ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER), clock=self.clock)
        with self.assertRaises(lf.LedgerDenied):
            ledger.refresh()
        self.auth = lf.LiveAuthority(ledger, self.d.node)  # never read successfully
        with self.assertRaises(ag.AdmissionStop) as e:
            self.stage()
        note("RA-01", "unavailable_before_download", code=e.exception.code, protected_reads=len(self.ob.protected_reads()))
        self.assertEqual(e.exception.code, "DENY_LEDGER_UNAVAILABLE")
        self.assertEqual(self.ob.protected_reads(), [])

    def test_freshness_expiry_during_long_read(self):
        """A single read outlasts the staleness bound while the monitor cannot refresh: bytes are discarded."""
        clock = self.clock

        class Slow(ag.ObservedBucket):
            def get_blob(inner, name, generation=None, **kw):  # noqa: N805
                blob = ag.ObservedBucket.get_blob(inner, name, generation, **kw)
                if name.endswith("db.dump"):
                    clock.t += 61
                return blob

        ob = Slow(self.w.bucket, self.ob.classes)
        with self.assertRaises(ag.AdmissionStop) as e:
            self.stage(ob=ob)
        files = self.written()
        note("RA-01", "expiry_during_long_read", code=e.exception.code, step=e.exception.detail,
             dump_written=any(f.endswith("db.dump") for f in files))
        self.assertEqual((e.exception.code, e.exception.detail), ("DENY_LEDGER_STALE", "stage_post_read"))
        self.assertFalse(any(f.endswith("db.dump") for f in files))

    def test_staging_deadline(self):
        clock = self.clock

        class Slow(ag.ObservedBucket):
            def get_blob(inner, name, generation=None, **kw):  # noqa: N805
                clock.t += 10
                self_ledger.refresh()  # authority stays fresh; only the bound is exceeded
                return ag.ObservedBucket.get_blob(inner, name, generation, **kw)

        self_ledger = self.ledger
        with self.assertRaises(ag.AdmissionStop) as e:
            self.stage(ob=Slow(self.w.bucket, self.ob.classes), deadline_s=25)
        note("RA-01", "staging_deadline", code=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_STAGING_DEADLINE")


# ======================================================================== RA-01 driver integration
class DriverStaging(unittest.TestCase):
    """driver.step_exp: monitor from admission on; mid-staging revocation -> DENIED_DURING_STAGING, inputs discarded, no
    subprocess; publication gate unchanged."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        work = Path(self.tmp.name)
        (work / "evidence").mkdir()
        self.w = World(with_parent=True)
        import driver
        self.driver = driver
        self.calls = []
        self.patches = [mock.patch.object(driver, "WORK", work), mock.patch.object(driver, "EV", work / "evidence"),
                        mock.patch.object(driver, "load_exp_pins", lambda eid, mode: (self.bucket, {"objects": self.w.pins})),
                        mock.patch.object(driver, "exp_expectation", lambda b, pins, eid, mode: self.w.expectation()),
                        mock.patch.object(driver, "e000_env", lambda: {}),
                        mock.patch.dict(os.environ, {"EXP_ID": "E021H", "EXP_MODE": "real", "TRUST_OBJECT": "b0/remediation/trust.json",
                                                     "TRUST_GENERATION": str(self.w.trust_pin()["generation"]),
                                                     "TRUST_SHA256": self.w.trust_pin()["sha256"], "REVOCATION_OBJECT": TEST_LEDGER,
                                                     "INPUT_PIN_OBJECT": "pins/syn.json", "INPUT_PIN_GENERATION": "1",
                                                     "INPUT_PIN_SHA256": "0" * 64, "LEDGER_REFRESH_S": "0.1"})]
        for p in self.patches:
            p.start()
        self.bucket = self.w.bucket

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def fake_sh(self, cmd, **kw):
        self.calls.append(cmd)
        (self.driver.WORK / "exp_work" / "rankings.jsonl").write_text('{"qid":"q1"}\n')
        return subprocess.CompletedProcess(cmd, 0, "{}", "")

    def test_mid_staging_revocation_driver(self):
        w = self.w
        inner = w.bucket
        state = {"n": 0}

        class Slow:  # the parent dump read takes long enough for the monitor (0.1 s) to see a revocation
            def get_blob(self, name, generation=None, **kw):
                b = inner.get_blob(name, generation, **kw)
                if name.endswith("db.dump") and generation is not None:
                    state["n"] += 1
                    w.revoke("ALLOWLIST", w.parent["allowlist_id"])
                    time.sleep(0.6)
                return b

            def blob(self, name):
                raise AssertionError("no write expected")

        self.bucket = Slow()
        with mock.patch.object(self.driver, "sh", self.fake_sh):
            ok = self.driver.step_exp()
        stg = json.loads((self.driver.EV / "exp_staging.json").read_text())
        note("RA-01", "driver_mid_staging_revocation", ok=ok, status=stg["status"], code=stg["code"],
             inputs_left=(self.driver.WORK / "exp_inputs").exists(), subprocess_calls=len(self.calls),
             authority_checks=len(stg["authority_checks"]))
        self.assertFalse(ok)
        self.assertEqual(stg["status"], "DENIED_DURING_STAGING")
        self.assertEqual(stg["code"], "DENY_PARENT_REVOKED")
        self.assertFalse((self.driver.WORK / "exp_inputs").exists())
        self.assertEqual(self.calls, [])

    def test_allowed_stages_with_live_checks_then_publishes(self):
        with mock.patch.object(self.driver, "sh", self.fake_sh):
            self.driver.step_exp()
        stg = json.loads((self.driver.EV / "exp_staging.json").read_text())
        pub = json.loads((self.driver.EV / "exp_publication.json").read_text())
        steps = [c["step"] for c in stg["authority_checks"]]
        note("RA-01", "driver_staging_live_checks", first=steps[0], last=steps[-1], checks=len(steps), publication=pub["status"])
        self.assertEqual(steps[0], "staging_start")
        self.assertEqual(steps[-1], "staging_complete")
        self.assertEqual(steps.count("stage_pre_read"), len(self.w.pins))
        self.assertEqual(pub["status"], "ALLOWED")

    def test_revocation_before_publication(self):
        def sh(cmd, **kw):
            self.fake_sh(cmd)
            self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        with mock.patch.object(self.driver, "sh", sh):
            ok = self.driver.step_exp()
        pub = json.loads((self.driver.EV / "exp_publication.json").read_text())
        note("RA-01", "revocation_before_publication", ok=ok, publication=pub["status"], code=pub.get("code"),
             rankings_published=(self.driver.EV / "rankings.jsonl").exists())
        self.assertEqual((pub["status"], pub.get("code")), ("DENIED", "DENY_REVOKED"))
        self.assertFalse((self.driver.EV / "rankings.jsonl").exists())


# ======================================================================== RA-01 parent restore -> reader boundaries
class FakeCursor(list):
    def fetchone(self):
        return self[0] if self else None


class FakePg:
    """psycopg.connect double: records SQL; answers the version / migration queries."""

    def __init__(self, log):
        self.log = log

    def __call__(self, url, autocommit=False):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, params=None):
        text = q if isinstance(q, str) else repr(q)
        self.log.append(("sql", text[:80]))
        if "server_version" in text:
            return FakeCursor([("17.12 (fake)", "0.8.7")])
        if "rag_schema_migrations" in text:
            return FakeCursor([(f"000{i}_x",) for i in range(1, 9)])
        return FakeCursor()


class ParentRestoreBoundaries(unittest.TestCase):
    """exp_gcp.restore_parent with mocked PostgreSQL tools: the live gate runs before restore, after restore (discarding
    the restored database) and before the first reader; the state file is the monitor's output."""

    def setUp(self):
        import exp_gcp
        self.x = exp_gcp
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.inputs = root / "inputs"
        pdir = self.inputs / "parent"
        pdir.mkdir(parents=True)
        man = self.inputs / "corpus" / "sanitized-extended"
        man.mkdir(parents=True)
        manifest = b'{"synthetic": true}'
        (man / "manifest.json").write_bytes(manifest)
        files = {"db.dump": b"SYN-DUMP", "roles.sql": b"-- roles", "allowlist.signed.json": b"{}", "manifest.json": manifest}
        for n, d in files.items():
            (pdir / n).write_bytes(d)
        self.rec = {"approval_digest": "p" * 64, "allowlist_id": "syn-parent-gcpresearch", "experiment": "SYN-ROOT", "parent": None,
                    "index": {"index_id": "syn-parent-idx", "binding_sha256": "b" * 64, "member_digest": "m" * 64,
                              "content_digest": "c" * 64, "index_identity": "i" * 64, "chunks": 3},
                    "files": {n: hashlib.sha256(d).hexdigest() for n, d in files.items()},
                    "roles": {"app": "a", "approver": "b", "rag": "c", "reader": "d"}}
        (pdir / "checkpoint.json").write_bytes(json.dumps(self.rec).encode())
        self.expect = {"parent_pins": {"payload_sha256": "p" * 64, "allowlist_id": "syn-parent-gcpresearch",
                                       "index_id": "syn-parent-idx", "pipeline_config_hash": "h" * 64},
                       "corpus_label": "syn", "epoch": 3}
        now = datetime.now(UTC)
        self.child = lf.ApprovalNode("syn-child-gcpresearch", 3, now - timedelta(hours=1), now + timedelta(hours=1), "c" * 64)
        self.state = root / "ledger_state.json"
        self.gen = 10
        self.write_state([])
        self.log = []

    def tearDown(self):
        self.x.GATE = None
        self.x.PARENT_NODE = None
        self.tmp.cleanup()

    def write_state(self, entries):
        self.gen += 1
        lf.write_state(self.state, {"schema": lf.STATE_SCHEMA, "status": "OK", "generation": self.gen, "sha256": "s" * 64,
                                    "entries": [list(e) for e in entries], "checked_utc": "t", "checked_epoch": time.time()})

    def run_restore(self, revoke_on):
        x = self.x
        x.GATE = lf.FreshnessGate(self.state, self.child)
        owner = mock.Mock()
        owner.payload.allowlist_id, owner.payload.approval_epoch = "syn-child-gcpresearch", 3
        now = datetime.now(UTC)
        owner.payload.issued_at, owner.payload.expires_at, owner.digest = now - timedelta(hours=1), now + timedelta(hours=1), "c" * 64
        parent = mock.Mock()
        parent.digest = "p" * 64
        parent.payload.allowlist_id, parent.payload.approval_epoch = "syn-parent-gcpresearch", 3
        parent.payload.issued_at, parent.payload.expires_at = now - timedelta(hours=1), now + timedelta(hours=1)
        parent.payload.binding.index_id, parent.payload.binding.pipeline_config_hash = "syn-parent-idx", "h" * 64

        def run(cmd, **kw):
            self.log.append(("run", " ".join(cmd[:2])))
            if revoke_on and cmd[:2] == revoke_on:
                self.write_state([("ALLOWLIST", "syn-parent-gcpresearch")])
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        def reader(url):
            self.log.append(("reader", "open"))
            raise RuntimeError("reader reached")

        with mock.patch.object(x.subprocess, "run", run), mock.patch.object(x.psycopg, "connect", FakePg(self.log)), \
                mock.patch.object(x, "verify_allowlist", lambda *a, **k: parent), mock.patch.object(x, "connect", reader), \
                mock.patch.object(x.base, "apply_live_ledger", lambda *a: "applied"):
            receipt = {"experiment": "E021H"}
            try:
                x.restore_parent("postgresql://x@127.0.0.1/postgres", "pw", self.inputs, {}, {}, self.expect, receipt, owner=owner)
                outcome = "COMPLETED"
            except lf.LedgerDenied as e:
                outcome = e.code
            except RuntimeError as e:
                outcome = str(e)
        return outcome, receipt, [s for s in x.GATE.checks]

    def kinds(self):
        return [k + ":" + v for k, v in self.log]

    def test_revocation_before_restore(self):
        outcome, receipt, checks = self.run_restore(revoke_on=["pg_restore", "--list"])
        log = self.kinds()
        note("RA-01", "revocation_before_restore", outcome=outcome, checks=checks, pg_restore_data=any("--exit-on-error" in k for k in log),
             create_database=any("CREATE DATABASE" in k for k in log), reader=("reader:open" in log))
        self.assertEqual(outcome, "DENY_PARENT_REVOKED")
        self.assertEqual(checks[-1]["step"], "parent_restore_pre")
        self.assertFalse(any("--exit-on-error" in k for k in log))
        self.assertFalse(any("CREATE DATABASE" in k for k in log))
        self.assertNotIn("reader:open", log)

    def test_revocation_after_restore_before_reader(self):
        outcome, receipt, checks = self.run_restore(revoke_on=["pg_restore", "--exit-on-error"])
        log = self.kinds()
        note("RA-01", "revocation_after_restore_before_reader", outcome=outcome, last_check=checks[-1],
             state=receipt["parent"]["state"], discard=receipt["parent"].get("discard"), reader=("reader:open" in log))
        self.assertEqual(outcome, "DENY_PARENT_REVOKED")
        self.assertEqual(checks[-1]["step"], "parent_restore_post")
        self.assertEqual(receipt["parent"]["state"], "DISCARDED_AUTHORITY_LAPSED")
        self.assertTrue(any("DROP DATABASE" in k for k in log))
        self.assertNotIn("reader:open", log)

    def test_no_revocation_reaches_reader_after_three_checks(self):
        outcome, receipt, checks = self.run_restore(revoke_on=None)
        steps = [c["step"] for c in checks]
        note("RA-01", "restore_boundaries_allowed", outcome=outcome, steps=steps)
        self.assertEqual(outcome, "reader reached")
        # A-02: verify before the protected parent files are processed; post-restore check before ANALYZE; after ANALYZE
        self.assertEqual(steps, ["parent_verify_pre", "parent_restore_pre", "parent_restore_post", "parent_analyze_post",
                                 "parent_reader_open"])
        self.assertEqual(self.x.GATE.node.ids(), ["syn-child-gcpresearch", "syn-parent-gcpresearch"])


# ======================================================================== RA-01 routes and rerank
class RouteExclusion(unittest.TestCase):
    def test_route_matrix(self):
        def code(route, eid, env):
            try:
                return "ALLOWED_B_R1" if R1.assert_route(route, eid, env) else "OUT_OF_SCOPE"
            except R1.ScopeDenied as e:
                return e.code
        scoped = {R1.SCOPE_ENV: R1.SCOPE}
        got = {
            "exp_E041R": code("exp", "E041R", {}),
            "exprestore_E041R": code("exprestore", "E041R", {}),
            "restore_declared": code("restore", None, scoped),
            "e000restore_declared": code("e000restore", None, scoped),
            "b0_declared": code("b0", None, scoped),
            "exp_E021H_declared": code("exp", "E021H", scoped),
            "exprestore_E021H_stage_a": code("exprestore", "E021H", {}),
            "unknown_scope": code("exp", "E021H", {R1.SCOPE_ENV: "other"}),
        }
        note("RA-01", "route_matrix", **got)
        self.assertEqual(got, {"exp_E041R": "ALLOWED_B_R1", "exprestore_E041R": "DENY_ROUTE_EXCLUDED",
                               "restore_declared": "DENY_ROUTE_EXCLUDED", "e000restore_declared": "DENY_ROUTE_EXCLUDED",
                               "b0_declared": "DENY_ROUTE_EXCLUDED", "exp_E021H_declared": "DENY_SCOPE_EXPERIMENT",
                               "exprestore_E021H_stage_a": "OUT_OF_SCOPE", "unknown_scope": "DENY_SCOPE_UNKNOWN"})

    def test_driver_main_refuses_standalone_restore(self):
        import driver
        with tempfile.TemporaryDirectory() as t, mock.patch.object(driver, "EV", Path(t)), \
                mock.patch.object(sys, "argv", ["driver.py", "exprestore"]), \
                mock.patch.dict(os.environ, {"EXP_ID": "E041R"}), \
                mock.patch.object(driver, "step_exp_restore", side_effect=AssertionError("must not run")), \
                mock.patch.object(driver, "upload_evidence", side_effect=AssertionError("no upload")):
            rc = driver.main()
            summary = json.loads((Path(t) / "exprestore_summary.json").read_text())
        with tempfile.TemporaryDirectory() as t, mock.patch.object(driver, "EV", Path(t)), \
                mock.patch.object(sys, "argv", ["driver.py", "restore"]), \
                mock.patch.dict(os.environ, {R1.SCOPE_ENV: R1.SCOPE}), \
                mock.patch.object(driver, "step_restore", side_effect=AssertionError("must not run")):
            rc2 = driver.main()
            s2 = json.loads((Path(t) / "restore_summary.json").read_text())
        note("RA-01", "driver_main_route_denied", exprestore=(rc, summary["route_denied"]), restore=(rc2, s2["route_denied"]))
        self.assertEqual((rc, summary["route_denied"]), (1, "DENY_ROUTE_EXCLUDED"))
        self.assertEqual((rc2, s2["route_denied"]), (1, "DENY_ROUTE_EXCLUDED"))

    def test_step_exp_restore_and_subprocess_restore_guarded(self):
        import driver
        import exp_gcp
        with mock.patch.dict(os.environ, {"EXP_ID": "E041R", "EXP_MODE": "real"}), \
                mock.patch.object(driver, "exp_id", lambda: ("E041R", "real")), \
                mock.patch.object(driver, "load_exp_pins", side_effect=AssertionError("nothing may be read")):
            with self.assertRaises(R1.ScopeDenied) as e1:
                driver.step_exp_restore()
        args = mock.Mock(exp="E041R", mode="real", checkpoint=Path("/nonexistent"))
        with self.assertRaises(R1.ScopeDenied) as e2:
            exp_gcp.restore_main(args)
        note("RA-01", "restore_code_guards", driver=e1.exception.code, subprocess=e2.exception.code)
        self.assertEqual((e1.exception.code, e2.exception.code), ("DENY_ROUTE_EXCLUDED", "DENY_ROUTE_EXCLUDED"))

    def test_admission_restore_route_denied_in_scope(self):
        w = World(with_parent=True)
        rs = w.checkpoint_for_restore()
        roots = {w.parent_record_sha: {}}
        d, ob, _ = decide(w, w.expectation(root_checkpoints=roots), restore=rs)
        note("RA-01", "admission_restore_in_scope", code=d.code, protected_reads=len(ob.protected_reads()))
        self.assertEqual(d.code, "DENY_ROUTE_EXCLUDED")
        self.assertEqual(ob.protected_reads(), [])

    def test_rerank_gate_before_scoring(self):
        scored, checks = [], []
        cands = [("c1", 0.9), ("c2", 0.8), ("c3", 0.7)]

        def ok(step):
            checks.append(step)

        out = R1.guarded_rerank(ok, cands, lambda ids: scored.append(ids) or [0.1, 0.5, 0.5])

        def deny(step):
            raise lf.LedgerDenied("DENY_PARENT_REVOKED", step)

        scored2 = []
        with self.assertRaises(lf.LedgerDenied):
            R1.guarded_rerank(deny, cands, lambda ids: scored2.append(ids) or [1, 2, 3])
        note("RA-01", "rerank_gate", order=[c for c, _ in out], checks=checks, scored_after_denial=len(scored2))
        self.assertEqual([c for c, _ in out], ["c2", "c3", "c1"])  # ties keep dense order
        self.assertEqual(checks, ["rerank"])
        self.assertEqual(scored2, [])


# ======================================================================== RA-02 root-only parent
class RootOnlyParent(unittest.TestCase):
    def world(self, record_mutate=None):
        w = World(with_parent=False)
        w.with_parent = True

        def mutate(rec):
            rec.update({"experiment": "SYN-ROOT", "parent": None})
            if record_mutate:
                record_mutate(rec)
        w.set_parent(record_mutate=mutate)
        return w

    def roots(self, w, **over):
        pin = w.pins["parent/checkpoint.json"]
        root = {"experiment": "SYN-ROOT", "execution": "syn-root-run", "prefix": pin["object"].rsplit("/", 1)[0] + "/",
                "checkpoint_generation": pin["generation"], "approval_digest": w.parent_digest,
                "allowlist_id": w.parent["allowlist_id"], "index_id": w.parent["index_id"], "index_identity": "i" * 64,
                "legacy_policy": None}
        root.update(over)
        return {pin["sha256"]: root}

    def run_case(self, case, w, roots, expect_code, **kw):
        q = w.pins["queries.jsonl"]
        d, ob, _ = decide(w, w.expectation(root_checkpoints=roots, queries_sha256=q["sha256"], queries_object=q["object"], **kw))
        note("RA-02", case, status=d.status, code=d.code, protected_reads=len(ob.protected_reads()),
             chain=d.node.ids() if d.node else None)
        self.assertEqual(d.code, expect_code, f"{case}: {d.detail}")
        self.assertEqual(ob.protected_reads(), [])
        return d

    def test_exact_root_accepted(self):
        w = self.world()
        d = self.run_case("root_accepted", w, self.roots(w), "ALLOWED")
        self.assertEqual(d.checks["chain_depth"], 1)
        self.assertEqual(d.checks["root_parent"]["status"], "ROOT_VERIFIED")

    def test_parent_with_ancestor_denied(self):
        w = self.world(lambda r: r.update(parent={"approval_digest": "g" * 64, "index": {"index_id": "g"}}))
        self.run_case("parent_has_ancestor", w, self.roots(w), "DENY_PARENT_NOT_ROOT")

    def test_unknown_lineage_denied(self):
        w = self.world(lambda r: r.pop("parent"))
        self.run_case("lineage_field_missing", w, self.roots(w), "DENY_LINEAGE_UNKNOWN")

    def test_not_an_approved_root(self):
        w = self.world()
        self.run_case("arbitrary_checkpoint", w, {"0" * 64: next(iter(self.roots(w).values()))}, "DENY_PARENT_NOT_APPROVED_ROOT")

    def test_substitution_generation(self):
        w = self.world()
        roots = self.roots(w, checkpoint_generation=w.pins["parent/checkpoint.json"]["generation"] + 1)
        self.run_case("wrong_checkpoint_generation", w, roots, "DENY_PARENT_SUBSTITUTION")

    def test_substitution_identity(self):
        w = self.world()
        self.run_case("wrong_index_identity", w, self.roots(w, index_identity="x" * 64), "DENY_PARENT_SUBSTITUTION")

    def test_missing_compatibility_policy(self):
        w = self.world()
        self.run_case("compatibility_policy_missing", w, self.roots(w, legacy_policy="sl26-legacy-checkpoint-v1"),
                      "DENY_COMPATIBILITY_POLICY_MISSING")

    def test_revoked_parent(self):
        w = self.world()
        w.revoke("ALLOWLIST", w.parent["allowlist_id"])
        self.run_case("revoked_root_parent", w, self.roots(w), "DENY_PARENT_REVOKED")

    def test_chain_depth_and_grandparent(self):
        now = datetime.now(UTC)
        roots = {"r": {"approval_digest": "p" * 64}}
        g = lf.ApprovalNode("g", 3, now, now + timedelta(hours=1), "g" * 64)
        p = lf.ApprovalNode("p", 3, now, now + timedelta(hours=1), "p" * 64, g)
        c = lf.ApprovalNode("c", 3, now, now + timedelta(hours=1), "c" * 64, p)
        other = lf.ApprovalNode("c", 3, now, now + timedelta(hours=1), "c" * 64,
                                lf.ApprovalNode("o", 3, now, now + timedelta(hours=1), "o" * 64))
        codes = {}
        for name, n in (("grandparent", c), ("non_root_parent", other)):
            try:
                R1.check_chain_depth(n, roots)
                codes[name] = "ALLOWED"
            except R1.ScopeDenied as e:
                codes[name] = e.code
        codes["root_only"] = R1.check_chain_depth(lf.ApprovalNode("c", 3, now, now + timedelta(hours=1), "c" * 64,
                                                                  lf.ApprovalNode("p", 3, now, now + timedelta(hours=1), "p" * 64)), roots)
        note("RA-02", "chain_depth", **codes)
        self.assertEqual(codes, {"grandparent": "DENY_PARENT_NOT_ROOT", "non_root_parent": "DENY_PARENT_NOT_APPROVED_ROOT",
                                 "root_only": 1})

    def test_real_root_constants_consistent(self):
        """The real root (vpzbb) equals the D-4C legacy pin, the E004M approval constants and a fresh-build experiment."""
        import exp_config as C
        (sha, root), = R1.ROOT_CHECKPOINTS.items()
        legacy = mg.LEGACY_CHECKPOINTS[sha]
        p = C.PARENTS["E004M"]
        same = {"legacy_prefix": legacy["prefix"] == root["prefix"],
                "legacy_generation": legacy["checkpoint_generation"] == root["checkpoint_generation"],
                "legacy_identity": (legacy["approval_digest"], legacy["allowlist_id"], legacy["index_id"]) == (
                    root["approval_digest"], root["allowlist_id"], root["index_id"]),
                "e004m_constants": (p["payload_sha256"], p["allowlist_id"], p["index_id"]) == (
                    root["approval_digest"], root["allowlist_id"], root["index_id"]),
                "e004m_fresh_build": C.EXPERIMENTS["E004M"]["parent"] is None,
                "policy": root["legacy_policy"] == mg.LEGACY_POLICY,
                "b_r1_not_a_root": not any(r["experiment"] in R1.EXPERIMENTS for r in R1.ROOT_CHECKPOINTS.values())}
        note("RA-02", "real_root_constants", **same)
        self.assertTrue(all(same.values()), same)

    def test_real_root_record_rules(self):
        (sha, root), = R1.ROOT_CHECKPOINTS.items()
        rec = {"experiment": "E004M", "approval_digest": root["approval_digest"], "allowlist_id": root["allowlist_id"],
               "index": {"index_id": root["index_id"], "index_identity": root["index_identity"]}, "parent": None}
        codes = {"exact": R1.check_root_record(sha, rec, legacy_policy=mg.LEGACY_POLICY)["status"]}
        for name, r, pol, s in (("no_policy", rec, None, sha), ("parent_missing", {k: v for k, v in rec.items() if k != "parent"}, mg.LEGACY_POLICY, sha),
                                ("other_legacy_checkpoint", rec, mg.LEGACY_POLICY, "a" * 64)):
            try:
                R1.check_root_record(s, r, legacy_policy=pol)
                codes[name] = "ALLOWED"
            except R1.ScopeDenied as e:
                codes[name] = e.code
        note("RA-02", "real_root_record_rules", **codes)
        self.assertEqual(codes, {"exact": "ROOT_VERIFIED", "no_policy": "DENY_COMPATIBILITY_POLICY_MISSING",
                                 "parent_missing": "DENY_LINEAGE_UNKNOWN", "other_legacy_checkpoint": "DENY_PARENT_NOT_APPROVED_ROOT"})


# ======================================================================== RA-03 strict label-free queries
def canonical(rows):
    return ri.project_runtime_queries(rows)


class StrictRuntimeQueries(unittest.TestCase):
    def setUp(self):
        self.rows = [{"qid": f"SYN-DEV-{i:03d}", "question": f"Câu hỏi tổng hợp số {i}?"} for i in range(5)]
        self.data = canonical(self.rows)
        self.spec = {"count": 5, "sha256": hashlib.sha256(self.data).hexdigest(),
                     "qids_sha256": R1.qids_digest([r["qid"] for r in self.rows])}
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def code(self, data, spec=None):
        p = Path(self.tmp.name) / f"q{len(os.listdir(self.tmp.name))}.jsonl"
        p.write_bytes(data)
        try:
            R1.load_dev_queries(p, spec or self.spec)
            return "ALLOWED"
        except ri.RuntimeInputDenied as e:
            return e.code

    def test_matrix(self):
        rows = self.rows
        altered = [dict(r) for r in rows]
        altered[2]["question"] = altered[2]["question"].replace("số", "so")
        other_split = [dict(r) for r in rows]
        other_split[4]["qid"] = "SYN-VAL-001"
        labelled = b"".join(json.dumps({**r, "groups": ["answer_kind:x"]}, ensure_ascii=False, sort_keys=True).encode() + b"\n" for r in rows)
        cohort = b"".join(json.dumps({**r, "cohort": "c"}, ensure_ascii=False, sort_keys=True).encode() + b"\n" for r in rows)
        got = {
            "exact": self.code(self.data),
            "extra_groups_label": self.code(labelled),
            "extra_cohort_label": self.code(cohort),
            "missing_field": self.code(canonical(rows[:4]) + json.dumps({"qid": "SYN-DEV-004"}).encode() + b"\n"),
            "duplicate_qid": self.code(canonical(rows[:4]) + canonical(rows[:1])),
            "wrong_split_qid": self.code(canonical(other_split)),
            "altered_text": self.code(canonical(altered)),
            "non_canonical_bytes": self.code(self.data.replace(b'", "', b'",  "', 1)),
            "missing_digest": self.code(self.data, {**self.spec, "sha256": "PENDING"}),
            "wrong_digest": self.code(self.data, {**self.spec, "sha256": "0" * 64}),
        }
        note("RA-03", "strict_matrix", **got)
        self.assertEqual(got, {"exact": "ALLOWED", "extra_groups_label": "DENY_EVALUATOR_LABEL_IN_RUNTIME",
                               "extra_cohort_label": "DENY_EVALUATOR_LABEL_IN_RUNTIME", "missing_field": "DENY_QUERY_FIELDS",
                               "duplicate_qid": "DENY_QUERY_FIELDS", "wrong_split_qid": "DENY_QUERY_SPLIT",
                               "altered_text": "DENY_QUERY_DIGEST", "non_canonical_bytes": "DENY_QUERY_OBJECT",
                               "missing_digest": "DENY_QUERY_DIGEST_MISSING", "wrong_digest": "DENY_QUERY_DIGEST"})

    @unittest.skipUnless(os.environ.get("SL26_DEV_PROJECTION"), "local label-free projection not provided")
    def test_real_projection_exact_73(self):
        p = Path(os.environ["SL26_DEV_PROJECTION"])
        rows = R1.load_dev_queries(p)
        note("RA-03", "real_projection", count=len(rows), sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
             fields=sorted({k for r in rows for k in r}))
        self.assertEqual(len(rows), 73)

    def test_no_fallback_in_scope(self):
        """In the B-R1 branch of exp_gcp.main the strict loader is the only path (source check), and admission requires the
        pinned digest and the exact object."""
        src = (HERE.parent / "exp_gcp.py").read_text("utf-8")
        i = src.index("if scoped:  # RA-03")
        branch = src[i:src.index("elif", i)]
        w = World(with_parent=False)
        d1, ob1, _ = decide(w, w.expectation(root_checkpoints={}, queries_sha256=None, queries_object="queries/syn/queries.jsonl"))
        d2, ob2, _ = decide(w, w.expectation(root_checkpoints={}, queries_sha256=w.pins["queries.jsonl"]["sha256"],
                                             queries_object="queries/other.jsonl"))
        d3, _, _ = decide(w, w.expectation(root_checkpoints={}, queries_sha256=w.pins["queries.jsonl"]["sha256"],
                                           queries_object="queries/syn/queries.jsonl"))
        note("RA-03", "no_fallback", strict_only=("load_dev_queries" in branch and "load_queries(" not in branch),
             digest_missing=d1.code, wrong_object=d2.code, exact=d3.code, protected_reads=len(ob1.protected_reads()) + len(ob2.protected_reads()))
        self.assertIn("R1.load_dev_queries", branch)
        self.assertNotIn("load_queries(", branch)
        self.assertEqual((d1.code, d2.code, d3.code), ("DENY_QUERY_DIGEST_MISSING", "DENY_INVENTORY", "ALLOWED"))


# ======================================================================== RA-04 destinations
class DestinationGuard(unittest.TestCase):
    def test_runtime_and_operator_destinations(self):
        class Rec:
            def __init__(self):
                self.calls = []

            def blob(self, name):
                self.calls.append(name)
                return name

        inner = Rec()
        g = R1.GuardedBucket(inner, R1.runtime_destinations("E041R", "20261213T000000Z-sl-research-b-r1-abcde", scoped=True))
        ok = g.blob("evidence/exp/e041r/20261213T000000Z-sl-research-b-r1-abcde/exp_receipt.json")
        denied = {}
        for name in ("db-state/exp/e041r/20261213T000000Z-sl-research-b-r1-abcde/db.dump",
                     "db-state/exp/e004m/rem-synth-v11-tampered-20261211T140807Z/checkpoint.json",
                     "evidence/exp/e041r/20261213T000000Z-sl-research-b-r1-abcde/../../x",
                     "evidence/exp/e041r/other-run/receipt.json", "approvals/revocations/ledger.json"):
            try:
                g.blob(name)
                denied[name] = "WRITTEN"
            except R1.ScopeDenied as e:
                denied[name] = e.code
        stage_a = R1.runtime_destinations("E021H", "run1", scoped=False)
        op = {}
        for name in (R1.DEV_QUERIES["object"], "queries/stage-b-r1/other.jsonl", "db-state/exp/e004m/x"):
            try:
                op[name] = R1.check_destination(name, exact=R1.OPERATOR_DESTINATIONS) and "ALLOWED"
            except R1.ScopeDenied as e:
                op[name] = e.code
        try:
            R1.runtime_destinations("E041R", "bad/run", scoped=True)
            bad_run = "ALLOWED"
        except R1.ScopeDenied as e:
            bad_run = e.code
        note("RA-04", "destination_guard", approved=bool(ok), denied=denied, writes_reaching_bucket=inner.calls,
             stage_a_prefixes=stage_a, operator=op, bad_run_id=bad_run)
        self.assertEqual(inner.calls, ["evidence/exp/e041r/20261213T000000Z-sl-research-b-r1-abcde/exp_receipt.json"])
        self.assertTrue(all(v == "DENY_DESTINATION" for v in denied.values()), denied)
        self.assertEqual(op, {R1.DEV_QUERIES["object"]: "ALLOWED", "queries/stage-b-r1/other.jsonl": "DENY_DESTINATION",
                              "db-state/exp/e004m/x": "DENY_DESTINATION"})
        self.assertEqual(bad_run, "DENY_DESTINATION")
        self.assertEqual(stage_a, ("evidence/exp/e021h/run1/", "db-state/exp/e021h/run1/"))


if __name__ == "__main__":
    unittest.main()
