"""P40 review-only signed evaluation preflight. No scores, index writes, or approvals.

Authority public keys must be supplied by a trusted deployment service, not by
the evaluation bundle. This validates signed *claims*, not actual index bytes,
owner authorization, or retriever execution.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

EVIDENCE = re.compile(r"SRC[0-9]{3}@[0-9a-f]{16}:p[1-9][0-9]*\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
GATES = ("B01", "B02", "B03", "B04", "B05", "B06", "B08", "B09", "B10")


class ApprovalBlocked(ValueError):
    """Raised when a required authorization or provenance proof is absent."""


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ApprovalBlocked(reason)


def canonical(value: Any) -> bytes:
    """Use the same canonicalization as the offline P39 protocol."""
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _timestamp(value: Any) -> datetime:
    _require(isinstance(value, str), "TIMESTAMP_MISSING")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApprovalBlocked("TIMESTAMP_INVALID") from exc
    _require(parsed.tzinfo is not None, "TIMESTAMP_UNZONED")
    return parsed.astimezone(timezone.utc)


def verify_signed_run(
    bundle: dict[str, Any],
    release: dict[str, Any],
    index: dict[str, Any],
    attestation: dict[str, Any],
    predictions: dict[str, Any],
    trusted_authority_pem: bytes,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Validate release/index/prediction scope; return metadata, NEVER metrics."""
    _require(bundle.get("schema_version") == "P38-EVAL-CONTRACT-v1", "BUNDLE_SCHEMA")
    _require(bundle.get("artifact_status") == "PROPOSAL_ONLY_NOT_GOLD", "BUNDLE_STATUS")
    _require(bundle.get("heldout_blind") is False, "HELDOUT_BLIND_FALSE_CLAIM")
    _require(release.get("schema_version") == "P38-OWNER-RELEASE-v1", "RELEASE_SCHEMA")
    _require(index.get("schema_version") == "P39-INDEX-MANIFEST-v1", "INDEX_SCHEMA")
    _require(
        attestation.get("payload", {}).get("schema_version") == "P39-APPROVAL-ATTESTATION-v1",
        "ATTESTATION_SCHEMA",
    )
    _require(predictions.get("schema_version") == "P39-PREDICTIONS-v1", "PREDICTIONS_SCHEMA")
    _require(bool(release.get("owner_approval_record_id")), "OWNER_APPROVAL_MISSING")
    _require(bool(release.get("index_approval_record_id")), "INDEX_APPROVAL_MISSING")
    _require(release.get("heldout_nonblind_acknowledged") is True, "NONBLIND_NOT_ACKNOWLEDGED")

    sources = bundle.get("source_registry")
    qrels = bundle.get("qrels")
    cases = bundle.get("cases")
    _require(isinstance(sources, list) and len(sources) == 26, "SOURCE_COUNT")
    _require(isinstance(qrels, list) and len(qrels) == 56, "QREL_COUNT")
    _require(isinstance(cases, list) and len(cases) == 32, "CASE_COUNT")
    registry = {item["source_id"]: item for item in sources}
    _require(len(registry) == len(sources), "DUPLICATE_SOURCES")
    case_ids = {item["case_id"] for item in cases}
    _require(len(case_ids) == len(cases), "DUPLICATE_CASES")
    required_sources = {item["source_id"] for item in qrels}
    _require(len(required_sources) == 7, "REQUIRED_SOURCE_SCOPE")
    _require(set(release.get("admitted_source_ids", ())) == required_sources, "SOURCE_ADMISSION")
    _require(set(release.get("source_sha256", {})) == required_sources, "RELEASE_SOURCE_SCOPE")

    for sid in required_sources:
        _require(sid in registry, "UNREGISTERED_SOURCE")
        _require(
            release["source_sha256"][sid] == registry[sid]["raw_sha256"],
            "SOURCE_DIGEST_MISMATCH",
        )
        gate = release.get("source_gate_records", {}).get(sid, {})
        _require(bool(gate.get("decision_record_id")), "SOURCE_DECISION_MISSING")
        _require(
            all(gate.get("gates", {}).get(code) == "APPROVED" for code in GATES),
            "SOURCE_GATES_PENDING",
        )

    approved_cases = release.get("cases", {})
    _require(set(approved_cases) == case_ids, "CASE_APPROVAL_SCOPE")
    for cid in case_ids:
        case = approved_cases[cid]
        _require(case.get("owner_gold_status") == "APPROVED", "CASE_GOLD_PENDING")
        _require(bool(case.get("approved_answer_sha256")), "ANSWER_DIGEST_MISSING")
        _require(case.get("official_split") in {"DEV", "VALIDATION", "HELDOUT_TEST"}, "SPLIT_PENDING")
        _require(case.get("expected_action") in {"ANSWER", "CLARIFY", "ABSTAIN"}, "ACTION_PENDING")

    approved_qrels = release.get("qrels", ())
    actual_keys = {
        (item["case_id"], item["claim_id"], item["evidence_id"]) for item in qrels
    }
    approved_keys = {
        (item["case_id"], item["claim_id"], item["evidence_id"]) for item in approved_qrels
    }
    _require(len(actual_keys) == 56 and len(approved_keys) == 56, "QREL_DUPLICATE")
    _require(actual_keys == approved_keys, "QREL_APPROVAL_SCOPE")
    _require(
        all(
            item.get("approved_qrel") is True
            and type(item.get("owner_grade")) is int
            and item["owner_grade"] in (0, 1, 2)
            for item in approved_qrels
        ),
        "QREL_GRADE_PENDING",
    )

    _require(index.get("bundle_sha256") == digest(bundle), "INDEX_BUNDLE_BINDING")
    _require(
        index.get("index_approval_record_id") == release["index_approval_record_id"],
        "INDEX_APPROVAL_BINDING",
    )
    _require(index.get("raw_pdf_only") is True, "INDEX_NOT_RAW_ONLY")
    _require(index.get("contains_gold_answers") is False, "INDEX_ANSWER_LEAKAGE")
    _require(index.get("contains_qrel_labels") is False, "INDEX_QREL_LEAKAGE")
    _require(isinstance(index.get("index_content_sha256"), str), "INDEX_SHA_MISSING")
    _require(bool(HEX.fullmatch(index["index_content_sha256"])), "INDEX_SHA_INVALID")
    indexed_sources = index.get("indexed_sources", ())
    _require(len(indexed_sources) == len(required_sources), "INDEX_SOURCE_COUNT")
    indexed = {item["source_id"]: item for item in indexed_sources}
    _require(len(indexed) == len(indexed_sources), "INDEX_SOURCE_DUPLICATE")
    _require(set(indexed) == required_sources, "INDEX_SOURCE_SCOPE")
    for sid, item in indexed.items():
        _require(item["raw_sha256"] == registry[sid]["raw_sha256"], "INDEX_SOURCE_SHA")

    locators = index.get("indexed_evidence_ids", ())
    _require(isinstance(locators, list) and bool(locators), "INDEX_LOCATORS_MISSING")
    allowed = set(locators)
    _require(len(allowed) == len(locators), "INDEX_LOCATORS_DUPLICATED")
    for locator in allowed:
        _require(isinstance(locator, str) and bool(EVIDENCE.fullmatch(locator)), "LOCATOR_INVALID")
        sid, rest = locator.split("@", 1)
        digest_prefix, physical_page = rest.split(":p", 1)
        _require(sid in indexed, "LOCATOR_SOURCE_UNADMITTED")
        _require(registry[sid]["raw_sha256"].startswith(digest_prefix), "LOCATOR_SHA_MISMATCH")
        _require(1 <= int(physical_page) <= registry[sid]["physical_pages"], "LOCATOR_PAGE_INVALID")
    _require({q["evidence_id"] for q in qrels} <= allowed, "QREL_NOT_INDEXED")

    payload = attestation.get("payload", {})
    _require(
        set(payload)
        == {
            "schema_version",
            "bundle_sha256",
            "owner_release_sha256",
            "index_manifest_sha256",
            "index_approval_record_id",
            "issued_at",
            "expires_at",
        },
        "ATTESTATION_FIELDS",
    )
    _require(payload["bundle_sha256"] == digest(bundle), "ATTESTATION_BUNDLE_SHA")
    _require(payload["owner_release_sha256"] == digest(release), "ATTESTATION_RELEASE_SHA")
    _require(payload["index_manifest_sha256"] == digest(index), "ATTESTATION_INDEX_SHA")
    _require(
        payload["index_approval_record_id"] == index["index_approval_record_id"],
        "ATTESTATION_INDEX_APPROVAL",
    )
    issued, expires = _timestamp(payload["issued_at"]), _timestamp(payload["expires_at"])
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    _require(issued <= current + timedelta(minutes=5), "ATTESTATION_FROM_FUTURE")
    _require(issued < expires <= issued + timedelta(days=30), "ATTESTATION_LIFETIME")
    _require(current < expires, "ATTESTATION_EXPIRED")
    _require(isinstance(trusted_authority_pem, bytes), "TRUST_ANCHOR_MISSING")
    try:
        public_key = serialization.load_pem_public_key(trusted_authority_pem)
        _require(isinstance(public_key, Ed25519PublicKey), "TRUST_ANCHOR_TYPE")
        signature = base64.b64decode(attestation["signature_base64"], validate=True)
        public_key.verify(signature, canonical(payload))
    except (InvalidSignature, ValueError, TypeError, KeyError) as exc:
        raise ApprovalBlocked("SIGNATURE_INVALID") from exc

    _require(predictions.get("index_build_id") == index.get("index_build_id"), "RUN_INDEX_BUILD")
    _require(isinstance(predictions.get("retriever_config_sha256"), str), "RETRIEVER_SHA_MISSING")
    _require(bool(HEX.fullmatch(predictions["retriever_config_sha256"])), "RETRIEVER_SHA_INVALID")
    records = predictions.get("records")
    _require(isinstance(records, list) and len(records) == len(cases), "RUN_CASE_COUNT")
    seen: set[str] = set()
    for record in records:
        cid = record["case_id"]
        _require(cid in case_ids and cid not in seen, "RUN_CASE_DUPLICATE_OR_UNKNOWN")
        seen.add(cid)
        _require(record.get("predicted_action") in {"ANSWER", "CLARIFY", "ABSTAIN"}, "RUN_ACTION")
        ranked = record.get("retrieved_evidence_ids", ())
        _require(isinstance(ranked, list), "RUN_RANKING_INVALID")
        _require(len(ranked) == len(set(ranked)), "RUN_RANKING_DUPLICATE")
        _require(all(item in allowed for item in ranked), "RUN_EVIDENCE_NOT_IN_INDEX")
    return {
        "status": "SIGNED_METADATA_PREFLIGHT_ONLY",
        "case_count": len(cases),
        "qrel_count": len(qrels),
        "source_count": len(required_sources),
        "index_build_id": index["index_build_id"],
        "index_manifest_sha256": digest(index),
        "nonblind_heldout": True,
        "may_score": False,
        "limitations": [
            "Owner identity and authorization were not checked against external governance",
            "Actual index shards and retriever output were not independently authenticated",
            "No Gold, index admission or production scoring permission is granted by this function",
        ],
    }
