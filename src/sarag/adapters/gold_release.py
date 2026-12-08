"""Verify release controls before constructing a Gold document loader catalog."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from sarag.adapters.gold import (
    GOLD_MIME,
    NAMESPACES,
    Configuration,
    GoldBinding,
    GoldCatalog,
    GoldDenied,
    ProgrammeCycle,
    _json_object,
    read_confined,
)
from sarag.contracts.ids import sha256_hex


@dataclass(frozen=True)
class GoldReleasePin:
    version: str
    marker_generation: str
    marker_sha256: str
    snapshot_manifest_sha256: str
    snapshot_checksums_sha256: str
    handoff_sha256: str
    lineage_sha256: str
    strict_count: int
    extended_count: int


HISTORICAL_V1 = GoldReleasePin(
    version="SL26-HISTORICAL-EVAL-FROZEN-V1",
    marker_generation="1796122758222679",
    marker_sha256="7d735bf08b58d6a9d6a6468e7b40ef3e351fa30381f95521933fb49d465e8eb9",
    snapshot_manifest_sha256="66a1fe1aa20b5740b1e3d8fcec300334bf7c6e82fb411dc8a980796eab856733",
    snapshot_checksums_sha256="e5daef576fdf6946c509f9dd377004bd4e5a461a12e1272a26b0ba1df951e9c4",
    handoff_sha256="b491014f1afcc266c86333f7afd3e4970e7da9fc748a5d599c4664abe1b8f2a2",
    lineage_sha256="b2dd173f8efbefb9fdb8b1eec4ba6c9d74666a22852f0765102770887313977d",
    strict_count=90,
    extended_count=105,
)
_CONFIGS: tuple[tuple[str, Configuration], ...] = (
    ("strict", "STRICT_VERIFIED"),
    ("extended", "EXTENDED_INTERNAL"),
)


def _expect(condition: bool, code: str = "DENY_RELEASE_CONTROLS") -> None:
    if not condition:
        raise GoldDenied(code)


def _read(root: Path, name: str, digest: str) -> bytes:
    data = read_confined(root, name)
    _expect(sha256_hex(data) == digest)
    return data


def _object(data: bytes) -> dict[str, Any]:
    return _json_object(data)


def _unique(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    result = {row[key]: row for row in rows}
    _expect(len(result) == len(rows))
    return result


def _jsonl(data: bytes, key: str) -> dict[str, dict[str, Any]]:
    return _unique([_object(line) for line in data.splitlines() if line.strip()], key)


def _configuration_members(
    root: Path, snapshot: dict[str, Any], marker: dict[str, Any], pin: GoldReleasePin
) -> dict[Configuration, set[str]]:
    configurations = _unique(snapshot["configurations"], "configuration")
    members = {}
    for short, cfg in _CONFIGS:
        digest = configurations[short]["candidate_config_sha256"]
        _expect(marker[f"governance/config/{short}.json"]["sha256"] == digest)
        definition = _object(_read(root, f"config/{short}.json", digest))
        ids = set(definition["source_ids"])
        count = pin.strict_count if short == "strict" else pin.extended_count
        _expect(
            definition["configuration"] == short
            and definition["version"] == snapshot["signed_candidate_version"]
            and len(ids) == len(definition["source_ids"]) == definition["documents"] == count
            and configurations[short]["document_count"] == count,
            "DENY_CONFIG",
        )
        members[cfg] = ids
    _expect(members["STRICT_VERIFIED"] <= members["EXTENDED_INTERNAL"], "DENY_CONFIG")
    return members


def _bindings(
    source: dict[str, Any],
    approval: dict[str, Any],
    handoff: dict[str, Any],
    members: dict[Configuration, set[str]],
    marker: dict[str, Any],
) -> dict[Configuration, GoldBinding]:
    document_id = source["source_id"]
    relative = f"research_corpus/documents/{document_id}.json"
    derivative = source["derivative"]["json"]
    md = source["derivative"]["markdown"]
    metadata = handoff["metadata"]
    configs = {config for config, ids in members.items() if document_id in ids}
    _expect(
        configs
        == set(source["configs"])
        == set(approval["configurations"])
        == set(metadata["configurations"])
        and "EXTENDED_INTERNAL" in configs,
        "DENY_CONFIG",
    )
    _expect(approval["research_admission"] == "APPROVED_INTERNAL", "DENY_ADMISSION")
    _expect(approval["privacy"] == "APPROVED_FOR_EXACT_SANITIZED_BYTES", "DENY_PRIVACY")
    _expect(approval["public_publication"] == "PENDING_SEPARATE", "DENY_PUBLICATION")
    _expect(
        derivative["path"] == relative
        and derivative == handoff["sanitized_derivative"]
        and relative.removesuffix(".json") + ".md" == md["path"]
        and source["edition"] == approval["edition"] == metadata["edition"]
        and derivative["sha256"] == approval["sanitized_sha256"]
        and approval["approval_record"] == "OWNER_APPROVAL_RECORD.json"
        and source["raw_sha256"] == handoff["source_sha256_historical"]
        and source["generation"] == handoff["historical_generation"]
        and source["programme_cycles"] == metadata["programme_cycles"]
        and handoff["sanitized_mime"] == GOLD_MIME
        and handoff["pending_import"]["raw_key"] is None
        and handoff["pending_import"]["elt_manifest_version"] is None,
        "DENY_APPROVAL_BINDING",
    )
    conditional = "STRICT_VERIFIED" not in configs
    cohort = "extended-only" if conditional else "shared"
    for ext, artifact in (("json", derivative), ("md", md)):
        record = marker[f"documents/{cohort}/{document_id}.{ext}"]
        _expect(record["sha256"] == artifact["sha256"], "DENY_GOLD_MARKER")
    inventory = marker[f"documents/{cohort}/{document_id}.json"]
    date_status = metadata["publisher_date_status"]
    scope_pair = (source["scope"], metadata["scope_status"])
    _expect(
        (
            scope_pair == ("CTSV_CONDITIONAL_NO_CONFIRMED_COVERAGE", "REVIEW_REQUIRED")
            and date_status == "UNKNOWN"
            and source["published_at"] is None
        )
        if conditional
        else scope_pair == ("READY", "READY"),
        "DENY_CONFIG",
    )
    return {
        config: GoldBinding(
            document_id=document_id,
            edition=source["edition"],
            sha256=derivative["sha256"],
            input_ref=f"{NAMESPACES[config]}/{document_id}.json",
            research_admission=approval["research_admission"],
            privacy=approval["privacy"],
            publication=approval["public_publication"],
            raw_sha256=source["raw_sha256"],
            raw_generation=source["generation"],
            historical_origin=handoff["historical_origin"],
            original_mime=handoff["original_mime"],
            authority_url=handoff["authority_url"],
            gold_generation=inventory["generation"],
            bytes=inventory["bytes"],
            programme_cycles=tuple(
                ProgrammeCycle.model_validate(x) for x in source["programme_cycles"]
            ),
            published_at=source["published_at"],
            publisher_date_status=date_status,
            scope_status=source["scope"],
            handoff_scope_status=metadata["scope_status"],
            conditional_ctsv_scope=conditional,
        )
        for config in configs
    }


def load_gold_catalogs(
    control_root: Path,
    marker_bytes: bytes,
    marker_generation: str,
    *,
    pin: GoldReleasePin = HISTORICAL_V1,
) -> dict[Configuration, GoldCatalog]:
    """Read only release controls. The returned catalogs have no evaluation or RAW store."""
    root = control_root.absolute()
    try:
        _expect(
            marker_generation == pin.marker_generation
            and sha256_hex(marker_bytes) == pin.marker_sha256,
            "DENY_GOLD_MARKER",
        )
        marker = _object(marker_bytes)
        _expect(
            marker["version"] == pin.version
            and marker["tier"] == "GOLD"
            and marker["status"] == "DATA_SYNC_VERIFIED"
            and marker["publication"] == "PENDING_SEPARATE"
            and marker["snapshot_checksums_sha256"] == pin.snapshot_checksums_sha256
            and marker["documents"] == pin.extended_count
            and marker["strict_shared"] == pin.strict_count
            and marker["extended_only"] == pin.extended_count - pin.strict_count,
            "DENY_GOLD_MARKER",
        )
        prefix = f"releases/{pin.version}/"
        inventory = _unique(marker["objects"], "key")
        _expect(
            len(inventory) == marker["payload_objects"] == pin.extended_count * 2 + 5
            and sum(x["bytes"] for x in inventory.values()) == marker["payload_bytes"]
            and all(key.startswith(prefix) for key in inventory),
            "DENY_GOLD_MARKER",
        )
        inventory = {key.removeprefix(prefix): x for key, x in inventory.items()}
        snapshot = _object(_read(root, "SNAPSHOT_MANIFEST.json", pin.snapshot_manifest_sha256))
        _expect(
            snapshot["version"] == pin.version
            and snapshot["official_snapshot"] is True
            and snapshot["status"] == "FROZEN_APPROVED_INTERNAL"
            and snapshot["source_count"] == pin.extended_count
            and snapshot["source_manifest"] == "SourceManifest.jsonl"
            and snapshot["source_approval_bindings"] == "SOURCE_APPROVAL_BINDINGS.jsonl"
            and snapshot["public_publication"] == "PENDING_SEPARATE"
        )
        control_pins = {
            "OWNER_APPROVAL_RECORD.json": snapshot["approval_record_sha256"],
            "SourceManifest.jsonl": snapshot["source_manifest_sha256"],
            "SOURCE_APPROVAL_BINDINGS.jsonl": snapshot["source_approval_bindings_sha256"],
        }
        for name, digest in control_pins.items():
            _expect(inventory[f"governance/{name}"]["sha256"] == digest, "DENY_GOLD_MARKER")
        owner = _object(
            _read(root, "OWNER_APPROVAL_RECORD.json", control_pins["OWNER_APPROVAL_RECORD.json"])
        )
        _expect(
            owner["record_type"] == "OWNER_INTERNAL_RESEARCH_APPROVAL"
            and owner["snapshot_version"] == pin.version
            and owner["candidate_sha256"] == snapshot["signed_candidate_sha256"]
            and owner["candidate_version"] == snapshot["signed_candidate_version"]
            and owner["approval"] == "APPROVED_INTERNAL"
            and owner["freeze"] == "AUTHORIZED"
            and owner["public_publication"] == "PENDING_SEPARATE",
            "DENY_OWNER_APPROVAL",
        )
        source = _jsonl(
            _read(root, "SourceManifest.jsonl", control_pins["SourceManifest.jsonl"]), "source_id"
        )
        approvals = _jsonl(
            _read(
                root,
                "SOURCE_APPROVAL_BINDINGS.jsonl",
                control_pins["SOURCE_APPROVAL_BINDINGS.jsonl"],
            ),
            "source_id",
        )
        handoff = _jsonl(
            _read(root, "ELT_SANITIZED_HANDOFF_MAPPING.jsonl", pin.handoff_sha256), "document_id"
        )
        lineage = _object(_read(root, "LINEAGE.json", pin.lineage_sha256))
        _expect(
            lineage["snapshot_version"] == pin.version
            and lineage["signed_payload_sha256"] == owner["candidate_sha256"]
            and lineage["approval_record_sha256"] == control_pins["OWNER_APPROVAL_RECORD.json"]
            and lineage["conditional_ctsv_exception_sources"]
            == pin.extended_count - pin.strict_count
            and lineage["ctsv_dates"] == "UNKNOWN"
            and lineage["ctsv_confirmed_coverage"] is False
        )
        members = _configuration_members(root, snapshot, inventory, pin)
        _expect(set(source) == set(approvals) == set(handoff) == members["EXTENDED_INTERNAL"])
        result: dict[Configuration, dict[str, GoldBinding]] = {cfg: {} for _, cfg in _CONFIGS}
        for doc_id, row in source.items():
            for cfg, binding in _bindings(
                row, approvals[doc_id], handoff[doc_id], members, inventory
            ).items():
                result[cfg][doc_id] = binding
        return {
            config: GoldCatalog(
                pin.version,
                config,
                owner["candidate_sha256"],
                bindings,
                tuple(lineage["snapshot_window"]),
                tuple(lineage["rolling_window"]),
            )
            for config, bindings in result.items()
        }
    except GoldDenied:
        raise
    except (KeyError, ValueError, TypeError, OSError, ValidationError):
        raise GoldDenied("DENY_RELEASE_CONTROLS") from None


def reconstruct_local_gold_marker(
    receipt_bytes: bytes, pin: GoldReleasePin = HISTORICAL_V1
) -> bytes:
    """Recreate exact marker bytes from the prior verified readback receipts.

    The caller still verifies this result against the independently pinned marker SHA-256.
    """
    receipt = _object(receipt_bytes)
    rows = sorted(receipt["objects"], key=lambda x: x["key"])
    binding = [{k: row[k] for k in ("key", "generation", "sha256", "bytes")} for row in rows]
    marker = {
        "version": pin.version,
        "tier": "GOLD",
        "status": "DATA_SYNC_VERIFIED",
        "documents": pin.extended_count,
        "strict_shared": pin.strict_count,
        "extended_only": pin.extended_count - pin.strict_count,
        "payload_objects": len(binding),
        "payload_bytes": sum(x["bytes"] for x in rows),
        "snapshot_checksums_sha256": pin.snapshot_checksums_sha256,
        "publication": "PENDING_SEPARATE",
        "objects": binding,
    }
    data = (json.dumps(marker, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _expect(
        sha256_hex(data) == pin.marker_sha256
        and receipt["marker"]["generation"] == pin.marker_generation
        and receipt["marker"]["readback_verified"] is True
        and not receipt["failures"]
        and all(row["readback_verified"] is True for row in rows),
        "DENY_GOLD_MARKER",
    )
    return data
