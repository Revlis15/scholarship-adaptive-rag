"""Local gate report over the real corpus in dataset/ (never run in CI, writes only below dataset/).

Run: uv run python scripts/corpus_gate_report.py dataset

Writes audit/gate_c_qa.json, audit/gate_c_findings.json, derived/preview_chunks.jsonl (a
measurement, not an index), derived/decision_metadata.json and derived/candidate_manifest.json.
Admission stays deny-all: no chunk set or index build is created here.
"""

from __future__ import annotations

import collections
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

from sarag.adapters.parsers.pdf_hybrid import DECISION_METADATA_CODE, read_decision_fields
from sarag.app.corpus import (
    CHUNK_CONFIG,
    DECISION_METADATA_SOURCES,
    candidate_manifest,
    load_corpus,
    preview_rows,
)
from sarag.domain.index.release import verify_release
from sarag.domain.knowledge.models import ADJUDICABLE_CRITICAL_FINDINGS, Severity


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def _category(result) -> str:  # type: ignore[no-untyped-def]
    critical = {f.code for f in result.qa.findings if f.severity is Severity.CRITICAL}
    if result.indexable:
        return "PASS"
    if critical - ADJUDICABLE_CRITICAL_FINDINGS:
        return "HOLD_STRUCTURE_DECLARATION_OR_REEXTRACTION"
    if critical:
        return "HOLD_HUMAN_ADJUDICATION"
    return "HOLD_WARN_REVIEW"


def main(dataset: Path) -> int:
    started = time.time()
    corpus = load_corpus(dataset)
    report, findings, rows, results = {}, [], [], {}
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        results[entry.source_id] = result
        report[entry.source_id] = {
            "state": result.run.extraction_state.value,
            "qa": result.qa.status,
            "indexable": result.indexable,
            "category": _category(result),
            "codes": dict(collections.Counter(f.code for f in result.qa.findings)),
            "parser_run_id": result.run.parser_run_id,
        }
        findings += [
            {
                "source_id": entry.source_id,
                "code": f.code,
                "severity": f.severity.value,
                "message": f.message,
                "locator": f.locator.model_dump(mode="json") if f.locator else None,
            }
            for f in result.qa.findings
        ]
        units = preview_rows(result, entry.source_id, CHUNK_CONFIG.max_chars)
        rows += units
        unit_tokens = collections.Counter(
            _tokens(" ".join(f"{u['text']} {u['header_context'] or ''}" for u in units))
        )
        block_tokens = collections.Counter(
            _tokens(" ".join(b.text for b in result.document.blocks))
        )
        lost = sum((block_tokens - unit_tokens).values())
        report[entry.source_id]["block_tokens_lost_in_units"] = lost

    audit, derived = dataset / "audit", dataset / "derived"
    audit.mkdir(exist_ok=True)
    derived.mkdir(exist_ok=True)
    (audit / "gate_c_qa.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    (audit / "gate_c_findings.json").write_text(
        json.dumps(findings, ensure_ascii=False, indent=0), "utf-8"
    )
    (derived / "preview_chunks.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), "utf-8"
    )

    metadata = {}
    for entry in corpus.entries:
        if entry.source_id not in DECISION_METADATA_SOURCES:
            continue
        path = dataset / corpus.registry.get_artifact(
            corpus.registry.get_variant(entry.source_id, entry.variant_id).artifact_id
        ).immutable_ref.removeprefix("fixture://")
        fields = read_decision_fields(path.read_bytes())
        metadata[entry.source_id] = (
            None
            if fields is None
            else {
                "decision_number": fields.decision_number,
                "decision_date": fields.decision_date,
                "document_type": fields.document_type,
                "page": fields.locator.page,
                "bbox": fields.locator.bbox.model_dump(mode="json"),
                "extraction_engine": "pypdfium2 FPDFPage_Flatten (signature overlay in memory)",
                "provenance": DECISION_METADATA_CODE,
                "text_or_image": "VECTOR_TEXT_IN_SIGNATURE_APPEARANCE",
            }
        )
    (derived / "decision_metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=1), "utf-8"
    )

    manifest, release = candidate_manifest(
        corpus, results, build_config_hash=CHUNK_CONFIG.config_hash
    )
    verdict = verify_release(release, [], [])
    (derived / "candidate_manifest.json").write_text(
        json.dumps(
            {
                "purpose": "DIAGNOSTIC_ONLY_NOT_A_RELEASE (D676)",
                "release_id": release.release_id,
                "release": release.model_dump(mode="json"),
                "verdict": verdict.model_dump(mode="json"),
                "signatures": [],
                "manifest": manifest.model_dump(mode="json"),
            },
            ensure_ascii=False,
            indent=1,
        ),
        "utf-8",
    )

    categories = collections.Counter(v["category"] for v in report.values())
    codes: collections.Counter[str] = collections.Counter()
    for v in report.values():
        codes.update(v["codes"])
    sizes = collections.Counter(len(r["text"]) > CHUNK_CONFIG.max_chars for r in rows)
    print(f"seconds {time.time() - started:.1f}")
    print("qa", dict(collections.Counter(v["qa"] for v in report.values())))
    print("indexable", sum(v["indexable"] for v in report.values()))
    print("category", dict(categories))
    print("codes", dict(codes))
    print("refused review entries", corpus.review.refused)
    print(
        "block tokens lost in units",
        {
            k: v["block_tokens_lost_in_units"]
            for k, v in report.items()
            if v["block_tokens_lost_in_units"]
        },
    )
    print("preview units", len(rows), "over limit", sizes[True])
    print("metadata", json.dumps(metadata, ensure_ascii=False))
    print("release", release.release_id, verdict.status.value, "entries", len(manifest.sources))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
