"""E041R final blocking corrections (A-01, A-02, C-01): publication boundary, bounded protected operations, exact model
generation pins and the owner-signed deployment binding. Synthetic fixtures only (synthetic-* keys, fake bucket, isolated
test ledger); nothing touches GCS, the authoritative ledger, the corpus or the owner key.

Run: python -m unittest tests.test_e041r_corrections -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Evidence: $E041R_CORR_EVIDENCE.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import deployment_binding as DB  # noqa: E402
import exp_config as C  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import reranker as RR  # noqa: E402
from fixtures import TEST_LEDGER, TRUST, FakeBucket, World  # noqa: E402

EVIDENCE: list[dict] = []


def note(area, case, **kw):
    EVIDENCE.append({"area": area, "case": case, **kw})


def tearDownModule():
    out = os.environ.get("E041R_CORR_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-e041r-corrections-test-evidence-v1", "cases": EVIDENCE}, indent=1,
                                        sort_keys=True, default=str), "utf-8")


def sign_binding(payload, private, key_id):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sig = Ed25519PrivateKey.from_private_bytes(private).sign(DB.canonical(payload))
    return json.dumps({"schema": DB.ENVELOPE_SCHEMA, "payload": payload,
                       "signature": {"alg": "Ed25519", "key_id": key_id,
                                     "value": base64.urlsafe_b64encode(sig).rstrip(b"=").decode()}}).encode()


# ======================================================================== A-01 publication boundary (driver.step_exp)
class PublicationBoundary(unittest.TestCase):
    def setUp(self):
        import driver
        self.d = driver
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        (self.work / "evidence").mkdir()
        self.w = World(with_parent=True)
        self.env = {"EXP_ID": "E041R", "EXP_MODE": "real", "TRUST_OBJECT": TRUST,
                    "TRUST_GENERATION": str(self.w.trust_pin()["generation"]), "TRUST_SHA256": self.w.trust_pin()["sha256"],
                    "REVOCATION_OBJECT": TEST_LEDGER, "INPUT_PIN_OBJECT": "pins/syn.json", "INPUT_PIN_GENERATION": "1",
                    "INPUT_PIN_SHA256": "0" * 64, "LEDGER_REFRESH_S": "0.1"}
        self.sh_calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def runner(self, rc=0, status="EXP_INFERENCE_COMPLETED", rows=2, expected=2, vectors=True):
        def sh(cmd, **kw):
            self.sh_calls.append(kw.get("timeout"))
            wd = Path(cmd[cmd.index("--work") + 1])
            with open(wd / "rankings.jsonl", "w") as f:
                for i in range(rows):
                    f.write(json.dumps({"qid": f"SYN-{i}", "status": "OK" if i < rows else "FAILED"}) + "\n")
            if vectors:
                (wd / "query_vectors.jsonl").write_text('{"qid":"SYN-0","embedding":[0.0]}\n')
            inf = {"status": "COMPLETED" if rows == expected else "INCOMPLETE", "expected": expected, "successful": rows}
            (self.d.EV / "exp_receipt.json").write_text(json.dumps({"status": status, "inference": inf}))
            return subprocess.CompletedProcess(cmd, rc, "{}", "")
        return sh

    def go(self, sh, extra_env=None, gate_hook=None, bucket=None):
        d, w = self.d, self.w
        real_gate = d.publication_gate
        calls = {"n": 0}

        def gate(ledger, decision):
            calls["n"] += 1
            if gate_hook:
                forced = gate_hook(calls["n"])
                if forced:
                    return forced
            return real_gate(ledger, decision)
        with mock.patch.object(d, "WORK", self.work), mock.patch.object(d, "EV", self.work / "evidence"), \
                mock.patch.object(d, "load_exp_pins", lambda eid, mode: (bucket or w.bucket, {"objects": w.pins})), \
                mock.patch.object(d, "exp_expectation", lambda b, pins, eid, mode: w.expectation()), \
                mock.patch.object(d, "e000_env", lambda: {}), mock.patch.object(d, "sh", sh), \
                mock.patch.object(d, "publication_gate", gate), mock.patch.object(d, "RUN_ID", "syn-run-a01"), \
                mock.patch.object(d, "BINDING_RECORD", {"object": "syn/binding.json", "generation": 7, "sha256": "b" * 64}), \
                mock.patch.dict(C.EXPERIMENTS["E041R"], {"payload_sha256": "5" * 64}), \
                mock.patch.dict(os.environ, {**self.env, **(extra_env or {})}):
            ok = d.step_exp()
        pub = json.loads((self.work / "evidence" / "exp_publication.json").read_text())
        writes = [x["object"] for x in self.w.bucket.writes if x["object"].startswith("evidence/exp/e041r/syn-run-a01/")]
        return ok, pub, writes, calls["n"]

    def assert_uncommitted(self, pub, writes):
        self.assertIsNone(pub["marker"])
        self.assertFalse(any(o.endswith("PUBLICATION_COMMIT.json") for o in writes))
        self.assertFalse((self.work / "evidence" / "rankings.jsonl").exists())
        self.assertFalse((self.work / "evidence" / "query_vectors.jsonl").exists())

    def test_committed_marker_binds_everything(self):
        ok, pub, writes, n = self.go(self.runner())
        marker = json.loads(self.w.bucket.get_blob(pub["marker"]["object"]).download_as_bytes())
        note("A-01", "committed", ok=ok, status=pub["status"], writes=writes, checks=[c["step"] for c in pub["checks"]],
             marker_keys=sorted(marker))
        self.assertTrue(ok)
        self.assertEqual(pub["status"], "COMMITTED")
        self.assertEqual(writes[-1], "evidence/exp/e041r/syn-run-a01/results/PUBLICATION_COMMIT.json")
        self.assertEqual(sorted(marker["artifacts"]), ["exp_receipt.json", "query_vectors.jsonl", "rankings.jsonl"])
        for name, a in marker["artifacts"].items():
            data = self.w.bucket.get_blob(a["object"], generation=a["generation"]).download_as_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), a["sha256"])
        self.assertEqual(marker["deployment_binding"]["sha256"], "b" * 64)
        self.assertEqual(marker["outcome"], "COMMITTED")
        self.assertEqual(marker["spec_sha256"], RR.SPEC_SHA256)
        self.assertEqual(marker["run_id"], "syn-run-a01")
        self.assertIsInstance(marker["authority"]["ledger_generation"], int)
        steps = [c["step"] for c in pub["checks"]]
        self.assertEqual(steps[0], "publication_start")
        self.assertEqual(steps[-1], "publication_commit")
        self.assertEqual(steps.count("publish_pre:rankings.jsonl") + steps.count("publish_post:rankings.jsonl"), 2)
        self.assertFalse((self.work / "evidence" / "rankings.jsonl").exists())  # never in the operational evidence
        self.assertFalse(any(x["kwargs"].get("timeout") is None for x in self.w.bucket.writes if "results/" in x["object"]
                             and not x["object"].endswith("COMMIT.json")))

    def test_runner_failure_with_partial_rankings(self):
        ok, pub, writes, n = self.go(self.runner(rc=1, status="STOPPED_BEFORE_COMPLETION", rows=1, expected=2))
        note("A-01", "runner_failure_partial", status=pub["status"], reasons=pub["reasons"], writes=writes, gate_calls=n)
        self.assertFalse(ok)
        self.assertEqual(pub["status"], "NOT_PUBLISHED_RUNNER_FAILED")
        self.assertEqual(writes, [])
        self.assertEqual(n, 0)  # no publication attempt at all
        self.assert_uncommitted(pub, writes)

    def test_rc0_but_incomplete_rows(self):
        ok, pub, writes, n = self.go(self.runner(rows=1, expected=2, status="EXP_INFERENCE_COMPLETED"))
        note("A-01", "incomplete_rows", status=pub["status"], reasons=pub["reasons"])
        self.assertEqual(pub["status"], "NOT_PUBLISHED_RUNNER_FAILED")
        self.assertIn("RANKINGS_INCOMPLETE", pub["reasons"])
        self.assertEqual(writes, [])

    def revoke_at(self, k):
        def hook(n):
            if n == k:
                self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
            return None
        return hook

    def test_revocation_between_final_check_and_upload(self):
        state = {"done": False}

        def write_hook(name, kw):  # revoked while the first protected write is in flight
            if not state["done"]:
                state["done"] = True
                self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
        self.w.bucket.write_hook = write_hook
        ok, pub, writes, n = self.go(self.runner())
        note("A-01", "revocation_during_upload", status=pub["status"], code=pub["code"], step=pub["step"],
             uncommitted=pub["uncommitted_objects"])
        self.assertFalse(ok)
        self.assertEqual((pub["status"], pub["code"]), ("DENIED_UNCOMMITTED", "DENY_REVOKED"))
        self.assertEqual(pub["step"], "publish_post:rankings.jsonl")
        self.assertEqual(len(writes), 1)  # no new protected write after the denial
        self.assert_uncommitted(pub, writes)

    def test_revocation_between_writes(self):
        ok, pub, writes, n = self.go(self.runner(), gate_hook=self.revoke_at(4))  # before publish_pre of the 2nd file
        note("A-01", "revocation_between_writes", status=pub["status"], step=pub["step"], writes=len(writes))
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED_UNCOMMITTED", "DENY_REVOKED",
                                                                      "publish_pre:query_vectors.jsonl"))
        self.assertEqual(len(writes), 1)
        self.assert_uncommitted(pub, writes)

    def test_revocation_before_marker(self):
        ok, pub, writes, n = self.go(self.runner(), gate_hook=self.revoke_at(8))  # 1 + 3 files x 2 + commit = 8
        note("A-01", "revocation_before_marker", status=pub["status"], step=pub["step"], writes=len(writes))
        self.assertEqual((pub["status"], pub["step"]), ("DENIED_UNCOMMITTED", "publication_commit"))
        self.assertEqual(len(writes), 3)
        self.assert_uncommitted(pub, writes)

    def test_expiry_before_marker(self):
        ok, pub, writes, n = self.go(self.runner(), gate_hook=lambda k: {"status": "DENIED", "code": "DENY_EXPIRED"} if k == 8
                                      else None)
        note("A-01", "expiry_before_marker", status=pub["status"], code=pub["code"])
        self.assertEqual((pub["status"], pub["code"]), ("DENIED_UNCOMMITTED", "DENY_EXPIRED"))
        self.assert_uncommitted(pub, writes)

    def test_revoked_before_publication_no_write(self):
        def sh(cmd, **kw):
            r = self.runner()(cmd, **kw)
            self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
            return r
        ok, pub, writes, n = self.go(sh)
        note("A-01", "revoked_before_publication", status=pub["status"], code=pub["code"], writes=writes)
        self.assertEqual((pub["status"], pub["code"]), ("DENIED", "DENY_REVOKED"))
        self.assertEqual(writes, [])

    def test_write_duration_bound(self):
        self.w.bucket.write_hook = lambda name, kw: time.sleep(0.3)
        ok, pub, writes, n = self.go(self.runner(), extra_env={"PUBLISH_WRITE_TIMEOUT_S": "0.1"})
        note("A-01", "write_duration_bound", status=pub["status"], code=pub["code"])
        self.assertEqual((pub["status"], pub["code"]), ("DENIED_UNCOMMITTED", "PUBLISH_WRITE_DURATION"))
        self.assertEqual(len(writes), 1)
        self.assert_uncommitted(pub, writes)

    def test_readback_mismatch(self):
        inner = self.w.bucket

        class Tamper:
            writes = inner.writes

            def get_blob(self, name, generation=None):
                b = inner.get_blob(name, generation)
                if "/results/" in name and b is not None:
                    b._data = b._data + b"x"
                return b

            def blob(self, name):
                return inner.blob(name)
        ok, pub, writes, n = self.go(self.runner(), bucket=Tamper())
        note("A-01", "readback_mismatch", status=pub["status"], code=pub["code"])
        self.assertEqual((pub["status"], pub["code"]), ("DENIED_UNCOMMITTED", "PUBLISH_READBACK_MISMATCH"))
        self.assert_uncommitted(pub, writes)

    def test_absolute_deadline_before_runner(self):
        # This simulated job starts here. Importing torch in a previous test can
        # otherwise consume the staging window before this scenario even starts.
        with mock.patch.object(self.d, "TASK_T0", time.time()):
            ok, pub, writes, n = self.go(self.runner(), extra_env={
                "TASK_TIMEOUT_S": "100", "PUBLICATION_RESERVE_S": "90", "TASK_SAFETY_S": "0",
            })
        note("A-02/§12", "deadline_before_runner", status=pub["status"], runner_calls=len(self.sh_calls))
        self.assertEqual(pub["status"], "NOT_PUBLISHED_DEADLINE")
        self.assertEqual(self.sh_calls, [])

    def test_runner_timeout_from_remaining_budget(self):
        ok, pub, writes, n = self.go(self.runner(), extra_env={"TASK_TIMEOUT_S": "4800", "PUBLICATION_RESERVE_S": "300",
                                                                "TASK_SAFETY_S": "60"})
        elapsed = time.time() - self.d.TASK_T0
        note("§12", "runner_timeout_derived", timeout=self.sh_calls[0], status=pub["status"])
        self.assertLessEqual(self.sh_calls[0], 4800 - 60 - 300 - int(elapsed) + 1)
        self.assertGreater(self.sh_calls[0], 0)
        self.assertEqual(pub["status"], "COMMITTED")


# ======================================================================== A-02 bounded protected operations
class StagingDeadline(unittest.TestCase):
    def setUp(self):
        from admission_gate import AdmissionDecision
        self.w = World(with_parent=False)
        self.decision = AdmissionDecision("ALLOWED", "ALLOWED")

    def test_no_read_starts_without_budget_and_timeout_bounded(self):
        from admission_gate import AdmissionStop, ObservedBucket, stage_after_admission
        t = {"now": 0.0}

        def clock():
            return t["now"]
        ob = ObservedBucket(self.w.bucket, {})
        real = self.w.bucket.get_blob

        def slow(name, generation=None):
            t["now"] += 5.0  # every read consumes 5 s of the 10 s budget
            return real(name, generation)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(self.w.bucket, "get_blob", slow):
            with self.assertRaises(AdmissionStop) as e:
                stage_after_admission(ob, self.w.pins, Path(d), self.decision, authorize=lambda s: None, deadline_s=10, clock=clock)
            staged = sorted(p.name for p in Path(d).rglob("*") if p.is_file())
        timeouts = [k.get("timeout") for k in self.w.bucket.read_kwargs]
        note("A-02", "staging_deadline", code=e.exception.code, reads=len(ob.content_reads()), timeouts=timeouts, staged=staged)
        self.assertEqual(e.exception.code, "DENY_STAGING_DEADLINE")
        self.assertEqual(len(ob.content_reads()), 2)  # third read never started (budget exhausted before it)
        self.assertEqual(timeouts, [10.0, 5.0])  # each read bounded by what was left at its start
        self.assertEqual(len(staged), 2)

    def test_denied_before_read_never_reads(self):
        from admission_gate import AdmissionStop, ObservedBucket, stage_after_admission

        def deny(step):
            raise lf.LedgerDenied("DENY_REVOKED", step)
        ob = ObservedBucket(self.w.bucket, {})
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AdmissionStop):
                stage_after_admission(ob, self.w.pins, Path(d), self.decision, authorize=deny, deadline_s=10)
        self.assertEqual(ob.reads, [])


class RestoreBoundaries(unittest.TestCase):
    """exp_gcp.restore_parent (mocked PostgreSQL tools): verify before processing protected parent files, pg_restore --list
    after authority, post-restore check before ANALYZE, drop on every post-restore denial (also at the reader)."""

    def setUp(self):
        from test_stage_b_r1 import ParentRestoreBoundaries
        self.base = ParentRestoreBoundaries("test_no_revocation_reaches_reader_after_three_checks")
        self.base.setUp()
        self.x = self.base.x

    def tearDown(self):
        self.base.tearDown()
        os.environ.pop("RUN_DEADLINE_EPOCH", None)

    def run_with_sql_hook(self, on_sql=None, on_ledger=None):
        import test_stage_b_r1 as T
        log = self.base.log
        base = self.base

        class Pg(T.FakePg):
            def execute(self, q, params=None):
                text = q if isinstance(q, str) else repr(q)
                if on_sql and on_sql in text:
                    base.write_state([("ALLOWLIST", "syn-parent-gcpresearch")])
                return super().execute(q, params)

        def apply_ledger(*a):
            if on_ledger:
                base.write_state([("ALLOWLIST", "syn-parent-gcpresearch")])
            return "applied"
        with mock.patch.object(T, "FakePg", Pg), mock.patch.object(self.x.base, "apply_live_ledger", apply_ledger):
            orig = self.base.run_restore
            with mock.patch.object(self.x.base, "apply_live_ledger", apply_ledger):
                return orig(revoke_on=None)

    def test_revocation_during_analyze_drops_before_reader(self):
        outcome, receipt, checks = self.run_with_sql_hook(on_sql="ANALYZE")
        log = self.base.kinds()
        analyze = next(i for i, k in enumerate(log) if "ANALYZE" in k)
        note("A-02", "revocation_during_analyze", outcome=outcome, last=checks[-1]["step"], state=receipt["parent"]["state"],
             discard_step=receipt["parent"].get("discard_step"))
        self.assertEqual(outcome, "DENY_PARENT_REVOKED")
        self.assertEqual(checks[-1]["step"], "parent_analyze_post")
        self.assertEqual([c["step"] for c in checks][:4], ["parent_verify_pre", "parent_restore_pre", "parent_restore_post",
                                                          "parent_analyze_post"])
        self.assertTrue(any("DROP DATABASE" in k for k in log[analyze:]))
        self.assertNotIn("reader:open", log)

    def test_revocation_before_reader_drops(self):
        outcome, receipt, checks = self.run_with_sql_hook(on_sql="ALTER ROLE")  # after ANALYZE, before the reader
        log = self.base.kinds()
        note("A-02", "revocation_before_reader", outcome=outcome, last=checks[-1]["step"], discard=receipt["parent"].get("discard"))
        self.assertEqual(outcome, "DENY_PARENT_REVOKED")
        self.assertEqual(checks[-1]["step"], "parent_reader_open")
        self.assertEqual(receipt["parent"]["state"], "DISCARDED_AUTHORITY_LAPSED")
        self.assertTrue(any("DROP DATABASE" in k for k in log))  # A-02: previously not dropped at this boundary
        self.assertNotIn("reader:open", log)

    def test_list_runs_only_after_authority(self):
        outcome, receipt, checks = self.base.run_restore(revoke_on=None)
        log = self.base.kinds()
        idx = next(i for i, k in enumerate(log) if k == "run:pg_restore --list")
        note("A-02", "list_after_authority", first_checks=[c["step"] for c in checks][:2], list_index=idx)
        self.assertEqual([c["step"] for c in checks][:1], ["parent_verify_pre"])
        self.assertLess(idx, next(i for i, k in enumerate(log) if "CREATE DATABASE" in k))

    def test_denied_before_list_never_lists(self):
        base = self.base
        base.write_state([("ALLOWLIST", "syn-parent-gcpresearch")])  # stale/denied before the first protected operation
        outcome, receipt, checks = base.run_restore(revoke_on=None)
        log = base.kinds()
        note("A-02", "denied_before_list", outcome=outcome, steps=[c["step"] for c in checks])
        self.assertEqual(outcome, "DENY_PARENT_REVOKED")
        self.assertEqual(checks[-1]["step"], "parent_verify_pre")
        self.assertFalse(any("pg_restore" in k for k in log))

    def test_deadline_before_list(self):
        os.environ["RUN_DEADLINE_EPOCH"] = str(time.time() - 1)
        try:
            outcome, receipt, checks = self.base.run_restore(revoke_on=None)
        except self.x.DeadlineExceeded as e:
            outcome = e.code
        log = self.base.kinds()
        note("A-02", "deadline_before_list", outcome=outcome)
        self.assertEqual(outcome, "DENY_TASK_DEADLINE")
        self.assertFalse(any("pg_restore" in k for k in log))

    def test_deadline_after_restore_drops(self):
        base = self.base
        x = self.x
        real_run = None

        def expire(cmd, **kw):  # the deadline passes while pg_restore runs
            base.log.append(("run", " ".join(cmd[:2])))
            if "--exit-on-error" in cmd:
                os.environ["RUN_DEADLINE_EPOCH"] = str(time.time() - 1)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        os.environ["RUN_DEADLINE_EPOCH"] = str(time.time() + 3600)
        import test_stage_b_r1 as T
        owner = mock.Mock()
        owner.payload.allowlist_id, owner.payload.approval_epoch = "syn-child-gcpresearch", 3
        now = datetime.now(UTC)
        owner.payload.issued_at, owner.payload.expires_at, owner.digest = now - timedelta(hours=1), now + timedelta(hours=1), "c" * 64
        parent = mock.Mock()
        parent.digest = "p" * 64
        parent.payload.allowlist_id, parent.payload.approval_epoch = "syn-parent-gcpresearch", 3
        parent.payload.issued_at, parent.payload.expires_at = now - timedelta(hours=1), now + timedelta(hours=1)
        parent.payload.binding.index_id, parent.payload.binding.pipeline_config_hash = "syn-parent-idx", "h" * 64
        x.GATE = lf.FreshnessGate(base.state, base.child)
        receipt = {"experiment": "E021H"}
        with mock.patch.object(x.subprocess, "run", expire), mock.patch.object(x.psycopg, "connect", T.FakePg(base.log)), \
                mock.patch.object(x, "verify_allowlist", lambda *a, **k: parent), \
                mock.patch.object(x.base, "apply_live_ledger", lambda *a: "applied"):
            with self.assertRaises(x.DeadlineExceeded):
                x.restore_parent("postgresql://x@127.0.0.1/postgres", "pw", base.inputs, {}, {}, base.expect, receipt, owner=owner)
        log = base.kinds()
        note("A-02", "deadline_after_restore", state=receipt["parent"]["state"], step=receipt["parent"].get("discard_step"))
        self.assertEqual(receipt["parent"]["discard_step"], "parent_restore_post")
        self.assertTrue(any("DROP DATABASE" in k for k in log))
        self.assertFalse(any("ANALYZE" in k for k in log))


class DiagnosticBoundary(unittest.TestCase):
    def setUp(self):
        from test_e041r import RunQueries
        self.rq = RunQueries("test_control_and_treatment_rows")
        self.rq.setUp()

    def tearDown(self):
        self.rq.tearDown()

    def test_diagnostic_inside_protected_boundary(self):
        from test_e041r import FakeGate, FakeScorer
        gate = FakeGate()
        self.rq.run_q(gate, FakeScorer())
        rows = self.rq.rows()
        i_pre, i_post = gate.steps.index("rerank_diag_pre"), gate.steps.index("rerank_diag_post")
        note("A-02", "diagnostic_boundary", steps=gate.steps[i_pre - 1:i_post + 1], diag_ms=rows[0]["rerank"]["timing"].get("diagnostic_ms"))
        self.assertLess(i_pre, i_post)
        self.assertEqual(gate.steps.count("rerank_diag_pre"), 4)
        self.assertIn("diagnostic_ms", rows[0]["rerank"]["timing"])

    def test_denied_before_diagnostic_never_tokenizes(self):
        from test_e041r import FakeGate, FakeScorer
        calls = []

        class S(FakeScorer):
            def pair_lengths(self, q, p):
                calls.append(1)
                return super().pair_lengths(q, p)
        with self.assertRaises(lf.LedgerDenied):
            self.rq.run_q(FakeGate(deny_at=("rerank_diag_pre", 1)), S())
        rows = self.rq.rows()
        note("A-02", "denied_before_diagnostic", calls=len(calls), rows=[(r["status"], r.get("failure_code")) for r in rows])
        self.assertEqual(calls, [])
        self.assertEqual([(r["status"], r.get("failure_code")) for r in rows], [("FAILED", "DENY_PARENT_REVOKED")])

    def test_denied_after_diagnostic_discards(self):
        from test_e041r import FakeGate, FakeScorer
        with self.assertRaises(lf.LedgerDenied):
            self.rq.run_q(FakeGate(deny_at=("rerank_diag_post", 2)), FakeScorer())
        rows = self.rq.rows()
        self.assertEqual([r["status"] for r in rows], ["OK", "FAILED"])
        self.assertNotIn("rerank", rows[1])

    def test_diagnostic_duration_bound(self):
        from test_e041r import FakeGate, FakeScorer

        class Slow(FakeScorer):
            def pair_lengths(self, q, p):
                time.sleep(0.05)
                return super().pair_lengths(q, p)
        with mock.patch.object(RR, "DIAGNOSTIC_MAX_S", 0.01), self.assertRaises(RR.RerankIntegrityError) as e:
            self.rq.run_q(FakeGate(), Slow())
        note("A-02", "diagnostic_duration", code=e.exception.code)
        self.assertEqual(e.exception.code, "RERANK_DIAGNOSTIC_DEADLINE")


# ======================================================================== C-01 exact model generation pins
def model_world():
    """A fake bucket with the two E041R models (synthetic bytes, real file names) and binding pins to their generations."""
    from models import MODELS
    b = FakeBucket()
    image, pins, blobs = {}, {}, {}
    for model_id, rev, names in (("BAAI/bge-m3", MODELS["BAAI/bge-m3"]["revision"], sorted(MODELS["BAAI/bge-m3"]["files"])),
                                 (RR.MODEL_ID, RR.REVISION, sorted(RR.FILES))):
        prefix = f"models/{model_id}/{rev}/"
        files, man = {}, {}
        for name in names:
            data = f"synthetic {model_id} {name}".encode() * 3
            g = b.put(prefix + name, data)
            sha = hashlib.sha256(data).hexdigest()
            files[name] = {"object": prefix + name, "generation": g, "sha256": sha, "bytes": len(data)}
            man[name] = {"sha256": sha, "bytes": len(data), "hub_match": True}
        raw = json.dumps({"model_id": model_id, "revision": rev, "files": man}).encode()
        g = b.put(prefix + "MANIFEST.json", raw)
        pins[model_id] = {"revision": rev, "manifest": {"object": prefix + "MANIFEST.json", "generation": g,
                                                         "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)},
                          "files": files}
        image[model_id] = {"revision": rev, "files": {n: files[n]["sha256"] for n in names}}
    return b, pins, image


class ModelPins(unittest.TestCase):
    def setUp(self):
        import driver
        self.d = driver
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        (self.work / "evidence").mkdir()
        self.b, self.pins, self.image = model_world()

    def tearDown(self):
        self.tmp.cleanup()

    def stage(self, pins, bucket=None, image=None):
        import models
        sizes = {RR.MODEL_ID: {n: pins.get(RR.MODEL_ID, self.pins[RR.MODEL_ID])["files"].get(n, {}).get("bytes")
                               for n in RR.FILES}}
        client = mock.Mock()
        client.bucket.return_value = bucket or self.b
        image = image or self.image
        with mock.patch.object(self.d, "WORK", self.work), mock.patch.object(self.d, "EV", self.work / "evidence"), \
                mock.patch.object(self.d, "client", lambda: client), mock.patch.object(self.d, "BINDING", {"models": pins}), \
                mock.patch.dict(models.MODELS, {"BAAI/bge-m3": image["BAAI/bge-m3"]}), \
                mock.patch.dict(RR.RERANKERS, {RR.MODEL_ID: image[RR.MODEL_ID]}), mock.patch.dict(RR.FILE_BYTES, sizes[RR.MODEL_ID]):
            ok = self.d.step_models_pinned({"BAAI/bge-m3", RR.MODEL_ID})
        rec = json.loads((self.work / "evidence" / "b0_model_cache.json").read_text())
        return ok, rec

    def mutate(self, f):
        p = json.loads(json.dumps(self.pins))
        f(p)
        return p

    def test_exact_generations_staged(self):
        # a newer MANIFEST/weights generation exists: the pinned (older) generation is what is read
        prefix = f"models/{RR.MODEL_ID}/{RR.REVISION}/"
        self.b.put(prefix + "MANIFEST.json", b'{"latest": "substituted"}')
        self.b.put(prefix + "model.safetensors", b"latest-substituted-bytes")
        ok, rec = self.stage(self.pins)
        snap = self.work / "hf" / "hub" / f"models--{RR.MODEL_ID.replace('/', '--')}" / "snapshots" / RR.REVISION
        note("C-01", "exact_generations", ok=ok, status=rec["status"], files=len(rec["models"][RR.MODEL_ID]["files"]))
        self.assertTrue(ok)
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(sorted(p.name for p in snap.iterdir()), sorted(RR.FILES))
        self.assertTrue((snap / "model.safetensors").read_bytes().startswith(b"synthetic"))

    def check_denied(self, pins, code, case, bucket=None, expect_no_io=False):
        calls = []
        b = bucket or self.b
        real = b.get_blob

        def spy(name, generation=None):
            calls.append((name, generation))
            return real(name, generation)
        with mock.patch.object(b, "get_blob", spy):
            ok, rec = self.stage(pins, bucket=b)
        note("C-01", case, ok=ok, code=rec.get("code"), io_calls=len(calls))
        self.assertFalse(ok)
        self.assertEqual(rec["code"], code)
        self.assertTrue(rec["staged_models_removed"])
        self.assertFalse((self.work / "hf" / "hub").exists())
        if expect_no_io:
            self.assertEqual(calls, [])
        self.assertTrue(all(g is not None for _, g in calls))  # never a "latest" read

    def test_missing_pins(self):
        self.check_denied(self.mutate(lambda p: p.pop(RR.MODEL_ID)), "DENY_MODEL_PINS", "missing_model", expect_no_io=True)

    def test_extra_file(self):
        def f(p):
            p[RR.MODEL_ID]["files"]["pytorch_model.bin"] = dict(p[RR.MODEL_ID]["files"]["config.json"],
                                                                 object=f"models/{RR.MODEL_ID}/{RR.REVISION}/pytorch_model.bin")
        self.check_denied(self.mutate(f), "DENY_MODEL_PINS", "extra_file", expect_no_io=True)

    def test_missing_file(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["files"].pop("tokenizer.json")), "DENY_MODEL_PINS",
                          "missing_file", expect_no_io=True)

    def test_wrong_revision(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID].update(revision="0" * 40)), "DENY_MODEL_PINS", "wrong_revision",
                          expect_no_io=True)

    def test_object_substitution(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["files"]["config.json"].update(object="models/other/config.json")),
                          "DENY_MODEL_PINS", "object_substitution", expect_no_io=True)

    def test_hash_differs_from_image(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["files"]["config.json"].update(sha256="0" * 64)),
                          "DENY_MODEL_PINS", "hash_vs_image", expect_no_io=True)

    def test_wrong_generation(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["files"]["tokenizer.json"].update(generation=1)),
                          "DENY_MODEL_GENERATION", "wrong_generation")

    def test_wrong_manifest_generation(self):
        self.check_denied(self.mutate(lambda p: p["BAAI/bge-m3"]["manifest"].update(generation=2)), "DENY_MODEL_GENERATION",
                          "wrong_manifest_generation")

    def test_size_checked_before_download(self):
        name = "tokenizer.json"
        f = self.pins[RR.MODEL_ID]["files"][name]
        data = b"Z" * (f["bytes"] + 5)
        g = self.b.put(f["object"] + "", data)
        pins = self.mutate(lambda p: p[RR.MODEL_ID]["files"][name].update(generation=g))
        self.check_denied(pins, "DENY_MODEL_SIZE", "size_before_download")
        self.assertFalse(any("timeout" in k or True for k in []))

    def test_hash_mismatch_same_size(self):
        name = "config.json"
        f = self.pins[RR.MODEL_ID]["files"][name]
        g = self.b.put(f["object"], b"Q" * f["bytes"])  # same size, other bytes, pinned generation points to it
        pins = self.mutate(lambda p: p[RR.MODEL_ID]["files"][name].update(generation=g))
        self.check_denied(pins, "DENY_MODEL_SHA256", "hash_mismatch")

    def test_manifest_bytes_differ(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["manifest"].update(sha256="0" * 64)), "DENY_MODEL_MANIFEST",
                          "manifest_sha")

    def test_no_binding_no_io(self):
        client = mock.Mock(side_effect=AssertionError("no GCS"))
        with mock.patch.object(self.d, "WORK", self.work), mock.patch.object(self.d, "EV", self.work / "evidence"), \
                mock.patch.object(self.d, "client", client), mock.patch.object(self.d, "BINDING", None):
            ok = self.d.step_models_pinned({RR.MODEL_ID})
        rec = json.loads((self.work / "evidence" / "b0_model_cache.json").read_text())
        self.assertFalse(ok)
        self.assertEqual(rec["code"], "DENY_BINDING_MISSING")
        client.assert_not_called()


# ======================================================================== §15 (B) deployment binding
class Binding(unittest.TestCase):
    def setUp(self):
        import driver
        self.d = driver
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        (self.work / "evidence").mkdir()
        self.w = World(with_parent=False)
        self.harness = self.work / "harness"
        self.harness.mkdir()
        (self.harness / "a.py").write_text("print('synthetic harness')\n")
        (self.harness / "tests").mkdir()
        (self.harness / "tests" / "t.py").write_text("excluded\n")
        now = datetime.now(UTC)
        self.env = {k: f"syn-{k.lower()}" for k in DB.BOUND_ENV}
        self.env.update({"EXP_ID": "E041R", "EXP_MODE": "synthetic", "TRUST_OBJECT": TRUST,
                         "TRUST_GENERATION": str(self.w.trust_pin()["generation"]), "TRUST_SHA256": self.w.trust_pin()["sha256"],
                         "REVOCATION_OBJECT": TEST_LEDGER, "INPUT_PIN_OBJECT": "pins/syn.json", "INPUT_PIN_GENERATION": "11",
                         "INPUT_PIN_SHA256": "1" * 64, "RUNTIME_SCOPE": "sl26-stage-b-r1-v1"})
        self.payload = {
            "schema": DB.SCHEMA, "binding_id": "syn-binding-1", "experiment": "E041R", "mode": "synthetic",
            "issued_at": (now - timedelta(hours=1)).isoformat(), "expires_at": (now + timedelta(hours=1)).isoformat(),
            "source": {"commit": "0" * 40, "tree": "1" * 40}, "image": {"registry_digest": "sha256:" + "2" * 64},
            "harness_sha256": DB.harness_digests(self.harness),
            "allowlist": {"child_payload_sha256": "3" * 64, "parent_payload_sha256": "4" * 64},
            "queries": {"object": "queries/syn/q.jsonl", "generation": 1, "sha256": "5" * 64, "qids_sha256": "6" * 64, "count": 2},
            "parent_checkpoint": {}, "input_pins": {"object": "pins/syn.json", "generation": 11, "sha256": "1" * 64},
            "trust": {"object": TRUST, "generation": self.w.trust_pin()["generation"], "sha256": self.w.trust_pin()["sha256"]},
            "ledger": {"object": TEST_LEDGER}, "models": {}, "job": {"env": {k: self.env[k] for k in DB.BOUND_ENV}},
            "output": {"evidence_prefix": "evidence/exp/e041r/{run_id}/"}, "evaluator": {}, "protocol": {}, "membership": {},
            "publication_schema": DB.PUBLICATION_SCHEMA}

    def tearDown(self):
        self.d.BINDING = None
        self.d.BINDING_RECORD = None
        self.tmp.cleanup()

    def put(self, envelope):
        pin = self.w.put("approvals/syn/binding.signed.json", envelope)
        return {DB.ENV_OBJECT: pin["object"], DB.ENV_GENERATION: str(pin["generation"]), DB.ENV_SHA256: pin["sha256"]}

    def run_step(self, envelope=None, env_over=None, harness=None):
        envelope = envelope if envelope is not None else sign_binding(self.payload, self.w.private, self.w.key_id)
        env = {**self.env, **self.put(envelope), **(env_over or {})}
        client = mock.Mock()
        client.bucket.return_value = self.w.bucket
        with mock.patch.object(self.d, "WORK", self.work), mock.patch.object(self.d, "EV", self.work / "evidence"), \
                mock.patch.object(self.d, "client", lambda: client), mock.patch.object(self.d, "HARNESS", harness or self.harness), \
                mock.patch.dict(os.environ, env, clear=False):
            ok = self.d.step_binding()
        return ok, json.loads((self.work / "evidence" / "exp_binding.json").read_text())

    def test_verified(self):
        ok, rec = self.run_step()
        note("C-01/§15", "binding_verified", ok=ok, status=rec["status"], runtime=rec.get("runtime"))
        self.assertTrue(ok)
        self.assertEqual(rec["status"], "VERIFIED")
        self.assertEqual(self.d.BINDING["binding_id"], "syn-binding-1")

    def denied(self, code, case, **kw):
        ok, rec = self.run_step(**kw)
        note("C-01/§15", case, ok=ok, code=rec.get("code"))
        self.assertFalse(ok)
        self.assertEqual(rec["code"], code)
        self.assertIsNone(self.d.BINDING)

    def test_envelope_format_is_checked_before_signature(self):
        for field in ("schema", "extra", "algorithm"):
            with self.subTest(field=field):
                env = json.loads(sign_binding(self.payload, self.w.private, self.w.key_id))
                if field == "algorithm":
                    env["signature"]["alg"] = "invalid"
                else:
                    env[field] = "invalid"
                self.denied("DENY_BINDING_FORMAT", field, envelope=json.dumps(env).encode())

    def test_tampered_payload(self):
        env = json.loads(sign_binding(self.payload, self.w.private, self.w.key_id))
        env["payload"]["models"] = {"x": 1}
        self.denied("DENY_BINDING_SIGNATURE", "tampered", envelope=json.dumps(env).encode())

    def test_other_key(self):
        self.denied("DENY_BINDING_UNTRUSTED_KEY", "other_key",
                    envelope=sign_binding(self.payload, self.w.other_private, "synthetic-other"))

    def test_env_mismatch(self):
        self.denied("DENY_BINDING_ENV", "env_mismatch", env_over={"TASK_TIMEOUT_S": "99999"})

    def test_harness_mismatch(self):
        (self.harness / "a.py").write_text("print('changed')\n")
        self.denied("DENY_BINDING_HARNESS", "harness_mismatch")

    def test_expired(self):
        self.payload["expires_at"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        self.denied("DENY_BINDING_EXPIRED", "expired")

    def test_unknown_key_in_payload(self):
        self.payload["extra"] = 1
        self.denied("DENY_BINDING_FORMAT", "unknown_payload_key")

    def test_object_generation_pin(self):
        env = sign_binding(self.payload, self.w.private, self.w.key_id)
        pin = self.put(env)
        self.denied("DENY_BINDING_OBJECT", "wrong_generation", env_over={**pin, DB.ENV_GENERATION: "1"})

    def test_missing_binding_no_read(self):
        client = mock.Mock(side_effect=AssertionError("no GCS"))
        env = {k: v for k, v in self.env.items()}
        with mock.patch.object(self.d, "WORK", self.work), mock.patch.object(self.d, "EV", self.work / "evidence"), \
                mock.patch.object(self.d, "client", client), mock.patch.dict(os.environ, env, clear=False):
            for k in (DB.ENV_OBJECT, DB.ENV_GENERATION, DB.ENV_SHA256):
                os.environ.pop(k, None)
            ok = self.d.step_binding()
        rec = json.loads((self.work / "evidence" / "exp_binding.json").read_text())
        self.assertFalse(ok)
        self.assertEqual(rec["code"], "DENY_BINDING_MISSING")
        client.assert_not_called()

    def test_real_mode_window_and_owner_only(self):
        from sarag.contracts.ids import sha256_hex
        pub = self.w.public
        fp = sha256_hex(base64.urlsafe_b64decode(pub + "=" * (-len(pub) % 4)))
        p = dict(self.payload, mode="real", expires_at=datetime(2026, 12, 30, tzinfo=UTC).isoformat())
        env = sign_binding(p, self.w.private, self.w.key_id)
        with self.assertRaises(DB.BindingDenied) as e:  # the stand-in "owner" key: window beyond the parent expiry
            DB.verify_envelope(env, self.w.trust_raw, mode="real", owner_key_id=self.w.key_id, owner_fp=fp,
                               not_after=DB.PARENT_NOT_AFTER)
        self.assertEqual(e.exception.code, "DENY_BINDING_WINDOW")
        with self.assertRaises(DB.BindingDenied) as e:  # synthetic key never accepted as the real owner
            DB.verify_envelope(env, self.w.trust_raw, mode="real", owner_key_id=C.OWNER_KEY_ID, owner_fp=C.OWNER_FINGERPRINT)
        self.assertEqual(e.exception.code, "DENY_BINDING_UNTRUSTED_KEY")
        note("C-01/§15", "real_mode_window_owner_only", ok=True)

    def test_route_order(self):
        import driver
        order = []
        with mock.patch.object(driver, "step_env", lambda m: order.append("environment") or True), \
                mock.patch.object(driver, "exp_authorization", lambda: order.append("authorization") or True), \
                mock.patch.object(driver, "step_binding", lambda: order.append("binding") or False), \
                mock.patch.object(driver, "exp_models", lambda: order.append("models") or True), \
                mock.patch.object(driver, "step_exp", lambda: order.append("exp") or True), \
                mock.patch.object(driver, "upload_evidence", lambda prefix: None), \
                mock.patch.object(driver, "WORK", self.work), mock.patch.object(driver, "EV", self.work / "evidence"), \
                mock.patch.object(sys, "argv", ["driver.py", "exp"]), mock.patch.dict(os.environ, {"EXP_ID": "E041R", "EXP_MODE": "real"}):
            rc = driver.main()
        note("C-01", "route_order", order=order, rc=rc)
        self.assertEqual(order, ["environment", "authorization", "binding"])  # a denied binding stops before models
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main()
