"""E041R targeted acceptance corrections (independent delta review 13/12): A-01 publication deadlines and validity, A-02
restore/reader cleanup and TASK_SAFETY_S, C-01 shared strict binding validator and pins before I/O. Synthetic fixtures only.

Run: python -m unittest tests.test_e041r_acceptance -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Evidence: $E041R_ACCEPT_EVIDENCE.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import time
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import deployment_binding as DB  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import reranker as RR  # noqa: E402
import test_e041r_corrections as TC  # noqa: E402
from models import MODELS  # noqa: E402

EVIDENCE: list[dict] = []


def note(area, case, **kw):
    EVIDENCE.append({"area": area, "case": case, **kw})


def tearDownModule():
    out = os.environ.get("E041R_ACCEPT_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-e041r-acceptance-test-evidence-v1", "cases": EVIDENCE}, indent=1,
                                        sort_keys=True, default=str), "utf-8")


# ======================================================================== A-01 publication deadlines and validity
class PublicationAcceptance(TC.PublicationBoundary):
    """Inherits the 258f65f publication world; adds the acceptance cases of the delta review."""

    def binding(self, **over):
        now = datetime.now(UTC)
        return {"issued_at": (now - timedelta(hours=1)).isoformat(), "expires_at": (now + timedelta(hours=1)).isoformat(), **over}

    def go_with(self, sh, binding=None, remaining=None, **kw):
        # cross_check_inputs has its own tests (SharedValidator); these bindings carry only the validity window
        patches = [mock.patch.object(self.d, "BINDING", binding),
                   mock.patch.object(DB, "cross_check_inputs", lambda *a, **k: {"objects": 0, "cross_pinned": 0})]
        if remaining is not None:
            patches.append(mock.patch.object(self.d, "task_remaining", remaining))
        for p in patches:
            p.start()
        try:
            return self.go(sh, **kw)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_readback_deadline_exhausted(self):
        state = {"low": False}
        self.w.bucket.write_hook = lambda name, kw: state.update(low=True)  # the first write leaves 0.5 s of budget
        ok, pub, writes, n = self.go_with(self.runner(), remaining=lambda: 0.5 if state["low"] else 1000.0)
        note("A-01", "readback_deadline_exhausted", status=pub["status"], code=pub["code"], step=pub["step"], writes=len(writes))
        self.assertFalse(ok)
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED_UNCOMMITTED", "DENY_TASK_DEADLINE",
                                                                      "readback_meta:rankings.jsonl"))
        self.assertEqual(len(writes), 1)
        self.assert_uncommitted(pub, writes)

    def test_marker_deadline_exhausted(self):
        state = {"low": False}

        def hook(k):
            if k == 8:  # the final authority check passes; the budget is then gone before the marker write
                state["low"] = True
        ok, pub, writes, n = self.go_with(self.runner(), remaining=lambda: 0.5 if state["low"] else 1000.0, gate_hook=hook)
        note("A-01", "marker_deadline_exhausted", status=pub["status"], code=pub["code"], step=pub["step"])
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED_UNCOMMITTED", "DENY_TASK_DEADLINE", "marker_write"))
        self.assertEqual(len(writes), 3)
        self.assert_uncommitted(pub, writes)

    def test_slow_metadata_lookup_bounded(self):
        inner = self.w.bucket

        class Slow:
            writes = inner.writes

            def get_blob(self, name, generation=None, **kw):
                time.sleep(0.25)
                return inner.get_blob(name, generation, **kw)

            def blob(self, name):
                return inner.blob(name)
        ok, pub, writes, n = self.go(self.runner(), bucket=Slow(), extra_env={"PUBLISH_WRITE_TIMEOUT_S": "0.2",
                                                                              "PUBLISH_MIN_OP_S": "0.01"})
        meta = [k for k in inner.meta_kwargs if "/results/" in k.get("_object", "")]
        note("A-01", "slow_metadata_lookup", status=pub["status"], code=pub["code"], meta_timeouts=[k["timeout"] for k in meta])
        self.assertEqual((pub["status"], pub["code"]), ("DENIED_UNCOMMITTED", "PUBLISH_READBACK_DURATION"))
        self.assertTrue(meta and all(k["timeout"] <= 0.2 and k.get("retry", "x") is None for k in meta))
        self.assert_uncommitted(pub, writes)

    def test_retry_cannot_extend_budget(self):
        ok, pub, writes, n = self.go_with(self.runner(), binding=self.binding())
        results = [x["kwargs"] for x in self.w.bucket.writes if "/results/" in x["object"]]
        reads = [k for k in self.w.bucket.read_kwargs if "/results/" in k.get("_object", "")]
        meta = [k for k in self.w.bucket.meta_kwargs if "/results/" in k.get("_object", "")]
        note("A-01", "retry_none_everywhere", status=pub["status"], writes=len(results), reads=len(reads), meta=len(meta),
             marker_bound=pub.get("marker_write_bound_s"))
        self.assertTrue(ok)
        self.assertEqual(pub["status"], "COMMITTED")
        self.assertEqual(len(results), 4)  # 3 artifacts + marker
        for kw in results + reads + meta:
            kw = {k: v for k, v in kw.items() if k != "_object"}
            self.assertIn("retry", kw)
            self.assertIsNone(kw["retry"])
            self.assertLessEqual(kw["timeout"], 120)
        self.assertEqual(len(reads), 3)
        self.assertEqual(len(meta), 3)

    def test_binding_expired_after_entry_before_upload(self):
        b = self.binding()

        def sh(cmd, **kw):
            r = self.runner()(cmd, **kw)
            b["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()  # expires while the runner works
            return r
        ok, pub, writes, n = self.go_with(sh, binding=b)
        note("A-01", "binding_expired_before_upload", status=pub["status"], code=pub["code"], step=pub["step"])
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED", "DENY_BINDING_EXPIRED", "publication_start"))
        self.assertEqual(writes, [])

    def test_binding_expired_before_marker(self):
        b = self.binding()

        def hook(k):
            if k == 7:  # after the last protected write's post-check
                b["expires_at"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        ok, pub, writes, n = self.go_with(self.runner(), binding=b, gate_hook=hook)
        note("A-01", "binding_expired_before_marker", status=pub["status"], code=pub["code"], step=pub["step"])
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED_UNCOMMITTED", "DENY_BINDING_EXPIRED",
                                                                      "publication_commit"))
        self.assertEqual(len(writes), 3)
        self.assert_uncommitted(pub, writes)

    def test_binding_expiry_bounds_marker_budget(self):
        b = self.binding()

        def hook(k):
            if k == 8:  # valid at the final check, but less than the minimum operation budget is left
                b["expires_at"] = (datetime.now(UTC) + timedelta(seconds=0.5)).isoformat()
        ok, pub, writes, n = self.go_with(self.runner(), binding=b, gate_hook=hook)
        note("A-01", "authorization_expiry_bounds_marker", status=pub["status"], code=pub["code"], step=pub["step"])
        self.assertEqual((pub["code"], pub["step"]), ("DENY_AUTHORIZATION_EXPIRY", "marker_write"))
        self.assert_uncommitted(pub, writes)

    def gate_at_expiry(self, which):
        """publication_gate with the REAL chain_decision, evaluated at the exclusive expiry instant of the child (which=0)
        or the parent (which=1) at the 8th call (publication_commit)."""
        orig = self.d.publication_gate
        calls = {"n": 0}

        def gate(ledger, decision):
            calls["n"] += 1
            if calls["n"] != 8:
                return orig(ledger, decision)
            snap = ledger.refresh()
            chain, at = decision.node, decision.node.expires_at
            if which == 1:  # a child still valid after its parent expires (the child window must never outlive it)
                c = decision.node
                chain = lf.ApprovalNode(c.allowlist_id, c.epoch, c.issued_at, c.parent.expires_at + timedelta(days=1),
                                        c.payload_sha256, c.parent)
                at = c.parent.expires_at
            try:
                lf.chain_decision(chain, snap, now=at)
                return {"status": "ALLOWED", "generation": snap.generation, "checked_utc": snap.checked_utc}
            except lf.LedgerDenied as e:
                return {"status": "DENIED", "code": e.code}
        return gate

    def test_parent_expiry_before_marker(self):
        with mock.patch.object(self.d, "publication_gate", self.gate_at_expiry(1)):
            ok, pub, writes, n = self.go(self.runner())
        note("A-01", "parent_expiry_before_marker", status=pub["status"], code=pub["code"], step=pub["step"])
        self.assertEqual((pub["status"], pub["code"], pub["step"]), ("DENIED_UNCOMMITTED", "DENY_PARENT_EXPIRED",
                                                                      "publication_commit"))
        self.assert_uncommitted(pub, writes)

    def test_child_expiry_before_marker(self):
        with mock.patch.object(self.d, "publication_gate", self.gate_at_expiry(0)):
            ok, pub, writes, n = self.go(self.runner())
        note("A-01", "child_expiry_before_marker", code=pub["code"], step=pub["step"])
        self.assertEqual((pub["code"], pub["step"]), ("DENY_EXPIRED", "publication_commit"))
        self.assert_uncommitted(pub, writes)

    def test_revocation_after_final_check_is_residual_for_the_audit(self):
        """A revocation between the final fresh check and the server-side marker creation is NOT seen by the job (not
        atomic, documented); the marker records the generation it checked, which the post-run audit compares with the
        authoritative ledger history (evaluator V3 rejects: tests of post_run_audit_v1)."""
        def hook(name, kw):
            if name.endswith("PUBLICATION_COMMIT.json"):
                self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
        self.w.bucket.write_hook = hook
        ok, pub, writes, n = self.go(self.runner())
        marker = json.loads(self.w.bucket.get_blob(pub["marker"]["object"]).download_as_bytes())
        live = max(self.w.bucket.objects[TC.TEST_LEDGER])
        note("A-01", "revocation_after_final_check_residual", status=pub["status"],
             marker_ledger_generation=marker["authority"]["ledger_generation"], live_ledger_generation=live)
        self.assertEqual(pub["status"], "COMMITTED")
        self.assertLess(marker["authority"]["ledger_generation"], live)  # what the audit detects

    def test_task_attempt_nonzero_never_publishes(self):
        ok, pub, writes, n = self.go(self.runner(), extra_env={"CLOUD_RUN_TASK_ATTEMPT": "1"})
        note("A-01", "task_attempt_nonzero", status=pub["status"], code=pub["code"])
        self.assertEqual((pub["status"], pub["code"]), ("DENIED", "DENY_TASK_IDENTITY"))
        self.assertEqual(writes, [])

    def test_marker_identity_fields(self):
        ok, pub, writes, n = self.go(self.runner(), extra_env={"CLOUD_RUN_TASK_INDEX": "0", "CLOUD_RUN_TASK_ATTEMPT": "0",
                                                               "CLOUD_RUN_JOB": "syn-job", "CLOUD_RUN_EXECUTION": "syn-x1"})
        marker = json.loads(self.w.bucket.get_blob(pub["marker"]["object"]).download_as_bytes())
        note("A-01", "marker_identity", keys=sorted(marker))
        for k in ("bucket", "job", "execution", "task_index", "task_attempt", "run_id", "deployment_binding", "authority"):
            self.assertIn(k, marker)
        self.assertEqual((marker["job"], marker["task_attempt"], marker["task_index"]), ("syn-job", "0", "0"))
        self.assertIn("ledger_object", marker["authority"])


# inherited 258f65f cases run in test_e041r_corrections; do not run them twice here
for _name in [n for n in dir(TC.PublicationBoundary) if n.startswith("test_")]:
    if _name not in PublicationAcceptance.__dict__:
        setattr(PublicationAcceptance, _name, None)


# ======================================================================== A-02 restore lifecycle cleanup
class RestoreCleanup(unittest.TestCase):
    def setUp(self):
        from test_stage_b_r1 import ParentRestoreBoundaries
        self.base = ParentRestoreBoundaries("test_no_revocation_reaches_reader_after_three_checks")
        self.base.setUp()
        self.x = self.base.x

    def tearDown(self):
        self.base.tearDown()
        os.environ.pop("RUN_DEADLINE_EPOCH", None)

    def restore(self, run=None, sql_fail=None, reader=None):
        import test_stage_b_r1 as T
        base, x = self.base, self.x
        x.GATE = lf.FreshnessGate(base.state, base.child)
        now = datetime.now(UTC)
        owner = mock.Mock()
        owner.payload.allowlist_id, owner.payload.approval_epoch = "syn-child-gcpresearch", 3
        owner.payload.issued_at, owner.payload.expires_at, owner.digest = now - timedelta(hours=1), now + timedelta(hours=1), "c" * 64
        parent = mock.Mock()
        parent.digest = "p" * 64
        parent.payload.allowlist_id, parent.payload.approval_epoch = "syn-parent-gcpresearch", 3
        parent.payload.issued_at, parent.payload.expires_at = now - timedelta(hours=1), now + timedelta(hours=1)
        parent.payload.binding.index_id, parent.payload.binding.pipeline_config_hash = "syn-parent-idx", "h" * 64

        class Pg(T.FakePg):
            def execute(self, q, params=None):
                text = q if isinstance(q, str) else repr(q)
                if sql_fail:
                    for needle, exc in sql_fail.items():
                        if needle in text:
                            self.log.append(("sql", text[:80]))
                            raise exc
                return super().execute(q, params)

        def default_run(cmd, **kw):
            base.log.append(("run", " ".join(cmd[:2])))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")

        def default_reader(url):
            base.log.append(("reader", "open"))
            raise RuntimeError("reader reached")
        receipt = {"experiment": "E021H"}
        with mock.patch.object(x.subprocess, "run", run or default_run), mock.patch.object(x.psycopg, "connect", Pg(base.log)), \
                mock.patch.object(x, "verify_allowlist", lambda *a, **k: parent), mock.patch.object(x, "connect", reader or default_reader), \
                mock.patch.object(x.base, "apply_live_ledger", lambda *a: "applied"):
            try:
                x.restore_parent("postgresql://x@127.0.0.1/postgres", "pw", base.inputs, {}, {}, base.expect, receipt, owner=owner)
                outcome = "COMPLETED"
            except BaseException as e:  # noqa: BLE001
                outcome = type(e).__name__
        return outcome, receipt["parent"], base.kinds()

    def assert_dropped(self, ev, log, state, step):
        self.assertEqual((ev["state"], ev["discard_step"]), (state, step))
        self.assertEqual(ev["cleanup"]["database"], "sl_exp_gcp")
        self.assertTrue(any("DROP DATABASE" in k for k in log))
        self.assertNotIn("reader:open", log)

    def test_deadline_exhausted_after_create(self):
        base = self.base

        def run(cmd, **kw):  # the budget runs out while roles are applied: CREATE happens, the restore timeout cannot be set
            base.log.append(("run", " ".join(cmd[:2])))
            if cmd[0] == "psql":
                os.environ["RUN_DEADLINE_EPOCH"] = str(time.time() - 1)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        os.environ["RUN_DEADLINE_EPOCH"] = str(time.time() + 3600)
        outcome, ev, log = self.restore(run=run)
        note("A-02", "deadline_after_create", outcome=outcome, state=ev["state"], step=ev["discard_step"], cleanup=ev["cleanup"])
        self.assertEqual(outcome, "DeadlineExceeded")
        self.assertTrue(any("CREATE DATABASE" in k for k in log))
        self.assertFalse(any("--exit-on-error" in k for k in log))
        self.assert_dropped(ev, log, "DISCARDED_DEADLINE", "parent_restore")

    def test_restore_timeout(self):
        base = self.base

        def run(cmd, **kw):
            base.log.append(("run", " ".join(cmd[:2])))
            if "--exit-on-error" in cmd:
                raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        outcome, ev, log = self.restore(run=run)
        note("A-02", "restore_timeout", outcome=outcome, state=ev["state"])
        self.assertEqual(outcome, "TimeoutExpired")
        self.assert_dropped(ev, log, "DISCARDED_RESTORE_TIMEOUT", "parent_restore")

    def test_restore_cancellation(self):
        base = self.base

        def run(cmd, **kw):
            base.log.append(("run", " ".join(cmd[:2])))
            if "--exit-on-error" in cmd:
                raise KeyboardInterrupt
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        outcome, ev, log = self.restore(run=run)
        note("A-02", "restore_cancellation", outcome=outcome, state=ev["state"], failure=ev.get("failure"))
        self.assertEqual(outcome, "KeyboardInterrupt")
        self.assert_dropped(ev, log, "DISCARDED_FAILURE", "parent_restore")

    def test_analyze_statement_timeout(self):
        import psycopg
        outcome, ev, log = self.restore(sql_fail={"ANALYZE": psycopg.errors.QueryCanceled("statement timeout")})
        i_set = next(i for i, k in enumerate(log) if "statement_timeout" in k)
        i_an = next(i for i, k in enumerate(log) if "ANALYZE" in k)
        note("A-02", "analyze_statement_timeout", outcome=outcome, state=ev["state"], failure=ev.get("failure"))
        self.assertEqual(outcome, "QueryCanceled")
        self.assertLess(i_set, i_an)  # the remaining-budget statement timeout is set before ANALYZE
        self.assert_dropped(ev, log, "DISCARDED_FAILURE", "parent_analyze")

    def test_sql_cancellation_after_create(self):
        import psycopg
        outcome, ev, log = self.restore(sql_fail={"ALTER ROLE": psycopg.errors.QueryCanceled("canceling statement")})
        note("A-02", "sql_cancellation_after_create", outcome=outcome, state=ev["state"], step=ev["discard_step"])
        self.assertEqual(outcome, "QueryCanceled")
        self.assert_dropped(ev, log, "DISCARDED_FAILURE", "parent_roles")

    def test_reader_timeout(self):
        import psycopg
        base = self.base

        class Reader:
            def __init__(self, url):
                base.log.append(("reader", "connect"))

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def execute(self, q, params=None):
                text = q if isinstance(q, str) else repr(q)
                base.log.append(("reader_sql", text[:60]))
                if "statement_timeout" not in text and "read_only" not in text:
                    raise psycopg.errors.QueryCanceled("reader statement timeout")
        def timeout(*a, **k):
            raise psycopg.errors.QueryCanceled("reader statement timeout")
        with mock.patch.object(self.x, "ApprovalPolicy", timeout):
            outcome, ev, log = self.restore(reader=Reader)
        note("A-02", "reader_timeout", outcome=outcome, state=ev["state"], step=ev["discard_step"],
             reader_sql=[k for k in log if k.startswith("reader_sql")])
        self.assertEqual(outcome, "QueryCanceled")
        self.assertTrue(any("statement_timeout" in k for k in log if k.startswith("reader_sql")))
        self.assertEqual((ev["state"], ev["discard_step"]), ("DISCARDED_FAILURE", "parent_reader"))
        self.assertTrue(any("DROP DATABASE" in k for k in log))

    def test_reader_denial(self):
        from sarag.jobs.admission import AdmissionDenied

        def reader(url):
            raise AdmissionDenied("DENY_REVOKED") if callable(AdmissionDenied) else None
        outcome, ev, log = self.restore(reader=reader)
        note("A-02", "reader_denial", outcome=outcome, state=ev["state"])
        self.assertEqual((ev["state"], ev["discard_step"]), ("DISCARDED_AUTHORITY_LAPSED", "parent_reader"))
        self.assertTrue(any("DROP DATABASE" in k for k in log))

    def test_cleanup_failure_does_not_enable_reader(self):
        import psycopg
        outcome, ev, log = self.restore(sql_fail={"ANALYZE": psycopg.errors.QueryCanceled("timeout"),
                                                  "DROP DATABASE": psycopg.errors.OperationalError("server closed")})
        note("A-02", "cleanup_failure", outcome=outcome, cleanup=ev["cleanup"])
        self.assertEqual(outcome, "QueryCanceled")
        self.assertEqual(ev["cleanup"]["result"], "DROP_FAILED_OperationalError")
        self.assertEqual(ev["cleanup"]["database"], "sl_exp_gcp")
        self.assertNotIn("reader:open", log)
        self.assertFalse(any("ALTER ROLE" in k for k in log))

    def test_success_path_unchanged(self):
        outcome, ev, log = self.restore(reader=lambda url: (_ for _ in ()).throw(RuntimeError("reader reached")))
        # the reader double raises a non-authority error: also dropped now (any failure after CREATE)
        note("A-02", "unexpected_reader_error_dropped", outcome=outcome, state=ev["state"])
        self.assertEqual(outcome, "RuntimeError")
        self.assertEqual(ev["state"], "DISCARDED_FAILURE")


# ======================================================================== A-02 TASK_SAFETY_S bound
def real_payload():
    """A structurally valid REAL-mode binding payload (synthetic values, never signed by the owner key)."""
    rr_prefix = f"models/{RR.MODEL_ID}/{RR.REVISION}/"
    m3 = MODELS["BAAI/bge-m3"]
    m3_prefix = f"models/BAAI/bge-m3/{m3['revision']}/"
    gen = iter(range(1_000_001, 2_000_000))

    def files(prefix, pins, sizes=None):
        return {n: {"object": prefix + n, "generation": next(gen), "sha256": (h or format(i + 1, "x") * 64)[:64],
                    "bytes": (sizes or {}).get(n) or 100 + i} for i, (n, h) in enumerate(sorted(pins.items()))}
    env = {"EXP_ID": "E041R", "EXP_MODE": "real", "RUNTIME_SCOPE": "sl26-stage-b-r1-v1", "BUCKET": DB.REAL["bucket"],
           "INPUT_PIN_OBJECT": "approvals/stage-b-r1/pins/e041r-input-pins.json", "INPUT_PIN_GENERATION": "1796900000000014",
           "INPUT_PIN_SHA256": "e" * 64, "TRUST_OBJECT": DB.REAL["trust_object"], "TRUST_GENERATION": "1796884845038037",
           "TRUST_SHA256": "0345e4e8f1595bcc9e4b5528596216e76b5fdad3cde0244430be3aa5b4394c3c",
           "REVOCATION_OBJECT": DB.REAL["ledger_object"], "LEDGER_MIN_GENERATION": "1796884851041133",
           "LEGACY_INTEGRITY_POLICY": "sl26-legacy-checkpoint-v1", "RESTORE_TIMEOUT_S": "1800", **DB.REAL_TIMING}
    repo = "asia-southeast1-docker.pkg.dev/scholarlens-dev/research/research-cpu-v1"
    return {
        "schema": DB.SCHEMA, "binding_id": "sl26-e041r-binding-syntest-1", "experiment": "E041R", "mode": "real",
        "issued_at": "2026-12-14T00:00:00+00:00", "expires_at": "2026-12-23T00:00:00+00:00",
        "source": {"commit": "1" * 40, "tree": "2" * 40}, "image": {"registry_digest": "sha256:" + "a" * 64, "repository": repo},
        "harness_sha256": {"driver.py": "b" * 64},
        "allowlist": {"child_payload_sha256": "c" * 64, "child_envelope": {"object": "approvals/stage-b-r1/e041r.signed.json",
                                                                            "generation": 1796900000000011, "sha256": "d" * 64},
                      "pipeline": {"object": "approvals/stage-b-r1/pipeline.json", "generation": 1796900000000012,
                                   "sha256": "9a05cee4975ec18d4c6d70468dcea50a636d89c349723c6e204e42632d761ff9"},
                      "parent_payload_sha256": "f3f1c14714ad476b7aff08a2afe58bdcb57ec87d60ddf930c8eaa77386d26288"},
        "queries": {"object": "queries/stage-b-r1/dev73-labelfree-v1.jsonl", "generation": 1796900000000013, "count": 73,
                    "sha256": "da58a633b011af24c4e0aeea28ebdc70a0cac41703744c2bb6a56b731cd24c8c",
                    "qids_sha256": "f62ab0e95385dae4f24c411dd2499bf44d109b954b974bad32c36efd164d86f3"},
        "parent_checkpoint": {"prefix": "db-state/exp/e004m/20261211T034106Z-sl-research-b2-vpzbb/",
                              "checkpoint_generation": 1796960805140783,
                              "record_sha256": "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3"},
        "input_pins": {"object": env["INPUT_PIN_OBJECT"], "generation": 1796900000000014, "sha256": "e" * 64},
        "trust": {"object": env["TRUST_OBJECT"], "generation": 1796884845038037, "sha256": env["TRUST_SHA256"]},
        "ledger": {"object": env["REVOCATION_OBJECT"], "min_generation": 1796884851041133},
        "models": {"BAAI/bge-m3": {"revision": m3["revision"], "manifest": {"object": m3_prefix + "MANIFEST.json",
                                                                         "generation": 1796807670936732, "sha256": "4" * 64,
                                                                         "bytes": 2338},
                                   "files": files(m3_prefix, m3["files"])},
                   RR.MODEL_ID: {"revision": RR.REVISION, "manifest": {"object": rr_prefix + "MANIFEST.json",
                                                                       "generation": 1796900000000020, "sha256": "5" * 64,
                                                                       "bytes": 900},
                                 "files": files(rr_prefix, RR.FILES, RR.FILE_BYTES)}},
        "job": {"project": DB.REAL["project"], "region": DB.REAL["region"], "name": DB.REAL["job"],
                "service_account": DB.REAL["service_account"], "task_count": 1, "parallelism": 1, "max_retries": 0,
                "task_timeout_s": 4800, "command": None, "args": ["exp"], "image": f"{repo}@sha256:{'a' * 64}", "env": env},
        "output": {"evidence_prefix": "evidence/exp/e041r/{run_id}/"},
        "evaluator": {"version": "SL26-E041R-EVAL-V3", "sha256": "6" * 64,
                      "audit_verifier": {"version": "SL26-E041R-POST-RUN-AUDIT-V1", "sha256": "7" * 64}},
        "protocol": {"id": "SL26-E041R-PROTOCOL-V1", "sha256": "8" * 64}, "membership": {"sha256": "9" * 64},
        "publication_schema": DB.PUBLICATION_SCHEMA}


IMAGE = {**{"BAAI/bge-m3": MODELS["BAAI/bge-m3"]}, **RR.RERANKERS}


class TimingPolicy(unittest.TestCase):
    def test_task_safety_s_is_bound(self):
        self.assertIn("TASK_SAFETY_S", DB.BOUND_ENV)
        self.assertEqual(DB.REAL_TIMING["TASK_SAFETY_S"], "60")
        p = real_payload()
        self.assertEqual(DB.payload_problems(p, mode="real", image_pins=IMAGE), [])
        harness = Path(self.id().replace(".", "_"))  # check_runtime compares harness digests first: use a matching payload
        with mock.patch.object(DB, "harness_digests", lambda h: p["harness_sha256"]):
            env = dict(p["job"]["env"])
            self.assertEqual(DB.check_runtime(p, harness=harness, env=env)["env_keys"], len(DB.BOUND_ENV))
            env["TASK_SAFETY_S"] = "0"  # job env substitution
            with self.assertRaises(DB.BindingDenied) as e:
                DB.check_runtime(p, harness=harness, env=env)
            self.assertEqual(e.exception.code, "DENY_BINDING_ENV")
            q = copy.deepcopy(p)  # a binding that signs another safety reserve
            q["job"]["env"]["TASK_SAFETY_S"] = "0"
            with self.assertRaises(DB.BindingDenied) as e2:
                DB.check_runtime(q, harness=harness, env=q["job"]["env"])
            self.assertEqual(e2.exception.code, "DENY_BINDING_TIMING_POLICY")
        self.assertIn("job/env/TASK_SAFETY_S: expected 60", DB.payload_problems(q, mode="real"))
        note("A-02", "task_safety_substitution", env_code=e.exception.code, signed_code=e2.exception.code)


# ======================================================================== C-01 shared strict validator
class SharedValidator(unittest.TestCase):
    def problems(self, mutate, **kw):
        p = real_payload()
        mutate(p)
        return DB.payload_problems(p, mode="real", image_pins=IMAGE, **kw)

    def assert_refused(self, case, mutate, needle):
        probs = self.problems(mutate)
        note("C-01", case, problems=probs)
        self.assertTrue(any(needle in x for x in probs), probs)

    def test_valid_real_payload(self):
        self.assertEqual(self.problems(lambda p: None), [])

    def test_tbd_binding_id(self):
        self.assert_refused("tbd_binding_id", lambda p: p.update(binding_id="TBD"), "binding_id")

    def test_tbd_manifest_object(self):
        self.assert_refused("tbd_manifest_object", lambda p: p["models"][RR.MODEL_ID]["manifest"].update(object="TBD"),
                            "manifest identity")

    def test_empty_file_set(self):
        self.assert_refused("empty_file_set", lambda p: p["models"][RR.MODEL_ID].update(files={}), "empty file set")

    def test_wrong_file_set(self):
        self.assert_refused("wrong_file_set", lambda p: p["models"][RR.MODEL_ID]["files"].pop("tokenizer.json"),
                            "file set differs")

    def test_invalid_generation(self):
        self.assert_refused("generation_zero", lambda p: p["queries"].update(generation=0), "queries/generation")

    def test_boolean_generation(self):
        self.assert_refused("generation_bool", lambda p: p["models"][RR.MODEL_ID]["manifest"].update(generation=True),
                            "manifest/generation")

    def test_string_generation(self):
        self.assert_refused("generation_numeric_string", lambda p: p["allowlist"]["pipeline"].update(generation="12"),
                            "pipeline/generation")

    def test_invalid_size(self):
        self.assert_refused("bytes_negative", lambda p: p["models"][RR.MODEL_ID]["manifest"].update(bytes=-1), "bytes")
        self.assert_refused("bytes_zero", lambda p: next(iter(p["models"][RR.MODEL_ID]["files"].values())).update(bytes=0),
                            "bytes")

    def test_invalid_sha(self):
        self.assert_refused("sha_tbd", lambda p: p["allowlist"].update(child_payload_sha256="TBD"), "child_payload_sha256")
        self.assert_refused("sha_upper", lambda p: p["input_pins"].update(sha256="E" * 64), "input_pins/sha256")
        self.assert_refused("sha_zero", lambda p: p["allowlist"]["child_envelope"].update(sha256="0" * 64), "child_envelope/sha256")

    def test_wrong_bucket(self):
        self.assert_refused("wrong_bucket", lambda p: p["job"]["env"].update(BUCKET="scholarlens-dev-research"), "BUCKET")

    def test_wrong_prefix(self):
        self.assert_refused("query_outside_namespace",
                            lambda p: p["queries"].update(object="queries/gold/dev73-labelled.jsonl"), "outside queries/stage-b-r1/")
        self.assert_refused("model_latest_prefix",
                            lambda p: p["models"]["BAAI/bge-m3"]["manifest"].update(object="models/BAAI/bge-m3/latest/MANIFEST.json"),
                            "manifest identity")

    def test_cross_binding_pin_mismatch(self):
        def f(p):  # the same object pinned with two generations in two sections
            p["allowlist"]["pipeline"] = dict(p["allowlist"]["pipeline"], object=p["queries"]["object"], sha256=p["queries"]["sha256"])
        self.assert_refused("cross_section_mismatch", f, "different generations")

    def test_input_inventory_mismatch(self):
        p = real_payload()
        objs = {"approval.signed.json": dict(p["allowlist"]["child_envelope"]), "pipeline.json": dict(p["allowlist"]["pipeline"]),
                "queries.jsonl": {k: p["queries"][k] for k in ("object", "generation", "sha256")}}
        self.assertEqual(DB.cross_check_inputs(p, objs, mode="real")["cross_pinned"], 3)
        bad = copy.deepcopy(objs)
        bad["queries.jsonl"]["generation"] += 1
        with self.assertRaises(DB.BindingDenied) as e:
            DB.cross_check_inputs(p, bad, mode="real")
        missing = {k: v for k, v in objs.items() if k != "pipeline.json"}
        with self.assertRaises(DB.BindingDenied) as e2:
            DB.cross_check_inputs(p, missing, mode="real")
        note("C-01", "input_inventory_mismatch", code=e.exception.code, missing_code=e2.exception.code)
        self.assertEqual((e.exception.code, e2.exception.code), ("DENY_BINDING_INPUT_MISMATCH",) * 2)

    def test_unexpected_null_and_float(self):
        self.assert_refused("unexpected_null", lambda p: p["image"].update(registry_digest=None), "null")
        self.assert_refused("float_generation", lambda p: p["queries"].update(generation=1796900000000013.0), "float")

    def test_wrong_job_identity(self):
        self.assert_refused("wrong_service_account", lambda p: p["job"].update(service_account="other@x"), "service_account")
        self.assert_refused("retries", lambda p: p["job"].update(max_retries=1), "max_retries")
        self.assert_refused("image_not_digest", lambda p: p["job"].update(image="repo:latest"), "job/image")

    def test_evaluator_audit_protocol_pins_required(self):
        self.assert_refused("no_audit_verifier", lambda p: p["evaluator"].pop("audit_verifier"), "audit_verifier")
        self.assert_refused("protocol_id_only", lambda p: p["protocol"].pop("sha256"), "protocol")


class ModelPinsBeforeIO(TC.ModelPins):
    """C-01: malformed MANIFEST scalars and empty file sets are refused by model_plan with zero storage requests."""

    def test_manifest_scalars_refused_before_io(self):
        for case, mut in (("manifest_generation_zero", lambda m: m.update(generation=0)),
                          ("manifest_generation_bool", lambda m: m.update(generation=True)),
                          ("manifest_bytes_negative", lambda m: m.update(bytes=-1)),
                          ("manifest_sha_tbd", lambda m: m.update(sha256="TBD")),
                          ("manifest_sha_short", lambda m: m.update(sha256="ab"))):
            with self.subTest(case):
                self.tearDown()
                self.setUp()
                self.check_denied(self.mutate(lambda p: mut(p[RR.MODEL_ID]["manifest"])), "DENY_MODEL_PINS", case,
                                  expect_no_io=True)

    def test_file_scalars_refused_before_io(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID]["files"]["config.json"].update(bytes=0)), "DENY_MODEL_PINS",
                          "file_bytes_zero", expect_no_io=True)

    def test_empty_file_set_before_io(self):
        self.check_denied(self.mutate(lambda p: p[RR.MODEL_ID].update(files={})), "DENY_MODEL_PINS", "empty_files",
                          expect_no_io=True)


for _name in [n for n in dir(TC.ModelPins) if n.startswith("test_")]:
    if _name not in ModelPinsBeforeIO.__dict__:
        setattr(ModelPinsBeforeIO, _name, None)


class BindingFactsAtRuntime(TC.Binding):
    """A signed synthetic binding carrying a placeholder is refused by step_binding (before models are read)."""

    def test_placeholder_binding_refused(self):
        self.payload["binding_id"] = "TBD"
        self.denied("DENY_BINDING_FACTS", "runtime_placeholder_binding_id")

    def test_placeholder_model_refused(self):
        self.payload["models"] = {RR.MODEL_ID: {"revision": RR.REVISION, "manifest": {"object": "TBD", "generation": 0,
                                                                                      "sha256": "TBD", "bytes": -1},
                                                "files": {}}}
        self.denied("DENY_BINDING_FACTS", "runtime_placeholder_model")


for _name in [n for n in dir(TC.Binding) if n.startswith("test_")]:
    if _name not in BindingFactsAtRuntime.__dict__:
        setattr(BindingFactsAtRuntime, _name, None)


if __name__ == "__main__":
    unittest.main()
