"""Local corpus check for the padding-column fix. No index/provider or dataset writes.

Expected relation text comes from unchanged Gold in dataset/, never copied into tracked tests.
The before control disables only margin closing in RAM; it is an ablation, not a HEAD parse.
"""

from __future__ import annotations

import collections
import importlib.util
import json
import re
import uuid
import zipfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from sarag.adapters.parsers.pdf_hybrid import COLUMNS_CLOSED_CODE, HybridPdfParserAdapter
from sarag.app.corpus import CHUNK_CONFIG, load_corpus
from sarag.domain.knowledge.models import BlockKind
from sarag.domain.knowledge.pipeline import IngestionResult
from sarag.domain.knowledge.table_structure import table_fingerprint
from sarag.research.exploratory import fixed_size_chunks, structure_chunks

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"
pytestmark = pytest.mark.skipif(not DATASET.exists(), reason="real dataset absent")


@pytest.fixture(scope="module")
def runs() -> dict[str, IngestionResult]:
    results = {}
    for label in ("before_ablation", "after", "repeat"):
        with ExitStack() as stack:
            if label == "before_ablation":
                stack.enter_context(
                    patch("sarag.adapters.parsers.pdf_hybrid.padding_columns", return_value=set())
                )
                stack.enter_context(patch.object(HybridPdfParserAdapter, "parser_version", "3"))
            corpus = load_corpus(DATASET)
            entry = next(e for e in corpus.entries if e.source_id == "DOC-015")
            results[label] = corpus.ingest(entry)
    return results


def _table(result: IngestionResult) -> Any:
    return next(
        b for b in result.document.blocks if b.kind is BlockKind.TABLE and b.locator.page == 3
    )


def _qrels() -> list[dict[str, Any]]:
    with zipfile.ZipFile(DATASET / "gold_rc1/HUST_V21_Gold_RC1_AIdelegated.zip") as package:
        return [
            q
            for q in json.loads(package.read("qrel_evidence_spans96.json"))
            if q["case_id"] in {"HQ-027", "HQ-030"} and q["source_id"] == "DOC-015"
        ]


def _relations() -> list[tuple[str, str]]:
    text = _qrels()[0]["spans"][0]["text"].split("Event Date ", 1)[1]
    pairs = re.findall(r"(.+?) (\d{1,2} [A-Za-z]+ \d{4})(?: |$)", text)[:3]
    assert len(pairs) == 3, "Gold timetable relation fixture is incomplete"
    return pairs


def test_real_before_after_geometry_and_no_duplicate_cell_text(runs: dict[str, Any]) -> None:
    before, after = (_table(runs[label]) for label in ("before_ablation", "after"))
    assert before.table_context.grid_dimensions.model_dump() == {"rows": 7, "cols": 6}
    assert after.table_context.grid_dimensions.model_dump() == {"rows": 7, "cols": 2}
    assert len(after.table_context.cells) == 14
    assert after.locator == before.locator
    assert after.table_geometry.row_edges == before.table_geometry.row_edges
    assert after.table_geometry.col_edges == pytest.approx(
        [before.table_geometry.col_edges[i] for i in (0, 3, 6)]
    )
    for label, date in _relations():
        assert before.text.count(label) == before.text.count(date) == 3
        assert after.text.count(label) == after.text.count(date) == 1
    # Logical cell content is unchanged; only its erroneous slot expansion disappears.
    assert collections.Counter(c.text for c in before.table_context.cells if c.text) == (
        collections.Counter(c.text for c in after.table_context.cells if c.text)
    )
    assert table_fingerprint(before.table_context, 3) != table_fingerprint(after.table_context, 3)


def test_real_cells_keep_event_date_relationship_and_header_lineage(runs: dict[str, Any]) -> None:
    table = _table(runs["after"]).table_context
    assert [[h.text for h in path] for path in table.column_header_paths] == [["Event"], ["Date"]]
    for row, (event, date) in enumerate(_relations(), 1):
        [value] = [c for c in table.cells if c.row_index == row and c.col_index == 1]
        assert value.text == date
        assert value.colspan == value.rowspan == 1
        assert [h.text for h in value.row_header_refs] == [event]
        assert [h.text for h in value.col_header_refs] == ["Date"]


def test_second_table_has_four_columns_not_three_copies_of_its_middle_date(
    runs: dict[str, Any],
) -> None:
    def second(label: str) -> Any:
        return [
            b
            for b in runs[label].document.blocks
            if b.kind is BlockKind.TABLE and b.locator.page == 3
        ][1]

    before, after = second("before_ablation"), second("after")
    assert before.table_context.grid_dimensions.cols == 6
    assert after.table_context.grid_dimensions.model_dump() == {"rows": 2, "cols": 4}
    assert after.locator == before.locator
    for row in (0, 1):
        values = [c.text for c in before.table_context.cells if c.row_index == row and c.text]
        assert len(values) == 4
        assert after.text.splitlines()[row].split(" | ") == values
    assert all(c.colspan == c.rowspan == 1 for c in after.table_context.cells)


@pytest.mark.parametrize("kind", ["fixed", "structure"])
def test_real_chunk_and_qrel_mapping_without_threshold_changes(
    runs: dict[str, Any], kind: str, tmp_path: Path
) -> None:
    result = runs["after"]
    variant, scope = uuid.UUID(int=4), uuid.UUID(int=5)
    chunks = (
        fixed_size_chunks(result.document.blocks, "DOC-015", variant, scope)
        if kind == "fixed"
        else structure_chunks(result.document, "DOC-015", variant, scope, CHUNK_CONFIG.max_chars)
    )
    for event, date in _relations():
        matches = [c for c in chunks if f"{event} | {date}" in c.text]
        assert len(matches) == 1
        assert any(getattr(loc, "page", None) == 3 for loc in matches[0].locators)
    mapper_path = DATASET / "gold_rc1/extracted/map_qrels_v2.py"
    spec = importlib.util.spec_from_file_location("doc015_gold_mapper", mapper_path)
    assert spec is not None and spec.loader is not None
    mapper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mapper)
    export = tmp_path / "chunks.jsonl"
    export.write_text(
        "\n".join(
            json.dumps(dict(chunk_id=c.chunk_id, source_id=c.source_id, text=c.text))
            for c in chunks
        ),
        "utf-8",
    )
    parsed = mapper.load_chunks(export, {"DOC-015": result.run.raw_sha256})
    for qrel in _qrels():
        status, _, coverage = mapper.map_span(qrel["spans"][0]["text"], parsed)
        # The original quote crosses row boundaries: record the real status, do not lower
        # thresholds to turn this extraction fix into a mapping-policy change.
        if kind == "fixed":
            assert status in {mapper.FULL, mapper.SPLIT}
        else:
            assert status == mapper.NOTFOUND
            assert coverage == pytest.approx(16 / 54)
            # The long span is still outside the mapper's five-row window. Each
            # answer-bearing relation is nevertheless fully mapped with the
            # same unchanged algorithm, so token retention alone is not the test.
            for event, date in _relations():
                relation_status, relation_chunks, relation_coverage = mapper.map_span(
                    f"{event} {date}", parsed
                )
                assert relation_status == mapper.FULL and relation_coverage == 1
                assert len(relation_chunks) == 1
        assert coverage <= 1


def test_real_output_is_deterministic_and_source_remains_held(runs: dict[str, Any]) -> None:
    after, repeat = runs["after"], runs["repeat"]
    assert after.run.parser_run_id == repeat.run.parser_run_id
    assert after.run.parser_run_id != runs["before_ablation"].run.parser_run_id
    assert after.document.model_dump(mode="json") == repeat.document.model_dump(mode="json")
    assert after.qa.status == "HOLD" and not after.indexable
    assert any(f.code == COLUMNS_CLOSED_CODE for f in after.qa.findings)
    assert any(f.severity.value == "CRITICAL" for f in after.qa.findings)
