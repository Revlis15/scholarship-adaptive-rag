"""Phase 10A verification. Reads only the pinned Gold JSON and release controls."""

from __future__ import annotations

import argparse
import json
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

from sarag.adapters.gold import (
    NAMESPACES,
    GoldDocument,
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

SYNTHETIC_PIN = "b6ed1f25ed30d6bc80222c46e8b59e736e2bd94c406ef5f9bd8612ed33f06b20"


def need(condition: bool, detail: str) -> None:
    if not condition:
        raise RuntimeError(detail)


def check_synthetic(suite: Path, snapshot: Path) -> dict[str, Any]:
    data = read_confined(snapshot, "ELT_SYNTHETIC_ACCEPTANCE_CASES.jsonl")
    need(sha256_hex(data) == SYNTHETIC_PIN, "Synthetic acceptance definition changed")
    fixture = Path(__file__).resolve().parents[1] / "fixtures/synthetic/gold_adapter_cases.jsonl"
    need(fixture.read_bytes() == data, "Executed test fixture differs from the checkpoint")
    expected = {json.loads(line)["test_id"] for line in data.splitlines()}
    testcases = list(ET.parse(suite).iter("testcase"))
    passed = [case.attrib["name"] for case in testcases if not len(case)]
    need(
        len(expected) == 11
        and all(f"test_snapshot_synthetic_case[{id}]" in passed for id in expected),
        "Synthetic acceptance cases must pass before dataset verification",
    )
    need(len(passed) == len(testcases), "A regression failed or skipped")
    return {
        "acceptance_cases_passed": len(expected),
        "regressions_passed": len(passed) - len(expected),
        "tests_total": len(passed),
        "acceptance_cases": sorted(expected),
        "pytest_cases": sorted(passed),
        "junit_sha256": sha256_hex(suite.read_bytes()),
    }


def audit_citations(doc: GoldDocument, source: bytes) -> dict[str, Any]:
    data = json.loads(source)
    raw_blocks = data["blocks"]
    actual_blocks = doc.payload.model_dump(mode="json", exclude_unset=True)["blocks"]
    parts = doc.segments()
    need(
        canonical_json(data)
        == canonical_json(doc.payload.model_dump(mode="json", exclude_unset=True)),
        f"{doc.document_id}: payload round-trip mismatch",
    )
    need(len(raw_blocks) == len(actual_blocks) == len(parts), f"{doc.document_id}: block mismatch")
    counts: Counter[str] = Counter()
    for before, actual, part in zip(raw_blocks, actual_blocks, parts, strict=True):
        wire = json.loads(canonical_json(part.locator))
        expected = {
            "kind": "gold_sanitized",
            **{key: value for key, value in before.items() if key not in ("kind", "text")},
        }
        need(
            wire == expected and part.text == before["text"] and part.kind == before["kind"],
            f"{doc.document_id}: citation envelope changed",
        )
        counts["blocks"] += 1
        counts["cells"] += len(actual.get("cells", []))
        counts["footnote_blocks"] += before["kind"] == "footnote"
        for node in (before, *before.get("cells", [])):
            locator = node["locator"]
            if isinstance(locator, str):
                counts["string_locators"] += 1
                counts["xpath_locators"] += locator.startswith("/")
                counts["pdf_string_locators"] += locator.startswith("physical page ")
                continue
            counts["object_locators"] += 1
            counts["page_local_table_ids"] += isinstance(locator.get("table"), str)
            counts["null_bbox_locators"] += locator["bbox"] is None
            counts["pdf_point_locators"] += locator.get("unit") == "pdf_points"
            counts["poster_pixel_locators"] += locator.get("unit") == "native_image_pixels"
    return {
        "source_id": doc.document_id,
        "sanitized_sha256": doc.binding.sha256,
        "source_profile": data["profile"],
        "pub_date_status": doc.binding.publisher_date_status,
        "extended_only": doc.binding.conditional_ctsv_scope,
        "scope_status": doc.binding.scope_status,
        "handoff_scope_status": doc.binding.handoff_scope_status,
        "null_programme_cycles": sum(cycle.cycle is None for cycle in doc.binding.programme_cycles),
        "round_trip": "PASS",
        **dict(counts),
    }


def verify_corpus(
    snapshot: Path, receipt: Path, output: Path
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pin = HISTORICAL_V1
    marker = reconstruct_local_gold_marker(receipt.read_bytes())
    catalogs = load_gold_catalogs(snapshot, marker, pin.marker_generation)
    extended, strict = catalogs["EXTENDED_INTERNAL"], catalogs["STRICT_VERIFIED"]
    need(
        sha256_hex(read_confined(snapshot, "SHA256SUMS.txt")) == pin.snapshot_checksums_sha256,
        "Frozen checksum inventory changed",
    )
    stage = output / f".adapter-stores-{uuid4().hex}"
    stage.mkdir()
    sources: dict[str, bytes] = {}
    qa = []
    try:
        for doc_id, binding in extended.bindings.items():
            data = read_confined(snapshot, f"research_corpus/documents/{doc_id}.json")
            need(sha256_hex(data) == binding.sha256, f"{doc_id}: approved digest mismatch")
            sources[doc_id] = data
        for configuration, catalog in catalogs.items():
            root = stage / NAMESPACES[configuration]
            root.mkdir()
            for doc_id in catalog.bindings:
                (root / f"{doc_id}.json").write_bytes(sources[doc_id])
            need(
                {path.name for path in root.iterdir()} == {f"{id}.json" for id in catalog.bindings},
                f"{configuration}: invalid mounted membership",
            )
            loader = GoldLoader(catalog, LocalGoldInputStore(root, configuration))
            for doc_id in catalog.bindings:
                imported = loader.load(catalog.request(doc_id))
                need(
                    imported.configuration == configuration
                    and imported.snapshot_window == ("2026-01-01", "2026-11-16")
                    and imported.rolling_window == ("2026-01-01", None),
                    f"{doc_id}: imported release context changed",
                )
                audited = audit_citations(imported, sources[doc_id])
                if configuration == "EXTENDED_INTERNAL":
                    qa.append(audited)
        conditional = set(extended.bindings) - set(strict.bindings)
        need(
            len(conditional) == 15
            and all(
                extended.bindings[id].conditional_ctsv_scope
                and extended.bindings[id].publisher_date_status == "UNKNOWN"
                and extended.bindings[id].published_at is None
                for id in conditional
            ),
            "CTSV exception differs from the frozen release",
        )
    finally:
        need(
            stage.resolve().parent == output and stage.name.startswith(".adapter-stores-"),
            "Unexpected adapter scratch directory",
        )
        shutil.rmtree(stage)
    totals = {
        "documents": len(qa),
        "strict": len(strict.bindings),
        "extended": len(extended.bindings),
        "cts_inferred_extended_only": len(conditional),
    }
    for key in (
        "blocks",
        "cells",
        "string_locators",
        "object_locators",
        "page_local_table_ids",
        "null_programme_cycles",
        "xpath_locators",
        "pdf_string_locators",
        "null_bbox_locators",
        "pdf_point_locators",
        "poster_pixel_locators",
        "footnote_blocks",
    ):
        totals[key] = sum(row.get(key, 0) for row in qa)
    need(
        (totals["documents"], totals["blocks"], totals["cells"]) == (105, 4811, 1661),
        "Frozen structure counts changed",
    )
    need(
        all(
            totals[k]
            for k in (
                "xpath_locators",
                "null_bbox_locators",
                "poster_pixel_locators",
                "footnote_blocks",
            )
        ),
        "A required locator family is absent",
    )
    return qa, {
        "snapshot": pin.version,
        "gold_marker_generation": pin.marker_generation,
        "gold_marker_sha256": pin.marker_sha256,
        "membership_and_round_trip": "PASS",
        **totals,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("snapshot", "gold-receipts", "junit", "output"):
        parser.add_argument("--" + field, required=True, type=Path)
    args = parser.parse_args()
    snapshot, output = args.snapshot.resolve(strict=True), args.output.resolve(strict=True)
    need(
        not output.is_relative_to(snapshot), "Output directory must be outside the frozen snapshot"
    )
    synthetic = check_synthetic(args.junit, snapshot)
    qa, validation = verify_corpus(snapshot, args.gold_receipts, output)
    results = {
        "statuses": [
            "GOLD_ADAPTER_IMPLEMENTED",
            "SYNTHETIC_ACCEPTANCE_TESTS_PASSED",
            "FROZEN_CORPUS_ADAPTER_VALIDATED",
            "READY_FOR_LOCAL_ELT_PILOT",
        ],
        "synthetic": synthetic,
        "official": validation,
        "local_elt_executed": False,
        "public_publication": "PENDING_SEPARATE",
        "evaluation_payloads_read": False,
    }
    (output / "GOLD_ADAPTER_LOCATOR_QA.jsonl").write_bytes(
        b"".join(canonical_json(row) + b"\n" for row in qa)
    )
    (output / "GOLD_ADAPTER_TEST_RESULTS.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    main()
