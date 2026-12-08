"""Opt-in local Gold ELT. Persists and verifies parsed segments, then stops."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from sarag.adapters.gold import (
    GOLD_MIME,
    NAMESPACES,
    Configuration,
    GoldBinding,
    GoldCatalog,
    GoldDenied,
    GoldDocument,
    GoldInput,
    GoldLoader,
    LocalGoldInputStore,
    read_confined,
)
from sarag.adapters.gold_release import (
    HISTORICAL_V1,
    load_gold_catalogs,
    reconstruct_local_gold_marker,
)
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import (
    SCHEMA,
    AdmissionDenied,
    AllowlistPayload,
    RunBinding,
    trusted_keys,
    verify_allowlist,
)

_LOCAL_PURPOSE = "local-research"
_SAMPLE_SHARED = (
    "DOC-005",
    "DOC-015",
    "DOC-026",
    "H26-A-02D3A0BB1BF6",
    "H26-X-9F7206DFEF09",
    "HUC-008",
    "HUST-003",
)
_SAMPLE_EXTENDED_ONLY = ("V22J-266",)
_FULL_COUNTS = {"STRICT_VERIFIED": (4384, 1631), "EXTENDED_INTERNAL": (4811, 1661)}
_EXTENDED_LOCATORS = {
    "xpath_locators": 2176,
    "page_local_table_ids": 211,
    "pdf_point_locators": 1776,
    "poster_pixel_locators": 6,
    "footnote_blocks": 1,
    "null_bbox_locators": 157,
    "null_programme_cycles": 37,
}


def _allowlist_id(catalog: GoldCatalog) -> str:
    return f"{_LOCAL_PURPOSE}-{catalog.elt_corpus_label}"


def _segment_run_binding(catalog: GoldCatalog) -> RunBinding:
    """Bind this pilot to the reviewed catalog and to a segment-only consumer."""
    namespace = NAMESPACES[catalog.configuration]
    manifest = {
        "snapshot": catalog.snapshot_version,
        "configuration": catalog.configuration,
        "approval_digest": catalog.approval_digest,
        "documents": [
            binding.model_dump(mode="json") for _, binding in sorted(catalog.bindings.items())
        ],
    }
    profile = {
        "consumer": "gold-local-segments-v1",
        "namespace": namespace,
        "parsers": sorted({binding.elt_parser_key for binding in catalog.bindings.values()}),
    }
    return RunBinding(
        manifest_key=f"{namespace}/segment-pilot-control.json",
        manifest_sha256=sha256_hex(canonical_json(manifest)),
        pipeline_config_hash=sha256_hex(canonical_json(profile)),
        index_id=f"local-segments-only-{namespace}",
    )


def propose_allowlist(
    catalog: GoldCatalog, *, approval_epoch: int, issued_at: datetime, expires_at: datetime
) -> AllowlistPayload:
    """Build the exact unsigned Phase 9C payload for owner signing."""
    bindings = [catalog.authorize(catalog.request(id)) for id in sorted(catalog.bindings)]
    parser_keys = {binding.elt_parser_key for binding in bindings}
    if len(parser_keys) != 1 or expires_at <= issued_at:
        raise GoldDenied("DENY_APPROVAL_BINDING")
    return AllowlistPayload.model_validate(
        {
            "schema": SCHEMA,
            "allowlist_id": _allowlist_id(catalog),
            "corpus_label": catalog.elt_corpus_label,
            "corpus_class": "research",
            "namespace": NAMESPACES[catalog.configuration] + "/",
            "approval_epoch": approval_epoch,
            "issued_at": issued_at,
            "expires_at": expires_at,
            "binding": _segment_run_binding(catalog),
            "parsers": {GOLD_MIME: parser_keys.pop()},
            "entries": [
                {
                    "document_id": binding.document_id,
                    "input_ref": binding.input_ref,
                    "sha256": binding.sha256,
                    "mime": binding.mime,
                    "edition": binding.edition,
                    "admission": "ADMITTED",
                    "privacy": "APPROVED",
                }
                for binding in bindings
            ],
        }
    )


@dataclass(frozen=True)
class PilotRuntime:
    signed_allowlist: bytes
    trusted_keys: Mapping[str, Ed25519PublicKey]
    min_epoch: int

    def authorize(self, catalog: GoldCatalog, ids: Sequence[str]) -> list[GoldBinding]:
        """Check the entire requested batch before opening any document or cache."""
        if not self.signed_allowlist:
            raise GoldDenied("DENY_SIGNATURE")
        if self.min_epoch < 1:
            raise GoldDenied("DENY_REVOKED")
        if not ids or len(ids) != len(set(ids)):
            raise GoldDenied("DENY_CONFIG")
        try:
            verified = verify_allowlist(
                self.signed_allowlist,
                self.trusted_keys,
                corpus_label=catalog.elt_corpus_label,
                min_epoch=self.min_epoch,
            )
            if verified.payload.allowlist_id != _allowlist_id(catalog):
                raise GoldDenied("DENY_PURPOSE")
            if verified.payload.namespace != NAMESPACES[catalog.configuration] + "/":
                raise GoldDenied("DENY_NAMESPACE")
            if {entry.document_id for entry in verified.payload.entries} != set(catalog.bindings):
                raise GoldDenied("DENY_CONFIG")
            # The signed payload represents the whole configuration even when running a sample.
            bindings = {}
            for id in catalog.bindings:
                binding = catalog.authorize(catalog.request(id))
                verified.check(
                    document_id=id,
                    input_ref=binding.input_ref,
                    sha256=binding.sha256,
                    mime=binding.mime,
                    edition=binding.edition,
                    admission="ADMITTED",
                    parser=binding.elt_parser_key,
                )
                bindings[id] = binding
            if verified.payload.corpus_class != "research" or verified.payload.remote_embedding:
                raise GoldDenied("DENY_PURPOSE")
            run = _segment_run_binding(catalog)
            verified.check_run(corpus_label=catalog.elt_corpus_label, **run.model_dump())
            return [bindings[id] for id in ids]
        except AdmissionDenied as denied:
            raise GoldDenied(denied.code) from None
        except KeyError:
            raise GoldDenied("DENY_CONFIG") from None


class _BatchCache:
    """Ephemeral parse cache for one explicitly selected configuration."""

    def __init__(self) -> None:
        self._values: dict[str, bytes] = {}

    def get(self, key: str) -> bytes | None:
        return self._values.get(key)

    def put(self, key: str, value: bytes) -> None:
        self._values[key] = value


def _record(document: GoldDocument) -> dict[str, Any]:
    return {
        "source": document.binding.model_dump(mode="json"),
        "snapshot_version": document.snapshot_version,
        "configuration": document.configuration,
        "approval_digest": document.approval_digest,
        "snapshot_window": document.snapshot_window,
        "rolling_window": document.rolling_window,
        "title": document.payload.title,
        "source_profile": document.payload.profile,
        "segments": [
            {
                "ordinal": ordinal,
                "kind": segment.kind,
                "text": segment.text,
                "anchor": segment.locator,
            }
            for ordinal, segment in enumerate(document.segments())
        ],
    }


def gold_citation_descriptors(record: dict[str, Any]) -> list[dict[str, Any]]:
    """Consume persisted Gold segments as citation descriptors, without opening a source."""
    result = []
    source = record["source"]
    for segment in record["segments"]:
        envelope = segment["anchor"]
        identity = {
            "document_id": source["document_id"],
            "edition": source["edition"],
            "configuration": record["configuration"],
            "snapshot_version": record["snapshot_version"],
            "sanitized_sha256": source["sha256"],
            "segment_ordinal": segment["ordinal"],
            "block_kind": segment["kind"],
        }
        result.append(
            {
                **identity,
                "anchor": {key: value for key, value in envelope.items() if key != "cells"},
            }
        )
        for ordinal, cell in enumerate(envelope.get("cells") or []):
            result.append(
                {
                    **identity,
                    "cell_ordinal": ordinal,
                    "anchor": {key: value for key, value in cell.items() if key != "text"},
                }
            )
    return result


def _audit(document: GoldDocument, citations: list[dict[str, Any]]) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    expected = []
    for index, block in enumerate(document.payload.blocks):
        data = block.model_dump(mode="json", exclude_unset=True)
        ident = {
            "document_id": document.document_id,
            "edition": document.binding.edition,
            "configuration": document.configuration,
            "snapshot_version": document.snapshot_version,
            "sanitized_sha256": document.binding.sha256,
            "segment_ordinal": index,
            "block_kind": block.kind,
        }
        expected.append(
            {
                **ident,
                "anchor": {
                    "kind": "gold_sanitized",
                    **{k: v for k, v in data.items() if k not in {"kind", "text", "cells"}},
                },
            }
        )
        counts["blocks"] += 1
        counts["footnote_blocks"] += block.kind == "footnote"
        for ordinal, cell in enumerate(data.get("cells") or []):
            expected.append(
                {
                    **ident,
                    "cell_ordinal": ordinal,
                    "anchor": {k: v for k, v in cell.items() if k != "text"},
                }
            )
            counts["cells"] += 1
    if canonical_json(citations) != canonical_json(expected):
        raise GoldDenied("DENY_CITATION_ROUND_TRIP")
    for citation in citations:
        locator = citation["anchor"]["locator"]
        if isinstance(locator, str):
            counts["xpath_locators"] += locator.startswith("/")
        else:
            counts["pdf_point_locators"] += locator.get("unit") == "pdf_points"
            counts["poster_pixel_locators"] += locator.get("unit") == "native_image_pixels"
            counts["page_local_table_ids"] += "cell_ordinal" in citation and isinstance(
                locator.get("table"), str
            )
            counts["null_bbox_locators"] += locator["bbox"] is None
    return {
        "document_id": document.document_id,
        "edition": document.binding.edition,
        "sanitized_sha256": document.binding.sha256,
        "configuration": document.configuration,
        "conditional_ctsv_scope": document.binding.conditional_ctsv_scope,
        "null_programme_cycles": sum(
            cycle.cycle is None for cycle in document.binding.programme_cycles
        ),
        **dict(counts),
        "downstream_locator_round_trip": "PASS",
        "original_source_open_and_ui": "NOT_TESTED",
    }


def _audit_record(document: GoldDocument, record: dict[str, Any]) -> dict[str, Any]:
    if (
        record["source"] != document.binding.model_dump(mode="json")
        or record["approval_digest"] != document.approval_digest
        or record["snapshot_window"] != _window(document.snapshot_window)
        or record["rolling_window"] != _window(document.rolling_window)
    ):
        raise GoldDenied("DENY_METADATA_ROUND_TRIP")
    expected = []
    for block in document.payload.blocks:
        data = block.model_dump(mode="json", exclude_unset=True)
        expected.append(
            {
                **data,
                "kind": block.kind,
            }
        )
    actual = [
        {
            **{k: v for k, v in segment["anchor"].items() if k != "kind"},
            "text": segment["text"],
            "kind": segment["kind"],
        }
        for segment in record["segments"]
    ]
    if canonical_json(actual) != canonical_json(expected):
        raise GoldDenied("DENY_SEGMENT_ROUND_TRIP")
    return _audit(document, gold_citation_descriptors(record))


def _window(value: tuple[str, str | None] | None) -> list[str | None] | None:
    return list(value) if value is not None else None


def _directory(path: Path) -> Path:
    if path != path.resolve(strict=False):
        raise GoldDenied("DENY_NAMESPACE")
    path.mkdir(exist_ok=True)
    if not path.is_dir() or getattr(path.lstat(), "st_file_attributes", 0) & 0x400:
        raise GoldDenied("DENY_NAMESPACE")
    return path


def _write_once(root: Path, name: str, data: bytes) -> bytes:
    """Publish a complete file without overwriting, or verify the existing bytes."""
    path = root / name
    try:
        existing = read_confined(root, name)
    except FileNotFoundError:
        with tempfile.NamedTemporaryFile(dir=root, prefix="pending-", delete=False) as handle:
            temporary = Path(handle.name)
        try:
            with temporary.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            with suppress(FileExistsError):
                os.link(temporary, path)
        finally:
            temporary.unlink()
        existing = read_confined(root, name)
    if existing != data:
        raise GoldDenied("DENY_OUTPUT_CONFLICT")
    return existing


def _run_batch(
    catalog: GoldCatalog,
    runtime: PilotRuntime,
    ids: Sequence[str],
    open_store: Callable[[Sequence[GoldBinding]], GoldInput],
    output_root: Path,
    *,
    phase: str,
    verify_only: bool = False,
    verify_counts: bool = False,
) -> dict[str, Any]:
    """Import a batch through the existing Gold adapter to a local parsed-segment consumer."""
    bindings = runtime.authorize(catalog, ids)
    if phase not in {"a", "b"}:
        raise GoldDenied("DENY_CONFIG")
    if phase == "b" and set(ids) != set(catalog.bindings):
        raise GoldDenied("DENY_CONFIG")
    config_output = _directory(output_root.absolute() / NAMESPACES[catalog.configuration])
    name = f"pilot-{phase}.json"
    prior = None
    if verify_only:
        try:
            prior = read_confined(config_output, name)
        except FileNotFoundError:
            raise GoldDenied("DENY_PILOT_A_REQUIRED") from None
    store = open_store(bindings)
    loader = GoldLoader(catalog, store, _BatchCache())
    documents = [
        loader.load_for_elt(
            binding.document_id,
            signed_allowlist=runtime.signed_allowlist,
            trusted_keys=runtime.trusted_keys,
            min_epoch=runtime.min_epoch,
        )
        for binding in bindings
    ]
    records = [_record(doc) for doc in documents]
    wire = {
        "schema": "scholarlens-gold-local-parsed-pilot-v1",
        "phase": phase,
        "snapshot_version": catalog.snapshot_version,
        "configuration": catalog.configuration,
        "runtime_allowlist_sha256": sha256_hex(runtime.signed_allowlist),
        "documents": records,
    }
    data = canonical_json(wire)
    if prior is not None and prior != data:
        raise GoldDenied("DENY_PILOT_A_RECEIPT")
    # Validate the exact JSON representation that will be read back, then publish or reuse it.
    rows = [
        _audit_record(doc, record)
        for doc, record in zip(documents, json.loads(prior or data)["documents"], strict=True)
    ]
    blocks = sum(row["blocks"] for row in rows)
    cells = sum(row.get("cells", 0) for row in rows)
    if verify_counts and (
        (blocks, cells) != _FULL_COUNTS[catalog.configuration]
        or (
            catalog.configuration == "EXTENDED_INTERNAL"
            and any(
                sum(row.get(metric, 0) for row in rows) != count
                for metric, count in _EXTENDED_LOCATORS.items()
            )
        )
    ):
        raise GoldDenied("DENY_FROZEN_COUNTS")
    if prior is None:
        persisted = _write_once(config_output, name, data)
        rows = [
            _audit_record(doc, record)
            for doc, record in zip(documents, json.loads(persisted)["documents"], strict=True)
        ]
    return {
        "configuration": catalog.configuration,
        "phase": phase,
        "documents": len(rows),
        "parsed_segments": blocks,
        "table_cells": cells,
        "output_sha256": sha256_hex(data),
        "citation_qa": rows,
    }


def run_gold_pilot(
    catalog: GoldCatalog,
    runtime: PilotRuntime,
    sample: Sequence[str],
    open_store: Callable[[Sequence[GoldBinding]], GoldInput],
    output_root: Path,
    *,
    phase: str,
) -> dict[str, Any]:
    """Extend to the full configuration only after verifying the same Pilot A receipt."""
    if phase == "b":
        _run_batch(catalog, runtime, sample, open_store, output_root, phase="a", verify_only=True)
        return _run_batch(
            catalog,
            runtime,
            tuple(sorted(catalog.bindings)),
            open_store,
            output_root,
            phase="b",
            verify_counts=catalog.snapshot_version == HISTORICAL_V1.version,
        )
    return _run_batch(catalog, runtime, sample, open_store, output_root, phase=phase)


def _stage_store(
    snapshot: Path, inputs: Path, catalog: GoldCatalog, bindings: Sequence[GoldBinding]
) -> LocalGoldInputStore:
    root = _directory(inputs / NAMESPACES[catalog.configuration])
    permitted = {
        catalog.authorize(catalog.request(id)).input_ref.split("/")[1] for id in catalog.bindings
    }
    if any(entry.name not in permitted for entry in root.iterdir()):
        raise GoldDenied("DENY_NAMESPACE")
    for binding in bindings:
        name = binding.input_ref.split("/")[1]
        data = read_confined(snapshot, f"research_corpus/documents/{name}")
        if sha256_hex(data) != binding.sha256 or len(data) != binding.bytes:
            raise GoldDenied("DENY_DIGEST")
        _write_once(root, name, data)
    return LocalGoldInputStore(root, catalog.configuration)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("snapshot", "gold-receipts", "workspace", "allowlist"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--configuration", choices=("strict", "extended"), required=True)
    parser.add_argument("--phase", choices=("a", "b"), required=True)
    args = parser.parse_args(argv)
    try:
        # ELT public trust roots stay in the Phase 9C runtime settings. No dotenv or keygen.
        keys = trusted_keys(os.environ.get("SARAG_ELT_TRUSTED_KEYS", ""))
        if not keys:
            raise GoldDenied("DENY_SIGNATURE")
        snapshot = args.snapshot.absolute()
        workspace = args.workspace.absolute()
        signed = args.allowlist.absolute()
        receipts = args.gold_receipts.absolute()
        if any(
            str(path).startswith(("\\\\", "//")) for path in (snapshot, workspace, signed, receipts)
        ):
            raise GoldDenied("DENY_NAMESPACE")
        if (
            receipts.name != "GOLD_SYNC_RECEIPTS.json"
            or signed.resolve().is_relative_to(snapshot.resolve())
            or receipts.resolve().is_relative_to(snapshot.resolve())
        ):
            raise GoldDenied("DENY_NAMESPACE")
        if not signed.is_file():
            raise GoldDenied("DENY_SIGNATURE")
        runtime = PilotRuntime(
            read_confined(signed.parent, signed.name),
            keys,
            int(os.environ.get("SARAG_ELT_MIN_APPROVAL_EPOCH", "1")),
        )
        if (
            workspace.is_relative_to(snapshot)
            or snapshot.is_relative_to(workspace)
            or snapshot != snapshot.resolve(strict=True)
        ):
            raise GoldDenied("DENY_NAMESPACE")
        config: Configuration = (
            "STRICT_VERIFIED" if args.configuration == "strict" else "EXTENDED_INTERNAL"
        )
        marker = reconstruct_local_gold_marker(read_confined(receipts.parent, receipts.name))
        catalog = load_gold_catalogs(snapshot, marker, HISTORICAL_V1.marker_generation)[config]
        sample = _SAMPLE_SHARED + (_SAMPLE_EXTENDED_ONLY if config == "EXTENDED_INTERNAL" else ())
        selected = sample if args.phase == "a" else tuple(sorted(catalog.bindings))
        runtime.authorize(catalog, selected)
        workspace = _directory(workspace)
        outputs = _directory(workspace / "outputs")

        def open_store(bindings: Sequence[GoldBinding]) -> LocalGoldInputStore:
            return _stage_store(snapshot, _directory(workspace / "inputs"), catalog, bindings)

        result = run_gold_pilot(catalog, runtime, sample, open_store, outputs, phase=args.phase)
    except GoldDenied as denied:
        print(json.dumps({"status": "DENIED", "code": denied.code}))
        return 2
    except (OSError, ValueError):
        print(json.dumps({"status": "DENIED", "code": "DENY_LOCAL_CONFIGURATION"}))
        return 2
    print(json.dumps({"status": "PARSED_SEGMENTS_VERIFIED", **result}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
