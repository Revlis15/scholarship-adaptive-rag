"""Stage A remediation tests: SA-01 pre-download admission, SA-02 ledger freshness and lineage, SA-03 document integrity,
SA-10 runtime data minimisation, SA-06 measurement contract, and driver-level integration with read observation.

Run: python -m unittest discover -s tests -v   (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Evidence: every case appends a content-free record; written to $REMEDIATION_EVIDENCE (JSON) at the end.
"""

from __future__ import annotations

import ast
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
import measurement  # noqa: E402
import metadata_guard as mg  # noqa: E402
import runtime_inputs as ri  # noqa: E402
from fixtures import TEST_LEDGER, World, ledger_bytes, pipeline_bytes  # noqa: E402

EVIDENCE: list[dict] = []


def note(finding, case, **kw):
    EVIDENCE.append({"finding": finding, "case": case, **kw})


def tearDownModule():
    out = os.environ.get("REMEDIATION_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-remediation-test-evidence-v1", "cases": EVIDENCE}, indent=1,
                                        sort_keys=True, default=str), "utf-8")


# ======================================================================== SA-01
class PreDownloadAdmission(unittest.TestCase):
    """The decision is taken with authority + control reads only; every protected read happens after ALLOWED."""

    def decide(self, w, expect=None, restore=None, min_generation=0, pins=None):
        pins = w.pins if pins is None else pins
        classes = ag.classify_pins(pins, {"b0/remediation/trust.json": "authority", TEST_LEDGER: "authority"})
        if restore:
            for n, c in (("checkpoint.json", "control"), ("allowlist.signed.json", "control"), ("db.dump", "protected"),
                         ("roles.sql", "protected"), ("manifest.json", "protected")):
                classes[restore["prefix"] + n] = c
        ob = ag.ObservedBucket(w.bucket, classes)
        ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(ob, TEST_LEDGER), min_generation=min_generation)
        d = ag.admit(ob, pins, expect or w.expectation(), trust_pin=w.trust_pin(), ledger=ledger, restore_checkpoint=restore)
        return d, ob

    def denied(self, case, w, code, **kw):
        d, ob = self.decide(w, **kw)
        note("SA-01", case, status=d.status, code=d.code, reads=ob.summary()["content_reads_by_class"],
             protected_reads=len(ob.protected_reads()))
        self.assertEqual(d.status, "DENIED", case)
        self.assertEqual(d.code, code, f"{case}: {d.code} {d.detail}")
        self.assertEqual(ob.protected_reads(), [], f"{case}: protected bytes read before denial")
        return d, ob

    # --- positive paths
    def test_fresh_build_allowed_then_staged(self):
        w = World(with_parent=False)
        d, ob = self.decide(w)
        self.assertEqual(d.status, "ALLOWED", d.detail)
        before = len(ob.protected_reads())
        with tempfile.TemporaryDirectory() as t:
            receipt = ag.stage_after_admission(ob, w.pins, Path(t), d)
        protected_after = len(ob.protected_reads())
        note("SA-01", "fresh_build_allowed", status=d.status, protected_reads_before_decision=before,
             protected_reads_after_staging=protected_after, staged=len(receipt))
        self.assertEqual(before, 0)
        self.assertGreater(protected_after, 0)

    def test_parent_reuse_allowed_reads_no_parent_dump(self):
        w = World(with_parent=True)
        d, ob = self.decide(w)
        self.assertEqual(d.status, "ALLOWED", d.detail)
        self.assertEqual(d.node.ids(), [w.child["allowlist_id"], w.parent["allowlist_id"]])
        read = {r["object"] for r in ob.content_reads()}
        self.assertFalse(any(o.endswith(("db.dump", "roles.sql")) for o in read))
        note("SA-01", "parent_reuse_allowed", status=d.status, chain=d.node.ids(), protected_reads=len(ob.protected_reads()),
             control_objects=sorted(r["object"] for r in ob.content_reads("control")))

    # --- signature, key, validity, revocation
    def test_invalid_signature(self):
        w = World()
        env = json.loads(w.envelope)
        env["payload"]["entries"] = env["payload"]["entries"][:2]  # payload changed after signing
        w.set_approval(json.dumps(env).encode())
        self.denied("invalid_signature", w, "DENY_SIGNATURE")

    def test_untrusted_key_same_key_id(self):
        w = World()
        w.set_approval(w.sign(w.child_payload(), private=w.other_private))
        self.denied("untrusted_key_same_id", w, "DENY_SIGNATURE")

    def test_untrusted_key_id(self):
        w = World()
        w.set_approval(w.sign(w.child_payload(), private=w.other_private, key_id="synthetic-intruder"))
        self.denied("untrusted_key_id", w, "DENY_SIGNATURE")

    def test_expired(self):
        w = World()
        now = datetime.now(UTC)
        w.set_approval(w.sign(w.child_payload(issued=now - timedelta(days=2), expires=now - timedelta(seconds=1))))
        self.denied("expired_approval", w, "DENY_EXPIRED", expect=w.expectation(payload_sha256=w.digest))

    def test_not_yet_valid(self):
        w = World()
        now = datetime.now(UTC)
        w.set_approval(w.sign(w.child_payload(issued=now + timedelta(hours=1), expires=now + timedelta(days=1))))
        self.denied("not_yet_valid_approval", w, "DENY_EXPIRED", expect=w.expectation(payload_sha256=w.digest))

    def test_revoked_allowlist(self):
        w = World()
        w.revoke("ALLOWLIST", w.child["allowlist_id"])
        self.denied("revoked_allowlist", w, "DENY_REVOKED")

    def test_revoked_epoch_floor(self):
        w = World()
        w.revoke("EPOCH_FLOOR", "4")
        self.denied("revoked_epoch_floor", w, "DENY_REVOKED")

    def test_unrelated_revocation_does_not_deny(self):
        w = World()
        w.revoke("ALLOWLIST", "some-other-index-gcpresearch")
        d, ob = self.decide(w)
        note("SA-01", "unrelated_revocation", status=d.status)
        self.assertEqual(d.status, "ALLOWED")

    # --- bindings
    def test_wrong_index(self):
        w = World()
        self.denied("wrong_index", w, "DENY_APPROVAL_BINDING", expect=w.expectation(index_id="another-idx"))

    def test_wrong_pipeline_bytes(self):
        w = World()
        raw, _ = pipeline_bytes(lambda d: d["retrieval"].update(top_k=d["retrieval"]["top_k"] + 1))
        w.pins["pipeline.json"] = w.put("approvals/syn/pipeline.json", raw)
        self.denied("wrong_pipeline_bytes", w, "DENY_APPROVAL_BINDING")

    def test_wrong_pipeline_expected(self):
        w = World()
        self.denied("wrong_pipeline_expected", w, "DENY_APPROVAL_BINDING", expect=w.expectation(pipeline_config_hash="0" * 64))

    def test_wrong_manifest_signed(self):
        w = World()
        w.set_approval(w.sign(w.child_payload(manifest_sha="1" * 64)))
        self.denied("wrong_manifest_binding", w, "DENY_APPROVAL_BINDING", expect=w.expectation(payload_sha256=w.digest))

    def test_manifest_pin_differs_from_signed(self):
        w = World()
        w.pins["corpus/sanitized-extended/manifest.json"] = w.put("corpus/sanitized-extended/manifest.json", b'{"other":1}')
        self.denied("manifest_pin_not_signed", w, "DENY_INVENTORY")

    def test_wrong_payload_digest(self):
        w = World()
        self.denied("wrong_payload_digest", w, "DENY_APPROVAL_BINDING", expect=w.expectation(payload_sha256="2" * 64))

    # --- parent
    def test_wrong_parent_approval(self):
        w = World()
        other = w.sign({**json.loads(w.parent_envelope)["payload"], "allowlist_id": "syn-other-parent"})
        w.pins["parent/allowlist.signed.json"] = w.put("db-state/exp/syn-parent/run1/allowlist.signed.json", other)
        self.denied("wrong_parent_approval", w, "DENY_PARENT")

    def test_parent_revoked(self):
        w = World()
        w.revoke("ALLOWLIST", w.parent["allowlist_id"])
        self.denied("parent_revoked", w, "DENY_PARENT_REVOKED")

    def test_parent_dump_pin_differs_from_record(self):
        w = World()
        w.pins["parent/db.dump"] = w.put("db-state/exp/syn-parent/run1/db.dump", b"OTHER-DUMP")
        self.denied("parent_dump_not_in_record", w, "DENY_PARENT")

    def test_parent_from_another_checkpoint(self):
        w = World()
        pin = w.put("db-state/exp/elsewhere/run2/db.dump", b"SYNTHETIC-PGDUMP")
        w.pins["parent/db.dump"] = pin
        self.denied("parent_object_outside_checkpoint", w, "DENY_PARENT")

    def test_parent_missing(self):
        w = World()
        del w.pins["parent/allowlist.signed.json"]
        self.denied("parent_approval_missing", w, "DENY_PARENT")

    # --- authority objects
    def test_trust_anchor_missing(self):
        w = World()
        w.bucket.delete("b0/remediation/trust.json")
        d, ob = self.denied("trust_anchor_missing", w, "DENY_OBJECT_MISSING")

    def test_trust_anchor_tampered(self):
        w = World()
        pin = w.trust_pin()
        w.bucket.objects["b0/remediation/trust.json"][pin["generation"]] = b'{"schema":"sl26-trust-anchor-v1","keys":[]}'
        classes = ag.classify_pins(w.pins, {"b0/remediation/trust.json": "authority", TEST_LEDGER: "authority"})
        ob = ag.ObservedBucket(w.bucket, classes)
        d = ag.admit(ob, w.pins, w.expectation(), trust_pin=pin,
                     ledger=lf.AuthoritativeLedger(ag.gcs_ledger_source(ob, TEST_LEDGER)))
        note("SA-01", "trust_anchor_tampered", status=d.status, code=d.code, protected_reads=len(ob.protected_reads()))
        self.assertEqual((d.status, d.code), ("DENIED", "DENY_SHA256"))
        self.assertEqual(ob.protected_reads(), [])

    def test_trust_anchor_lists_owner_key_in_synthetic_mode(self):
        w = World()
        from sarag.contracts.ids import sha256_hex
        import base64
        fp = sha256_hex(base64.urlsafe_b64decode(w.public + "=" * (-len(w.public) % 4)))
        self.denied("synthetic_trusts_owner_key", w, "DENY_UNTRUSTED_KEY", expect=w.expectation(owner_fingerprint=fp))

    def test_real_mode_requires_exact_owner_key(self):
        w = World()
        self.denied("real_mode_wrong_key", w, "DENY_UNTRUSTED_KEY",
                    expect=w.expectation(mode="real", owner_key_id="owner-research-v1", owner_fingerprint="f" * 64))

    def test_ledger_missing(self):
        w = World()
        w.bucket.delete(TEST_LEDGER)
        self.denied("ledger_missing", w, "DENY_LEDGER_UNAVAILABLE")

    def test_ledger_unreachable(self):
        w = World()
        w.bucket.unavailable.add(TEST_LEDGER)
        self.denied("ledger_unreachable", w, "DENY_LEDGER_UNAVAILABLE")

    def test_ledger_schema_invalid(self):
        w = World()
        w.bucket.put(TEST_LEDGER, b'{"schema":"other","entries":[]}')
        self.denied("ledger_schema_invalid", w, "DENY_LEDGER_SCHEMA")

    def test_ledger_below_pinned_generation(self):
        w = World()
        self.denied("ledger_rollback_below_floor", w, "DENY_LEDGER_ROLLBACK", min_generation=10**9)

    def test_approval_object_missing(self):
        w = World()
        w.bucket.delete("approvals/syn/child.signed.json")
        self.denied("approval_missing", w, "DENY_OBJECT_MISSING")

    def test_approval_generation_mismatch(self):
        w = World()
        w.pins["approval.signed.json"] = {**w.pins["approval.signed.json"], "generation": 7}
        self.denied("approval_wrong_generation", w, "DENY_OBJECT_MISSING")

    # --- protected inventory
    def test_corpus_pin_not_approved(self):
        w = World()
        w.pins["corpus/sanitized-extended/docs/d9.json"] = w.put("corpus/sanitized-extended/docs/d9.json", b'{"x":1}')
        self.denied("corpus_not_approved", w, "DENY_INVENTORY")

    def test_corpus_pin_sha_differs_from_approval(self):
        w = World()
        w.pins["corpus/sanitized-extended/docs/d0.json"] = w.put("corpus/sanitized-extended/docs/d0.json", b'{"tampered":1}')
        self.denied("corpus_sha_not_approved", w, "DENY_INVENTORY")

    def test_approved_document_missing_from_pins(self):
        w = World()
        del w.pins["corpus/sanitized-extended/docs/d1.json"]
        self.denied("approved_document_missing", w, "DENY_INVENTORY")

    def test_unexpected_input(self):
        w = World()
        w.pins["extras/notes.txt"] = w.put("extras/notes.txt", b"x")
        self.denied("unexpected_input", w, "DENY_INVENTORY")

    def test_runtime_queries_differ_from_registered(self):
        w = World()
        self.denied("queries_not_registered", w, "DENY_INVENTORY", expect=w.expectation(queries_sha256="3" * 64))

    def test_staging_refuses_without_allowed_decision(self):
        w = World()
        ob = ag.ObservedBucket(w.bucket, ag.classify_pins(w.pins, {}))
        with tempfile.TemporaryDirectory() as t, self.assertRaises(ag.AdmissionStop) as e:
            ag.stage_after_admission(ob, w.pins, Path(t), ag.AdmissionDecision("DENIED", "DENY_REVOKED"))
        note("SA-01", "staging_without_admission", code=e.exception.code, protected_reads=len(ob.protected_reads()))
        self.assertEqual(e.exception.code, "DENY_NOT_ADMITTED")
        self.assertEqual(ob.reads, [])

    # --- restore
    def restore_pins(self, w):
        return {k: v for k, v in w.pins.items() if k in ("pipeline.json", "parent/allowlist.signed.json")}

    def test_restore_allowed(self):
        w = World()
        rs = w.checkpoint_for_restore()
        d, ob = self.decide(w, restore=rs, pins=self.restore_pins(w))
        note("SA-01", "restore_allowed", status=d.status, protected_reads=len(ob.protected_reads()), chain=d.node and d.node.ids())
        self.assertEqual(d.status, "ALLOWED", d.detail)
        self.assertEqual(ob.protected_reads(), [])

    def test_restore_revoked_never_reads_dump(self):
        w = World()
        rs = w.checkpoint_for_restore()
        w.revoke("ALLOWLIST", w.child["allowlist_id"])
        self.denied("restore_revoked", w, "DENY_REVOKED", restore=rs, pins=self.restore_pins(w))

    def test_restore_parent_revoked(self):
        w = World()
        rs = w.checkpoint_for_restore()
        w.revoke("ALLOWLIST", w.parent["allowlist_id"])
        self.denied("restore_parent_revoked", w, "DENY_PARENT_REVOKED", restore=rs, pins=self.restore_pins(w))

    def test_restore_record_for_another_approval(self):
        w = World()
        rs = w.checkpoint_for_restore(mutate=lambda r: r.update(approval_digest="4" * 64))
        self.denied("restore_record_mismatch", w, "DENY_CHECKPOINT_RECORD", restore=rs, pins=self.restore_pins(w))

    def test_restore_record_pin_wrong(self):
        w = World()
        rs = w.checkpoint_for_restore()
        rs["record_pin"] = {**rs["record_pin"], "sha256": "5" * 64}
        self.denied("restore_record_pin_wrong", w, "DENY_SHA256", restore=rs, pins=self.restore_pins(w))


# ======================================================================== SA-02
class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def node(w, parent=True, grand=None, expires=None):
    now = datetime.now(UTC)
    g = None if grand is None else lf.ApprovalNode(grand, 3, now - timedelta(hours=1), now + timedelta(hours=1), "g" * 64)
    p = lf.ApprovalNode(w.parent["allowlist_id"], 3, now - timedelta(hours=1), now + timedelta(hours=1), "p" * 64, g) if parent else None
    return lf.ApprovalNode(w.child["allowlist_id"], 3, now - timedelta(hours=1), expires or now + timedelta(hours=1), "c" * 64, p)


class LedgerFreshnessAndLineage(unittest.TestCase):
    def setUp(self):
        self.w = World(with_parent=False)
        self.clock = Clock()
        self.ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER), clock=self.clock)

    def decision(self, n):
        try:
            return lf.chain_decision(n, self.ledger.refresh())
        except lf.LedgerDenied as e:
            return e.code

    def test_child_parent_grandparent_unrelated(self):
        w = self.w
        n = node(w, grand="syn-grandparent")
        cases = {}
        cases["none"] = self.decision(n)
        w.revoke("ALLOWLIST", "unrelated-idx-gcpresearch")
        cases["unrelated_revoked"] = self.decision(n)
        w.revoke("ALLOWLIST", "syn-grandparent")
        cases["grandparent_revoked"] = self.decision(n)
        w2 = World(with_parent=False)
        l2 = lf.AuthoritativeLedger(ag.gcs_ledger_source(w2.bucket, TEST_LEDGER))
        w2.revoke("ALLOWLIST", w2.parent["allowlist_id"])
        try:
            cases["parent_revoked"] = lf.chain_decision(node(w2), l2.refresh())
        except lf.LedgerDenied as e:
            cases["parent_revoked"] = e.code
        w3 = World(with_parent=False)
        l3 = lf.AuthoritativeLedger(ag.gcs_ledger_source(w3.bucket, TEST_LEDGER))
        w3.revoke("ALLOWLIST", w3.child["allowlist_id"])
        try:
            cases["child_revoked"] = lf.chain_decision(node(w3), l3.refresh())
        except lf.LedgerDenied as e:
            cases["child_revoked"] = e.code
        # a parent revocation does not affect an unrelated approval without that parent
        cases["parent_revoked_other_child_without_parent"] = lf.chain_decision(node(w2, parent=False), l2.refresh())
        note("SA-02", "dependency_semantics", **cases)
        self.assertEqual(cases, {"none": "ALLOWED", "unrelated_revoked": "ALLOWED", "grandparent_revoked": "DENY_PARENT_REVOKED",
                                 "parent_revoked": "DENY_PARENT_REVOKED", "child_revoked": "DENY_REVOKED",
                                 "parent_revoked_other_child_without_parent": "ALLOWED"})

    def test_parent_expiry_denies_child(self):
        now = datetime.now(UTC)
        p = lf.ApprovalNode("p", 3, now - timedelta(days=2), now - timedelta(seconds=1), "p" * 64)
        c = lf.ApprovalNode("c", 3, now - timedelta(hours=1), now + timedelta(hours=1), "c" * 64, p)
        with self.assertRaises(lf.LedgerDenied) as e:
            lf.chain_decision(c, self.ledger.refresh())
        note("SA-02", "parent_expired", code=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_PARENT_EXPIRED")

    def test_stale_and_unavailable(self):
        self.ledger.refresh()
        self.clock.t += 59
        self.assertIsNotNone(self.ledger.current())
        self.w.bucket.unavailable.add(TEST_LEDGER)
        with self.assertRaises(lf.LedgerDenied) as e1:
            self.ledger.refresh()
        still = self.ledger.current()  # last good snapshot, 59 s old: still inside the bound
        self.clock.t += 2
        with self.assertRaises(lf.LedgerDenied) as e2:
            self.ledger.current()
        self.w.bucket.unavailable.clear()
        self.ledger.refresh()  # recovers on the next good read
        recovered = self.ledger.current().generation
        note("SA-02", "unavailable_then_stale", refresh_error=e1.exception.code, kept_within_bound=bool(still),
             after_bound=e2.exception.code, recovered_generation=recovered)
        self.assertEqual((e1.exception.code, e2.exception.code), ("DENY_LEDGER_UNAVAILABLE", "DENY_LEDGER_STALE"))

    def test_never_read_denies(self):
        with self.assertRaises(lf.LedgerDenied) as e:
            self.ledger.current()
        self.assertEqual(e.exception.code, "DENY_LEDGER_UNAVAILABLE")

    def test_rollback_lower_generation_sticky(self):
        snap = self.ledger.refresh()
        old = min(self.w.bucket.objects[TEST_LEDGER])
        self.w.revoke("ALLOWLIST", "x")
        self.ledger.refresh()
        # attacker restores the old object as the live version: generation goes back
        self.w.bucket.objects[TEST_LEDGER] = {old: self.w.bucket.objects[TEST_LEDGER][old]}
        with self.assertRaises(lf.LedgerDenied) as e:
            self.ledger.refresh()
        self.w.revoke("ALLOWLIST", "y")
        with self.assertRaises(lf.LedgerDenied) as e2:  # sticky for the rest of the execution
            self.ledger.refresh()
        note("SA-02", "rollback_generation", code=e.exception.code, sticky=e2.exception.code, first_generation=snap.generation)
        self.assertEqual((e.exception.code, e2.exception.code), ("DENY_LEDGER_ROLLBACK", "DENY_LEDGER_ROLLBACK"))

    def test_rollback_entries_removed(self):
        self.w.revoke("ALLOWLIST", "x")
        self.ledger.refresh()
        self.w.bucket.put(TEST_LEDGER, ledger_bytes([]))  # newer generation without the entry
        with self.assertRaises(lf.LedgerDenied) as e:
            self.ledger.refresh()
        note("SA-02", "rollback_entries_removed", code=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_LEDGER_ROLLBACK")

    def test_same_generation_different_bytes(self):
        self.ledger.refresh()
        g = max(self.w.bucket.objects[TEST_LEDGER])
        self.w.bucket.objects[TEST_LEDGER][g] = ledger_bytes([("ALLOWLIST", "z")])
        with self.assertRaises(lf.LedgerDenied) as e:
            self.ledger.refresh()
        self.assertEqual(e.exception.code, "DENY_LEDGER_ROLLBACK")

    def test_freshness_is_check_time_not_last_modified(self):
        """An old object (no change for a long time) is fresh when it was just read; a recent object is stale when the
        last successful read is old."""
        self.ledger.refresh()
        self.clock.t += 30
        self.ledger.refresh()  # same generation, same bytes: a successful authoritative check
        self.clock.t += 45
        self.assertEqual(self.ledger.current().generation, max(self.w.bucket.objects[TEST_LEDGER]))
        note("SA-02", "freshness_from_check_time", age_seconds=self.ledger.age())


class MonitorGateAndPolicy(unittest.TestCase):
    """Driver monitor -> state file -> subprocess gate, with fake wall/monotonic clocks."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Path(self.tmp.name) / "ledger_state.json"
        self.w = World(with_parent=False)
        self.mono, self.wall = Clock(), Clock(2_000_000.0)
        self.ledger = lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER), clock=self.mono)
        self.mon = lf.LedgerMonitor(self.ledger, self.state, interval=15, wall=self.wall)
        self.gate = lf.FreshnessGate(self.state, node(self.w), wall=self.wall)

    def tearDown(self):
        self.tmp.cleanup()

    def advance(self, s):
        self.mono.t += s
        self.wall.t += s

    def outcome(self, step):
        try:
            self.gate.check(step)
            return "ALLOWED"
        except lf.LedgerDenied as e:
            return e.code

    def test_parent_revoked_mid_run(self):
        self.mon.tick()
        seq = [self.outcome("query_1")]
        self.w.revoke("ALLOWLIST", self.w.parent["allowlist_id"])
        self.advance(5)
        seq.append(self.outcome("query_2_before_refresh"))  # not yet refreshed: still allowed (bounded window)
        self.advance(10)
        self.mon.tick()
        seq.append(self.outcome("query_3_after_refresh"))
        seq.append(self.outcome("publication"))
        note("SA-02", "parent_revoked_mid_run", sequence=seq, checks=self.gate.checks)
        self.assertEqual(seq, ["ALLOWED", "ALLOWED", "DENY_PARENT_REVOKED", "DENY_PARENT_REVOKED"])

    def test_child_revoked_mid_run(self):
        self.mon.tick()
        self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
        self.advance(15)
        self.mon.tick()
        self.assertEqual(self.outcome("query"), "DENY_REVOKED")

    def test_unavailable_mid_run_then_stale(self):
        self.mon.tick()
        self.w.bucket.unavailable.add(TEST_LEDGER)
        seq = []
        for _ in range(5):  # 15 s ticks: 15, 30, 45, 60, 75 s since the last good check
            self.advance(15)
            self.mon.tick()
            seq.append(self.outcome("query"))
        note("SA-02", "ledger_unavailable_mid_run", sequence=seq)
        self.assertEqual(seq, ["ALLOWED", "ALLOWED", "ALLOWED", "ALLOWED", "DENY_LEDGER_STALE"])

    def test_monitor_stopped_state_goes_stale(self):
        self.mon.tick()
        self.advance(61)  # monitor thread dead or blocked: nothing refreshes the state file
        self.assertEqual(self.outcome("query"), "DENY_LEDGER_STALE")

    def test_state_file_missing_or_corrupt(self):
        self.assertEqual(self.outcome("query"), "DENY_LEDGER_UNAVAILABLE")
        self.state.write_text("{not json", "utf-8")
        self.assertEqual(self.outcome("query"), "DENY_LEDGER_UNAVAILABLE")

    def test_rollback_published_by_monitor(self):
        self.mon.tick()
        self.w.revoke("ALLOWLIST", "x")
        self.advance(15)
        self.mon.tick()
        g = max(self.w.bucket.objects[TEST_LEDGER])
        del self.w.bucket.objects[TEST_LEDGER][g]  # live generation goes back
        self.advance(15)
        state = self.mon.tick()
        self.assertEqual(state["status"], "DENY_LEDGER_ROLLBACK")
        self.assertEqual(self.outcome("query"), "DENY_LEDGER_ROLLBACK")

    def test_state_generation_regression_in_file(self):
        self.mon.tick()
        self.w.revoke("ALLOWLIST", "x")
        self.mon.tick()
        self.outcome("q")
        st = json.loads(self.state.read_text())
        st["generation"] -= 1
        self.state.write_text(json.dumps(st))
        self.assertEqual(self.outcome("q"), "DENY_LEDGER_ROLLBACK")

    def test_expiry_mid_run(self):
        now = datetime.now(UTC)
        clock = {"t": now}
        gate = lf.FreshnessGate(self.state, node(self.w, expires=now + timedelta(seconds=30)), wall=self.wall,
                                clock=lambda: clock["t"])
        self.mon.tick()
        first = "ALLOWED" if gate.check("q1") else None
        clock["t"] = now + timedelta(seconds=31)
        with self.assertRaises(lf.LedgerDenied) as e:
            gate.check("q2")
        note("SA-02", "expiry_mid_run", first=first, after=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_EXPIRED")

    def test_policy_fails_closed_through_fresh_source(self):
        from sarag.jobs.admission import AdmissionDenied, ApprovalPolicy

        class Repo:
            def revocations(self):
                return 0, frozenset()

        w = World(with_parent=False)
        from sarag.jobs.admission import trusted_keys, verify_allowlist
        keys = trusted_keys(f"{w.key_id}={w.public}")
        owner = verify_allowlist(w.envelope, keys, corpus_label=w.manifest["corpus_label"], min_epoch=3)
        gate = lf.FreshnessGate(self.state, lf.ApprovalNode.from_verified(owner), wall=self.wall)
        policy = ApprovalPolicy(owner, source=lf.FreshRevocationSource(Repo(), gate), min_epoch=3)
        results = {}
        try:
            policy.assert_active()
        except AdmissionDenied as e:
            results["no_state"] = e.code
        led = lf.AuthoritativeLedger(ag.gcs_ledger_source(w.bucket, TEST_LEDGER), clock=self.mono)
        mon = lf.LedgerMonitor(led, self.state, wall=self.wall)
        mon.tick()
        policy.assert_active()
        results["fresh"] = "ALLOWED"
        w.revoke("ALLOWLIST", w.child["allowlist_id"])
        mon.tick()
        try:
            policy.assert_active()
        except AdmissionDenied as e:
            results["revoked"] = e.code
        note("SA-02", "approval_policy_with_fresh_source", **results)
        self.assertEqual(results, {"no_state": "DENY_POLICY_UNAVAILABLE", "fresh": "ALLOWED",
                                   "revoked": "DENY_POLICY_UNAVAILABLE"})

    def test_detection_latency_real_threads(self):
        """Real monitor thread at a scaled interval; latency = revocation write -> first denied gate check."""
        mon = lf.LedgerMonitor(lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER)), self.state, interval=0.25)
        gate = lf.FreshnessGate(self.state, node(self.w))
        mon.start()
        try:
            lat = []
            for k in range(5):
                w = self.w
                t0 = time.perf_counter()
                w.revoke("ALLOWLIST", w.parent["allowlist_id"] if k % 2 else w.child["allowlist_id"])
                while True:
                    try:
                        gate.check("poll")
                    except lf.LedgerDenied:
                        break
                    time.sleep(0.005)
                lat.append(time.perf_counter() - t0)
                # reset world for the next sample
                self.w = World(with_parent=False)
                mon.stop()
                mon = lf.LedgerMonitor(lf.AuthoritativeLedger(ag.gcs_ledger_source(self.w.bucket, TEST_LEDGER)), self.state,
                                       interval=0.25)
                gate = lf.FreshnessGate(self.state, node(self.w))
                mon.start()
        finally:
            mon.stop()
        note("SA-02", "detection_latency_scaled", interval_s=0.25, samples_s=[round(x, 4) for x in lat], max_s=round(max(lat), 4),
             bound_s=0.25 + 0.05)
        self.assertLessEqual(max(lat), 0.25 + 0.2)


# ======================================================================== SA-03
class FakeConn:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, params=None):
        rows = self.rows

        class R:
            def fetchall(self_inner):
                return rows
        return R()


class DocumentIntegrity(unittest.TestCase):
    def setUp(self):
        self.w = World(with_parent=False)
        self.expected = mg.expected_from_manifest(self.w.manifest_raw, self.w.manifest_sha)

    def rows(self, mutate=None):
        out = []
        for d in self.w.manifest["documents"]:
            r = [d["document_id"], d["sha256"], d["mime"], d["title"], d["url"], dict(d["metadata"]), "ADMITTED"]
            out.append(r)
        if mutate:
            mutate(out)
        return [tuple(r) for r in out]

    def run_case(self, case, mutate, code):
        try:
            res = mg.verify_documents(FakeConn(self.rows(mutate)), "idx", self.expected)
            got, detail = res["status"], None
        except mg.IntegrityDenied as e:
            got, detail = e.code, e.detail
        note("SA-03", case, outcome=got, detail=detail)
        self.assertEqual(got, code, case)

    def test_clean(self):
        self.run_case("clean", None, "VERIFIED")

    def test_metadata_tampered(self):
        self.run_case("metadata_programme_changed", lambda rs: rs[0][5].update(programme_id="P-other"), "DENY_DOCUMENT_INTEGRITY")

    def test_metadata_key_added(self):
        self.run_case("metadata_key_added", lambda rs: rs[1][5].update(cycle="2027"), "DENY_DOCUMENT_INTEGRITY")

    def test_gold_identity_removed(self):
        self.run_case("metadata_key_removed", lambda rs: rs[1][5].pop("tier"), "DENY_DOCUMENT_INTEGRITY")

    def test_mime_tampered(self):
        self.run_case("mime_changed", lambda rs: rs[2].__setitem__(2, "text/html"), "DENY_DOCUMENT_INTEGRITY")

    def test_title_and_url_tampered(self):
        self.run_case("title_changed", lambda rs: rs[0].__setitem__(3, "Other"), "DENY_DOCUMENT_INTEGRITY")
        self.run_case("source_url_changed", lambda rs: rs[0].__setitem__(4, "https://evil.invalid"), "DENY_DOCUMENT_INTEGRITY")

    def test_source_sha_tampered(self):
        self.run_case("source_sha_changed", lambda rs: rs[0].__setitem__(1, "0" * 64), "DENY_DOCUMENT_INTEGRITY")

    def test_admission_state(self):
        self.run_case("admission_pending", lambda rs: rs[0].__setitem__(6, "PENDING"), "DENY_DOCUMENT_ADMISSION")
        self.run_case("admission_rejected", lambda rs: rs[2].__setitem__(6, "REJECTED"), "DENY_DOCUMENT_ADMISSION")

    def test_document_set(self):
        self.run_case("document_missing", lambda rs: rs.pop(), "DENY_DOCUMENT_SET")
        self.run_case("document_extra", lambda rs: rs.append(["x", "0" * 64, "application/json", None, None, {}, "ADMITTED"]),
                      "DENY_DOCUMENT_SET")

    def test_metadata_as_json_text(self):
        """psycopg may hand jsonb back as text in some configurations; the guard normalises it."""
        self.run_case("metadata_as_text", lambda rs: [r.__setitem__(5, json.dumps(r[5])) for r in rs], "VERIFIED")

    def test_manifest_not_signed(self):
        with self.assertRaises(mg.IntegrityDenied) as e:
            mg.expected_from_manifest(self.w.manifest_raw + b" ", self.w.manifest_sha)
        note("SA-03", "manifest_not_signed", outcome=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_MANIFEST_NOT_SIGNED")

    def test_integrity_version_and_checkpoint_evidence(self):
        out = {}
        vp = "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3"
        for case, rec, policy in (("checkpoint_missing_evidence", {}, None),
                                  ("checkpoint_wrong_version", {"document_integrity": {"version": "v0", "digest": self.expected["digest"]}}, None),
                                  ("checkpoint_wrong_digest", {"document_integrity": {"version": mg.INTEGRITY_VERSION, "digest": "0" * 64}}, None),
                                  ("checkpoint_ok", {"document_integrity": {"version": mg.INTEGRITY_VERSION, "digest": self.expected["digest"]}}, None)):
            try:
                out[case] = mg.check_checkpoint_integrity(rec, self.expected, checkpoint_sha256="1" * 64, legacy_policy=policy)
            except mg.IntegrityDenied as e:
                out[case] = e.code
        # an arbitrary legacy checkpoint is refused even with the policy selected
        try:
            mg.check_checkpoint_integrity({}, self.expected, checkpoint_sha256="1" * 64, legacy_policy=mg.LEGACY_POLICY)
        except mg.IntegrityDenied as e:
            out["legacy_arbitrary_with_policy"] = e.code
        try:  # the vpzbb record hash without the policy
            mg.check_checkpoint_integrity({}, self.expected, checkpoint_sha256=vp, legacy_policy=None)
        except mg.IntegrityDenied as e:
            out["legacy_pinned_without_policy"] = e.code
        try:
            mg.verify_documents(FakeConn(self.rows()), "idx", {**self.expected, "version": "sl26-document-integrity-v0"})
        except mg.IntegrityDenied as e:
            out["expected_wrong_version"] = e.code
        note("SA-03", "integrity_version_and_checkpoint", **out)
        self.assertEqual(out, {"checkpoint_missing_evidence": "DENY_INTEGRITY_EVIDENCE_MISSING",
                               "legacy_arbitrary_with_policy": "DENY_LEGACY_NOT_PINNED",
                               "legacy_pinned_without_policy": "DENY_INTEGRITY_EVIDENCE_MISSING",
                               "checkpoint_wrong_version": "DENY_INTEGRITY_VERSION",
                               "checkpoint_wrong_digest": "DENY_DOCUMENT_INTEGRITY", "checkpoint_ok": "VERIFIED",
                               "expected_wrong_version": "DENY_INTEGRITY_VERSION"})

    def test_digest_independent_of_row_order(self):
        recs = [mg.record(*r[:6]) for r in self.rows()]
        self.assertEqual(mg.digest(recs), mg.digest(list(reversed(recs))))

    def test_null_and_type_differences_are_not_normalised(self):
        """D-5: canonicalisation is key order only; nulls, '' vs NULL and number types are differences."""
        self.run_case("metadata_explicit_null_added", lambda rs: rs[0][5].update(cycle=None), "DENY_DOCUMENT_INTEGRITY")
        self.run_case("title_empty_vs_null", lambda rs: rs[0].__setitem__(3, "" if rs[0][3] is None else None),
                      "DENY_DOCUMENT_INTEGRITY")
        self.run_case("metadata_null_object", lambda rs: rs[0].__setitem__(5, None), "DENY_DOCUMENT_INTEGRITY")
        self.run_case("metadata_key_order", lambda rs: rs[0].__setitem__(5, dict(reversed(list(rs[0][5].items())))), "VERIFIED")


class LegacyCheckpointPolicy(unittest.TestCase):
    """D-4C: only the exact pinned E004M checkpoint (vpzbb) may lack integrity evidence, and only with the policy."""
    VP = "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3"

    def rec(self):
        pin = mg.LEGACY_CHECKPOINTS[self.VP]
        return {"experiment": "E004M", "approval_digest": pin["approval_digest"], "allowlist_id": pin["allowlist_id"],
                "index": {"index_id": pin["index_id"]}, "files": {n: v[0] for n, v in pin["files"].items()}}

    def gens(self):
        pin = mg.LEGACY_CHECKPOINTS[self.VP]
        return {**{n: v[1] for n, v in pin["files"].items()}, "checkpoint.json": pin["checkpoint_generation"]}

    def outcome(self, case, rec=None, sha=None, policy=mg.LEGACY_POLICY, prefix=None, gens=None):
        prefix = mg.LEGACY_CHECKPOINTS[self.VP]["prefix"] if prefix is None else prefix
        try:
            got = mg.legacy_identity(sha or self.VP, rec or self.rec(), policy, prefix=prefix, generations=gens or self.gens())["status"]
        except mg.IntegrityDenied as e:
            got = e.code
        note("D-4C", case, outcome=got)
        return got

    def test_matrix(self):
        r_dump = self.rec()
        r_dump["files"]["db.dump"] = "0" * 64
        r_idx = self.rec()
        r_idx["index"]["index_id"] = "other"
        r_exp = self.rec()
        r_exp["approval_digest"] = "0" * 64
        g = self.gens()
        g["db.dump"] += 1
        g2 = self.gens()
        g2["checkpoint.json"] += 1
        got = {"exact": self.outcome("legacy_exact"),
               "no_policy": self.outcome("legacy_no_policy", policy=None),
               "other_policy": self.outcome("legacy_other_policy", policy="1"),
               "other_checkpoint": self.outcome("legacy_other_checkpoint", sha="2" * 64),
               "dump_sha": self.outcome("legacy_dump_sha_changed", rec=r_dump),
               "index": self.outcome("legacy_index_changed", rec=r_idx),
               "approval": self.outcome("legacy_approval_changed", rec=r_exp),
               "prefix": self.outcome("legacy_prefix_changed", prefix="db-state/exp/e004m/other/"),
               "dump_generation": self.outcome("legacy_dump_generation_changed", gens=g),
               "record_generation": self.outcome("legacy_record_generation_changed", gens=g2)}
        self.assertEqual(got, {"exact": "LEGACY_PINNED", "no_policy": "DENY_INTEGRITY_EVIDENCE_MISSING",
                               "other_policy": "DENY_INTEGRITY_EVIDENCE_MISSING", "other_checkpoint": "DENY_LEGACY_NOT_PINNED",
                               "dump_sha": "DENY_LEGACY_IDENTITY", "index": "DENY_LEGACY_IDENTITY",
                               "approval": "DENY_LEGACY_IDENTITY", "prefix": "DENY_LEGACY_IDENTITY",
                               "dump_generation": "DENY_LEGACY_IDENTITY", "record_generation": "DENY_LEGACY_IDENTITY"})

    def test_admission_legacy_requires_pin_and_policy(self):
        """Pre-download admission of a checkpoint without integrity evidence (parent reuse and restore): denied before any
        protected read, with and without the legacy policy, because the synthetic checkpoint is not a pinned one."""
        pda = PreDownloadAdmission()
        out = {}
        for case, policy in (("parent_no_policy", None), ("parent_policy_not_pinned", mg.LEGACY_POLICY)):
            w = World(with_parent=True)
            w.set_parent(record_mutate=lambda r: r.pop("document_integrity"))
            d, ob = pda.decide(w, expect=w.expectation(legacy_policy=policy))
            out[case] = (d.code, len(ob.protected_reads()))
        for case, policy in (("restore_no_policy", None), ("restore_policy_not_pinned", mg.LEGACY_POLICY)):
            w = World(with_parent=False)
            ck = w.checkpoint_for_restore(mutate=lambda r: r.pop("document_integrity"))
            d, ob = pda.decide(w, expect=w.expectation(legacy_policy=policy), restore=ck)
            out[case] = (d.code, len(ob.protected_reads()))
        for k, v in out.items():
            note("D-4C", f"admission_{k}", outcome=v[0], protected_reads=v[1])
        self.assertEqual(out, {"parent_no_policy": ("DENY_INTEGRITY_EVIDENCE_MISSING", 0),
                               "parent_policy_not_pinned": ("DENY_LEGACY_NOT_PINNED", 0),
                               "restore_no_policy": ("DENY_INTEGRITY_EVIDENCE_MISSING", 0),
                               "restore_policy_not_pinned": ("DENY_LEGACY_NOT_PINNED", 0)})


# ======================================================================== SA-10
class RuntimeMinimisation(unittest.TestCase):
    def test_projection_and_refusal(self):
        rows = [{"qid": "q1", "question": "A?", "groups": ["g"], "answer_kind": "x"}, {"qid": "q2", "question": "B?"}]
        data = ri.project_runtime_queries(rows)
        out = {}
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "q.jsonl"
            p.write_bytes(data)
            out["projected_fields"] = sorted({k for r in ri.load_runtime_queries(p, 2) for k in r})
            for label, extra in (("groups", {"groups": ["a"]}), ("answer_kind", {"answer_kind": "list"}),
                                 ("cohort", {"cohort": "c1"}), ("gold", {"gold": "x"}), ("unknown", {"note": "x"})):
                p.write_text(json.dumps({"qid": "q1", "question": "A?", **extra}) + "\n", "utf-8")
                try:
                    ri.load_runtime_queries(p, 1)
                    out[label] = "ALLOWED"
                except ri.RuntimeInputDenied as e:
                    out[label] = e.code
        note("SA-10", "runtime_query_fields", **out)
        self.assertEqual(out["projected_fields"], ["qid", "question"])
        for label in ("groups", "answer_kind", "cohort", "gold"):
            self.assertEqual(out[label], "DENY_EVALUATOR_LABEL_IN_RUNTIME")
        self.assertEqual(out["unknown"], "DENY_QUERY_FIELDS")

    def test_runner_source_has_no_evaluator_labels(self):
        """Static regression: run_queries never reads q["groups"] and its ranking row carries no evaluator field."""
        src = (HERE.parent / "exp_gcp.py").read_text("utf-8")
        fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "run_queries")
        body = ast.get_source_segment(src, fn)
        names = {"groups", "answer_kind", "cohort", "qrel", "gold"}
        hits = sorted(n for n in names if f'"{n}"' in body or f"'{n}'" in body)
        note("SA-10", "run_queries_static", evaluator_fields_referenced=hits)
        self.assertEqual(hits, [])
        self.assertTrue(ri.ranking_row_is_label_free({"qid": "q", "status": "OK", "chunk_top50": []}))
        self.assertFalse(ri.ranking_row_is_label_free({"qid": "q", "groups": []}))


# ======================================================================== SA-06
class MeasurementContract(unittest.TestCase):
    def test_query_clock(self):
        c = measurement.QueryClock()
        for s in ("policy_pre", "encode", "dense", "lexical", "fusion", "authorize", "policy_post"):
            with c.stage(s):
                time.sleep(0.002)
        r = c.record()
        note("SA-06", "query_clock", stages=sorted(k for k, v in r.items() if isinstance(v, float)), rerank=r["rerank"])
        self.assertIsNone(r["rerank"])
        self.assertAlmostEqual(r["search_legs"], r["dense"] + r["lexical"] + r["fusion"], places=6)
        self.assertGreaterEqual(r["total"], sum(r[k] for k in measurement.STAGES if r[k] is not None) - 1e-6)
        with self.assertRaises(KeyError):
            with c.stage("bogus"):
                pass

    def test_cpu_profile_parses_isa_flags(self):
        sample = ("processor\t: 0\nmodel name\t: Synthetic CPU @ 2.0GHz\nflags\t\t: fpu sse4_2 avx avx2 fma avx512f avx512_vnni\n"
                  "processor\t: 1\nmodel name\t: Synthetic CPU @ 2.0GHz\nflags\t\t: fpu sse4_2 avx avx2 fma avx512f avx512_vnni\n")
        p = measurement.cpu_profile(sample)
        note("SA-06", "cpu_profile", **p)
        self.assertEqual(p["logical_cpus"], 2)
        self.assertTrue(p["isa_flags"]["avx512f"] and p["isa_flags"]["avx512_vnni"])
        self.assertFalse(p["isa_flags"]["amx_tile"])

    def test_host_profile_local(self):
        hp = measurement.host_profile()
        note("SA-06", "host_profile_local", contract=hp["contract"], torch=hp.get("torch"), threads=hp.get("threads"),
             cpu_capability=hp.get("cpu_capability"))
        self.assertEqual(hp["contract"], "SL26-MEASURE-V1")


# ======================================================================== driver integration (read observation)
class DriverIntegration(unittest.TestCase):
    """driver.step_exp / step_exp_restore with a fake bucket: denial before any protected read; no subprocess; publication
    gate after the run."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        work = Path(self.tmp.name)
        (work / "evidence").mkdir()
        self.w = World(with_parent=True)
        import driver
        self.driver = driver
        self.patches = [mock.patch.object(driver, "WORK", work), mock.patch.object(driver, "EV", work / "evidence"),
                        mock.patch.object(driver, "load_exp_pins", lambda eid, mode: (self.w.bucket, {"objects": self.w.pins})),
                        mock.patch.object(driver, "exp_expectation", lambda b, pins, eid, mode: self.w.expectation()),
                        mock.patch.object(driver, "e000_env", lambda: {}),
                        mock.patch.dict(os.environ, {"EXP_ID": "E021H", "EXP_MODE": "real", "TRUST_OBJECT": "b0/remediation/trust.json",
                                                     "TRUST_GENERATION": str(self.w.trust_pin()["generation"]),
                                                     "TRUST_SHA256": self.w.trust_pin()["sha256"], "REVOCATION_OBJECT": TEST_LEDGER,
                                                     "INPUT_PIN_OBJECT": "pins/syn.json", "INPUT_PIN_GENERATION": "1",
                                                     "INPUT_PIN_SHA256": "0" * 64, "LEDGER_REFRESH_S": "0.2"})]
        for p in self.patches:
            p.start()
        self.calls = []

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def ev(self, name):
        return json.loads((self.driver.EV / name).read_text())

    def fake_sh(self, revoke=None):
        def sh(cmd, **kw):
            self.calls.append(cmd)
            work = self.driver.WORK / "exp_work"
            (work / "rankings.jsonl").write_text('{"qid":"q1"}\n')
            if revoke:
                self.w.revoke("ALLOWLIST", revoke)
            return subprocess.CompletedProcess(cmd, 0, "{}", "")
        return sh

    def test_denied_before_download_no_subprocess(self):
        self.w.revoke("ALLOWLIST", self.w.parent["allowlist_id"])
        with mock.patch.object(self.driver, "sh", self.fake_sh()):
            ok = self.driver.step_exp()
        adm, stg = self.ev("exp_admission.json"), self.ev("exp_staging.json")
        note("SA-01", "driver_step_exp_denied", ok=ok, code=adm["decision"]["code"], reads=adm["reads"]["content_reads_by_class"],
             protected_reads=adm["reads"]["protected_reads"], staging=stg["status"], subprocess_calls=len(self.calls),
             inputs_dir_files=len(list((self.driver.WORK / "exp_inputs").rglob("*"))))
        self.assertFalse(ok)
        self.assertEqual(adm["decision"]["code"], "DENY_PARENT_REVOKED")
        self.assertEqual(adm["reads"]["protected_reads"], 0)
        self.assertEqual(self.calls, [])
        self.assertEqual(list((self.driver.WORK / "exp_inputs").rglob("*")), [])

    def test_allowed_then_publication_gate_denies_after_mid_run_revocation(self):
        with mock.patch.object(self.driver, "sh", self.fake_sh(revoke=self.w.child["allowlist_id"])):
            ok = self.driver.step_exp()
        adm, stg, pub = self.ev("exp_admission.json"), self.ev("exp_staging.json"), self.ev("exp_publication.json")
        note("SA-02", "driver_publication_gate", ok=ok, admission=adm["decision"]["status"],
             protected_reads_at_decision=adm["reads"]["protected_reads"], staged=len(stg["objects"]),
             publication=pub["status"], code=pub.get("code"),
             rankings_published=(self.driver.EV / "rankings.jsonl").exists())
        self.assertEqual(adm["decision"]["status"], "ALLOWED")
        self.assertEqual(adm["reads"]["protected_reads"], 0)
        self.assertEqual(pub["status"], "DENIED")
        self.assertFalse((self.driver.EV / "rankings.jsonl").exists())
        self.assertFalse(ok)

    def test_allowed_and_published(self):
        with mock.patch.object(self.driver, "sh", self.fake_sh()):
            self.driver.step_exp()
        pub = self.ev("exp_publication.json")
        state = json.loads((self.driver.WORK / "ledger_state.json").read_text())
        note("SA-02", "driver_publication_allowed", publication=pub["status"], state_status=state["status"],
             rankings_published=(self.driver.EV / "rankings.jsonl").exists())
        self.assertEqual(pub["status"], "ALLOWED")
        self.assertTrue((self.driver.EV / "rankings.jsonl").exists())

    def test_restore_revoked_denied_before_dump(self):
        rs = self.w.checkpoint_for_restore(prefix="db-state/exp/e021h/run9/")
        self.w.revoke("ALLOWLIST", self.w.child["allowlist_id"])
        env = {"CKPT_PREFIX": rs["prefix"], "CKPT_JSON_GENERATION": str(rs["record_pin"]["generation"]),
               "CKPT_JSON_SHA256": rs["record_pin"]["sha256"], "EXPECT_DENIED_BEFORE_DOWNLOAD": "1"}
        with mock.patch.dict(os.environ, env), mock.patch.object(self.driver, "sh", self.fake_sh()):
            ok = self.driver.step_exp_restore()
        adm, res = self.ev("exp_admission.json"), self.ev("exp_restore.json")
        note("SA-01", "driver_restore_revoked", ok=ok, code=adm["decision"]["code"], protected_reads=adm["reads"]["protected_reads"],
             objects_read=[o["object"].rsplit("/", 1)[-1] for o in adm["reads"]["objects_read"]], subprocess_calls=len(self.calls),
             restore_status=res["status"])
        self.assertTrue(ok)  # expected denial observed
        self.assertEqual(adm["reads"]["protected_reads"], 0)
        self.assertEqual(self.calls, [])

    def test_e000_paths_retired(self):
        with self.assertRaises(self.driver.RetiredPath):
            self.driver.step_e000()
        with self.assertRaises(self.driver.RetiredPath):
            self.driver.step_e000_restore()
        note("SA-01", "e000_paths_retired", step_e000="RetiredPath", step_e000_restore="RetiredPath")


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("SL26_REALTIME") == "1", "real-time 15 s / 60 s run (about 2 minutes); set SL26_REALTIME=1")
class RealTimeFreshness(unittest.TestCase):
    """D-3: the approved parameters in real time (refresh 15 s, max staleness 60 s), not the accelerated interval."""

    def run_until_denied(self, gate, limit):
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < limit:
            try:
                gate.check("poll")
            except lf.LedgerDenied as e:
                return time.perf_counter() - t0, e.code
            time.sleep(0.1)
        return None, "NOT_DENIED"

    def test_revocation_detected_within_refresh_interval(self):
        with tempfile.TemporaryDirectory() as d:
            w = World(with_parent=True)
            state = Path(d) / "ledger_state.json"
            mon = lf.LedgerMonitor(lf.AuthoritativeLedger(ag.gcs_ledger_source(w.bucket, TEST_LEDGER)), state,
                                   interval=lf.REFRESH_INTERVAL_S)
            gate = lf.FreshnessGate(state, node(w), max_staleness=lf.MAX_STALENESS_S)
            mon.start()
            try:
                time.sleep(3)  # revoke at an arbitrary phase of the 15 s cycle
                w.revoke("ALLOWLIST", w.parent["allowlist_id"])
                lat, code = self.run_until_denied(gate, 40)
            finally:
                mon.stop()
        note("D-3", "realtime_parent_revocation", interval_s=lf.REFRESH_INTERVAL_S, detected_after_s=round(lat or -1, 3),
             code=code, monitor_errors=mon.errors)
        self.assertEqual(code, "DENY_PARENT_REVOKED")
        self.assertLessEqual(lat, lf.REFRESH_INTERVAL_S + 1.0)

    def test_unavailable_ledger_fails_closed_at_max_staleness(self):
        with tempfile.TemporaryDirectory() as d:
            w = World(with_parent=False)
            state = Path(d) / "ledger_state.json"
            mon = lf.LedgerMonitor(lf.AuthoritativeLedger(ag.gcs_ledger_source(w.bucket, TEST_LEDGER)), state,
                                   interval=lf.REFRESH_INTERVAL_S)
            gate = lf.FreshnessGate(state, node(w), max_staleness=lf.MAX_STALENESS_S)
            mon.start()
            last_ok = json.loads(state.read_text("utf-8"))["checked_epoch"]
            try:
                w.bucket.unavailable.add(TEST_LEDGER)
                t_unavail = time.time()
                lat, code = self.run_until_denied(gate, lf.MAX_STALENESS_S + 30)
            finally:
                mon.stop()
        since_last_ok = t_unavail - last_ok + (lat or 0)
        note("D-3", "realtime_ledger_unavailable", max_staleness_s=lf.MAX_STALENESS_S, denied_after_unavailable_s=round(lat or -1, 3),
             since_last_successful_check_s=round(since_last_ok, 3), code=code, monitor_errors=mon.errors)
        self.assertEqual(code, "DENY_LEDGER_STALE")
        self.assertGreaterEqual(since_last_ok, lf.MAX_STALENESS_S)
        self.assertLessEqual(since_last_ok, lf.MAX_STALENESS_S + 1.0)
