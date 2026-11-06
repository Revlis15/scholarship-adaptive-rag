"""ADR-003: SourceId r3.3, hybrid PDF and structured HTML adapters, corpus loader, hygiene.

Synthetic bytes only: real corpus and Gold never enter tests or CI.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import zipfile
from pathlib import Path
from types import ModuleType

import pytest
from pydantic import TypeAdapter, ValidationError
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from sarag.adapters.parsers.html import HtmlParserAdapter
from sarag.adapters.parsers.html_tables import StructuredHtmlParserAdapter
from sarag.adapters.parsers.pdf import PdfParserAdapter
from sarag.adapters.parsers.pdf_hybrid import HybridPdfParserAdapter
from sarag.app.corpus import GOLD_ZIP, CorpusIntegrityError, load_corpus, preview_rows
from sarag.contracts.ids import SourceId
from sarag.domain.knowledge.models import BlockKind
from sarag.domain.knowledge.ports import Extraction

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "fixtures" / "synthetic"


@pytest.mark.parametrize("good", ["SRC056", "DOC-001", "HUST-042", "V21-004"])
def test_source_id_r3_3_accepts(good: str) -> None:
    assert TypeAdapter(SourceId).validate_python(good) == good


@pytest.mark.parametrize(
    "bad", ["DOC-1", "doc-001", "DOC001", "V22-001", "HUST-0421", "SRC-001", "SRC56", "DOC-001 "]
)
def test_source_id_r3_3_rejects(bad: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(SourceId).validate_python(bad)


def _pdf(draw: object) -> bytes:
    buffer = io.BytesIO()
    page = canvas.Canvas(buffer, pagesize=A4)
    draw(page)  # type: ignore[operator]
    page.showPage()
    page.save()
    return buffer.getvalue()


def _text(extraction: Extraction) -> str:
    return " ".join(b.text for b in extraction.blocks)


def test_hybrid_keeps_two_column_reading_order() -> None:
    def draw(c: canvas.Canvas) -> None:
        c.drawString(50, 700, "Left column first")
        c.drawString(50, 686, "left column second")
        c.drawString(320, 700, "Right column first")
        c.drawString(320, 686, "right column second")

    text = _text(HybridPdfParserAdapter().extract(_pdf(draw), capture_ref="t"))
    assert text.index("left column second") < text.index("Right column first")


def _grid(c: canvas.Canvas, xs: list[int], ys: list[int]) -> None:
    for x in xs:
        c.line(x, ys[0], x, ys[-1])
    for y in ys:
        c.line(xs[0], y, xs[-1], y)


def test_hybrid_table_cell_keeps_glyph_touching_the_edge() -> None:
    def draw(c: canvas.Canvas) -> None:
        _grid(c, [100, 200, 300], [700, 720, 740])
        c.drawString(110, 725, "Head A")
        c.drawString(210, 725, "Head B")
        c.drawString(99, 705, "Xvalue")  # the first glyph straddles the left table edge
        c.drawString(210, 705, "second")

    extraction = HybridPdfParserAdapter().extract(_pdf(draw), capture_ref="t")
    tables = [b for b in extraction.blocks if b.kind is BlockKind.TABLE]
    assert len(tables) == 1 and "Xvalue" in tables[0].text
    assert _text(extraction).count("Xvalue") == 1  # never duplicated into the body text


def test_hybrid_one_column_box_stays_body_text() -> None:
    def draw(c: canvas.Canvas) -> None:
        _grid(c, [100, 400], [700, 720, 740])
        c.drawString(110, 725, "Boxed line one")
        c.drawString(110, 705, "Boxed line two")

    extraction = HybridPdfParserAdapter().extract(_pdf(draw), capture_ref="t")
    assert not [b for b in extraction.blocks if b.kind is BlockKind.TABLE]
    assert "Boxed line one" in _text(extraction) and "Boxed line two" in _text(extraction)


def test_hybrid_off_page_geometry_is_clipped_and_reported() -> None:
    width = A4[0]

    def draw(c: canvas.Canvas) -> None:
        _grid(c, [400, 500, int(width) + 100], [700, 720, 740])
        c.drawString(410, 725, "Head")
        c.drawString(510, 725, "Other")
        c.drawString(410, 705, "kept")
        c.drawString(int(width) + 50, 705, "gone")

    extraction = HybridPdfParserAdapter().extract(_pdf(draw), capture_ref="t")
    for block in extraction.blocks:
        assert block.locator.bbox.x1 <= width + 0.01  # type: ignore[union-attr]
    assert "kept" in _text(extraction)
    assert "TEXT_OUTSIDE_PAGE" in {f.code for f in extraction.findings}


@pytest.mark.parametrize(
    "fixture", ["r3_unruled_table.pdf", "t06_table_ok.pdf", "t06_table_missing_note.pdf"]
)
def test_hybrid_never_loses_a_finding_of_the_old_adapter(fixture: str) -> None:
    """The R3 detector and table QA inputs stay on pdfplumber, whatever the text engine."""
    data = next(FIXTURES.rglob(fixture)).read_bytes()
    old = PdfParserAdapter().extract(data, capture_ref="t")
    new = HybridPdfParserAdapter().extract(data, capture_ref="t")
    assert {f.code for f in old.findings} <= {f.code for f in new.findings}
    assert sum(b.kind is BlockKind.TABLE for b in old.blocks) == sum(
        b.kind is BlockKind.TABLE for b in new.blocks
    )


def _html(body: str) -> bytes:
    return f"<!doctype html><html><body>{body}</body></html>".encode()


def test_old_html_adapter_still_refuses_tables() -> None:
    result = HtmlParserAdapter().extract(
        _html("<table><tr><td>a</td></tr></table>"), capture_ref="t"
    )
    assert [f.code for f in result.findings] == ["HTML_TABLE_UNSUPPORTED"]


def test_html_th_table_has_lineage_and_no_inference_warning() -> None:
    body = (
        "<table><tr><th>K</th><th>A</th><th>B</th></tr>"
        "<tr><td>r</td><td>1</td><td>2</td></tr></table>"
    )
    result = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t")
    assert result.findings == []
    table = result.blocks[0].table_context
    assert table is not None and table.grid_dimensions.rows == 2
    cell = next(c for c in table.cells if c.text == "2")
    assert [h.text for h in cell.col_header_refs] == ["B"]
    assert [h.text for h in cell.row_header_refs] == ["r"]


def test_html_inferred_header_is_reported_as_warn() -> None:
    body = (
        "<table><tr><td>K</td><td>A</td><td>B</td></tr>"
        "<tr><td>r</td><td>1</td><td>2</td></tr></table>"
    )
    result = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t")
    assert [(f.code, f.severity.value) for f in result.findings] == [
        ("HTML_TABLE_HEADER_INFERRED", "WARN")
    ]


def test_html_rowspan_fills_the_grid() -> None:
    body = (
        "<table><tr><th>K</th><th>A</th><th>B</th></tr>"
        "<tr><td rowspan='2'>r</td><td>1</td><td>2</td></tr><tr><td>3</td><td>4</td></tr></table>"
    )
    table = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t").blocks[0]
    context = table.table_context
    assert context is not None
    assert next(c for c in context.cells if c.text == "3").col_index == 1
    assert context.merged_ranges and context.merged_ranges[0].last_row == 2


def test_html_headerless_two_columns_become_key_value_paragraphs() -> None:
    body = (
        "<table><tr><td>Start</td><td>1 Sept</td></tr><tr><td>End</td><td>2 Oct</td></tr></table>"
    )
    result = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t")
    assert [(b.kind, b.text) for b in result.blocks] == [
        (BlockKind.PARAGRAPH, "Start | 1 Sept"),
        (BlockKind.PARAGRAPH, "End | 2 Oct"),
    ]


def test_html_injected_cell_is_removed_and_reported() -> None:
    body = (
        "<table><tr><th>A</th><th>B</th><th>C</th></tr><tr><td>x</td><td>y</td>"
        "<td src='chrome-extension://bad'>evil</td></tr></table>"
    )
    result = StructuredHtmlParserAdapter().extract(_html(body), capture_ref="t")
    assert "evil" not in _text(result)
    assert "INJECTED_CONTENT_REMOVED" in {f.code for f in result.findings}


def test_html_blank_list_dropped_but_unreadable_list_kept() -> None:
    blank = StructuredHtmlParserAdapter().extract(_html("<ul> </ul><p>x</p>"), capture_ref="t")
    assert [b.kind for b in blank.blocks] == [BlockKind.PARAGRAPH]
    nested = StructuredHtmlParserAdapter().extract(
        _html("<ul><ul><li>inner item</li></ul><div>text outside li</div></ul>"), capture_ref="t"
    )
    assert "inner item" in _text(nested) and "text outside li" in _text(nested)
    assert not [b for b in nested.blocks if b.kind is BlockKind.LIST and not b.text]


def _dataset(tmp_path: Path) -> Path:
    data = _html("<h1>T</h1><p>synthetic</p>")
    digest = hashlib.sha256(data).hexdigest()
    (tmp_path / "sources").mkdir()
    (tmp_path / "sources" / "DOC-001__x.html").write_bytes(data)
    (tmp_path / "derived").mkdir()
    (tmp_path / "derived" / "source_metadata.json").write_text(
        json.dumps(
            {
                "DOC-001": {
                    "sha256": digest,
                    "issuer": "SYNTHETIC",
                    "original_url": "https://example.invalid/x",
                    "program_id": "P",
                    "cycle": "C",
                }
            }
        ),
        "utf-8",
    )
    (tmp_path / "DATASET_VERSION.json").write_text(
        json.dumps(
            {
                "sources": [
                    {
                        "source_id": "DOC-001",
                        "sha256": digest,
                        "local_path": "sources/DOC-001__x.html",
                    }
                ]
            }
        ),
        "utf-8",
    )
    (tmp_path / GOLD_ZIP).parent.mkdir(parents=True)
    with zipfile.ZipFile(tmp_path / GOLD_ZIP, "w") as package:
        package.writestr(
            "corpus_manifest60.jsonl",
            json.dumps({"source_id": "DOC-001", "sha256": digest, "mime": "text/html"}),
        )
    return tmp_path


def test_corpus_loader_ingests_and_preview_is_labelled(tmp_path: Path) -> None:
    corpus = load_corpus(_dataset(tmp_path))
    result = corpus.ingest(corpus.entries[0])
    assert result.indexable
    rows = preview_rows(result, "DOC-001", 1200)
    assert rows and all(r["chunk_id"].startswith("PREVIEW-") for r in rows)


def test_corpus_loader_stops_on_changed_bytes(tmp_path: Path) -> None:
    dataset = _dataset(tmp_path)
    (dataset / "sources" / "DOC-001__x.html").write_bytes(_html("<p>tampered</p>"))
    with pytest.raises(CorpusIntegrityError):
        load_corpus(dataset)


def _hygiene() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "hygiene", ROOT / "scripts" / "check_repo_hygiene.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "path",
    [
        "dataset/DATASET_VERSION.json",
        "Dataset/sources/x.txt",
        "docs/HUST-042_page.txt",
        "notes/page.html",
        "src/sarag/V21-004.md",
    ],
)
def test_hygiene_blocks_real_data_paths(path: str) -> None:
    assert _hygiene().real_data_problem(path) is not None


@pytest.mark.parametrize(
    "path",
    ["fixtures/synthetic/html/t32_lists_complete.html", "docs/decisions/ADR-003.md", "src/a.py"],
)
def test_hygiene_allows_repo_paths(path: str) -> None:
    assert _hygiene().real_data_problem(path) is None


def test_dataset_is_ignored_by_git_and_docker() -> None:
    assert "/dataset/" in (ROOT / ".gitignore").read_text("utf-8").splitlines()
    assert "dataset" in (ROOT / ".dockerignore").read_text("utf-8").splitlines()
