"""P40 guard: all records and keys are synthetic; no Gold or real index."""
from __future__ import annotations

import copy
import hashlib
import json
import unittest
from datetime import datetime, timedelta, timezone

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.p40_signed_eval_guard import ApprovalBlocked, canonical, digest, verify_signed_run


def fixtures():
    sources = []
    for i in range(1, 27):
        sid = f"SRC{i:03d}"
        sources.append({
            "source_id": sid, "physical_pages": 4,
            "raw_sha256": hashlib.sha256(f"mock:{sid}".encode()).hexdigest(),
        })
    records = []
    qrels = []
    for i in range(32):
        split = "DEV" if i < 16 else "VALIDATION" if i < 25 else "HELDOUT_TEST"
        sid = f"SRC{(i % 3) + 1:03d}" if i < 16 else f"SRC{(i % 2) + 4:03d}" if i < 25 else f"SRC{(i % 2) + 6:03d}"
        cid = f"MOCK{i:02d}"
        records.append({"case_id": cid, "proposed_split_nonblind": split, "source_ids": [sid]})
        for j in range(2 if i < 24 else 1):
            qrels.append({
                "case_id": cid, "claim_id": f"C{j}",
                "source_id": sid,
                "evidence_id": f"{sid}@{sources[int(sid[3:])-1]['raw_sha256'][:16]}:p{j+1}",
            })
    bundle = {"schema_version": "P38-EVAL-CONTRACT-v1", "artifact_status": "PROPOSAL_ONLY_NOT_GOLD",
              "heldout_blind": False, "source_registry": sources, "qrels": qrels, "cases": records}
    used = sorted({q["source_id"] for q in qrels})
    gates = ("B01", "B02", "B03", "B04", "B05", "B06", "B08", "B09", "B10")
    release = {
        "schema_version": "P38-OWNER-RELEASE-v1", "owner_approval_record_id": "TEST-ONLY",
        "index_approval_record_id": "TEST-ONLY", "heldout_nonblind_acknowledged": True,
        "admitted_source_ids": used,
        "source_sha256": {s: sources[int(s[3:])-1]["raw_sha256"] for s in used},
        "source_gate_records": {s: {"decision_record_id": "TEST-ONLY",
                                  "gates": {g: "APPROVED" for g in gates}} for s in used},
        "cases": {c["case_id"]: {"owner_gold_status": "APPROVED",
                 "approved_answer_sha256": "a"*64, "official_split": c["proposed_split_nonblind"],
                 "expected_action": "ANSWER"} for c in records},
        "qrels": [{"case_id": q["case_id"], "claim_id": q["claim_id"],
                   "evidence_id": q["evidence_id"], "approved_qrel": True,
                   "owner_grade": 2} for q in qrels],
    }
    index = {
        "schema_version": "P39-INDEX-MANIFEST-v1", "bundle_sha256": digest(bundle),
        "index_build_id": "TEST-INDEX-ONLY", "index_approval_record_id": "TEST-ONLY",
        "raw_pdf_only": True, "contains_gold_answers": False, "contains_qrel_labels": False,
        "index_content_sha256": "b"*64,
        "indexed_sources": [{"source_id": sid, "raw_sha256": sources[int(sid[3:])-1]["raw_sha256"]} for sid in used],
        "indexed_evidence_ids": sorted({q["evidence_id"] for q in qrels}),
    }
    pred = {"schema_version": "P39-PREDICTIONS-v1", "index_build_id": index["index_build_id"],
            "retriever_config_sha256": "c"*64,
            "records": [{"case_id": c["case_id"], "predicted_action": "ANSWER",
                         "retrieved_evidence_ids": []} for c in records]}
    key = Ed25519PrivateKey.generate()
    now = datetime.now(timezone.utc)
    payload = {
        "schema_version": "P39-APPROVAL-ATTESTATION-v1", "bundle_sha256": digest(bundle),
        "owner_release_sha256": digest(release), "index_manifest_sha256": digest(index),
        "index_approval_record_id": "TEST-ONLY",
        "issued_at": (now-timedelta(minutes=1)).isoformat(),
        "expires_at": (now+timedelta(minutes=30)).isoformat(),
    }
    import base64
    att = {"payload": payload, "signature_base64": base64.b64encode(key.sign(canonical(payload))).decode()}
    pem = key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return bundle, release, index, att, pred, pem


class P40GuardTests(unittest.TestCase):
    def setUp(self):
        self.args = list(fixtures())

    def call(self):
        return verify_signed_run(*self.args)

    def test_synthetic_metadata_only(self):
        result = self.call()
        self.assertEqual(result["status"], "SIGNED_METADATA_PREFLIGHT_ONLY")
        self.assertIs(result["may_score"], False)
        self.assertEqual(result["qrel_count"], 56)

    def test_owner_missing(self):
        self.args[1]["owner_approval_record_id"] = None
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_gold_pending(self):
        first = next(iter(self.args[1]["cases"]))
        self.args[1]["cases"][first]["owner_gold_status"] = "PENDING"
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_qrel_unapproved(self):
        self.args[1]["qrels"][0]["approved_qrel"] = False
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_index_membership(self):
        self.args[2]["indexed_evidence_ids"].pop()
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_index_leakage(self):
        self.args[2]["contains_gold_answers"] = True
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_untrusted_signature(self):
        other = Ed25519PrivateKey.generate()
        self.args[5] = other.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_modified_release_after_signing(self):
        self.args[1]["notes"] = "changed"
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_prediction_uses_nonindexed_page(self):
        self.args[4]["records"][0]["retrieved_evidence_ids"] = ["SRC001@" + self.args[0]["source_registry"][0]["raw_sha256"][:16] + ":p4"]
        with self.assertRaises(ApprovalBlocked):
            self.call()

    def test_no_blind_claim(self):
        self.args[0]["heldout_blind"] = True
        with self.assertRaises(ApprovalBlocked):
            self.call()


if __name__ == "__main__":
    unittest.main()
