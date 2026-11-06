"""Build human review packets under dataset/review (local only; D665, D666, D667, D669).

Run: uv run python scripts/build_review_packets.py dataset

Every proposal here comes from a heuristic and is labelled so. Reviewer identity and approval
are left blank: only a real person fills them in. Writes nothing that takes effect: the active
files table_declarations.json and qa_adjudications.json are never created by this script.
"""

from __future__ import annotations

import collections
import hashlib
import html
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pdfplumber
import pypdfium2  # type: ignore[import-untyped]
from PIL import Image, ImageDraw

from sarag.adapters.parsers.html import _Node, _TreeBuilder
from sarag.app.corpus import load_corpus
from sarag.domain.knowledge.models import BlockKind, CanonicalBlock
from sarag.domain.knowledge.ports import BlockDraft
from sarag.domain.knowledge.quality import (
    _grid_findings,
    _header_findings,
    _note_findings,
    note_index,
)
from sarag.domain.knowledge.table_structure import (
    LayoutType,
    ReviewStatus,
    table_fingerprint,
    with_header_structure,
)

PRIORITY_UNVERIFIED = ["DOC-006", "DOC-007", "DOC-009", "DOC-022", "V21-003", "V21-005", "V21-019"]
HTML_HEADER_TABLES = ["DOC-018", "HUST-002", "HUST-003", "HUST-004", "HUST-010", "HUST-038"]
TABLE_CODES = {
    "ROW_GROUP_LABEL_MISSING",
    "TABLE_CELL_WITHOUT_HEADER",
    "UNRESOLVED_FOOTNOTE_MARKER",
    "TABLE_GRID_INCONSISTENT",
}
SCALE = 2.0
PAD = 12.0
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
BLANK_REVIEW = {"reviewer_id": None, "reviewed_at": None, "decision": None, "notes": None}
_MARKER = re.compile(r"^(?:\(?[0-9a-zA-Zivx]{1,4}[.)]|[•\-–\uf0b7\uf0a7\uf0d8●▪■o])$")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _render(pdf: pypdfium2.PdfDocument, page_no: int) -> Image.Image:
    page = pdf[page_no - 1]
    try:
        return page.render(scale=SCALE, may_draw_forms=True).to_pil().convert("RGB")
    finally:
        page.close()


def _save_crop(
    pdf: pypdfium2.PdfDocument, page_no: int, box: dict[str, float], target: Path, context: float
) -> str:
    image = _render(pdf, page_no)
    draw = ImageDraw.Draw(image)
    draw.rectangle(
        [box["x0"] * SCALE, box["top"] * SCALE, box["x1"] * SCALE, box["bottom"] * SCALE],
        outline=(220, 0, 0),
        width=3,
    )
    crop = (
        max(0, int((box["x0"] - PAD) * SCALE)),
        max(0, int((box["top"] - context) * SCALE)),
        min(image.width, int((box["x1"] + PAD) * SCALE)),
        min(image.height, int((box["bottom"] + context) * SCALE)),
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    image.crop(crop).save(target)
    return _sha(target.read_bytes())


def _region_lines(page: Any, box: dict[str, float]) -> list[dict[str, Any]]:
    cropped = page.crop(
        (
            max(box["x0"] - 1, 0),
            max(box["top"] - 1, 0),
            min(box["x1"] + 1, page.width),
            min(box["bottom"] + 1, page.height),
        ),
        strict=False,
    )
    return cropped.extract_text_lines()


def classify_region(lines: list[dict[str, Any]], words: list[dict[str, Any]]) -> str:
    """Heuristic only (never decides QA): does the first 'column' look like a list marker?"""
    if not lines:
        return "UNKNOWN"
    markers = 0
    for line in lines:
        first = line["text"].split()
        if first and _MARKER.match(first[0]):
            markers += 1
    return (
        "HANGING_LIST_SUSPECT" if markers >= max(1, round(len(lines) * 0.5)) else "TABLE_OR_OTHER"
    )


def _table_grid_html(block: CanonicalBlock, declaration: dict[str, Any] | None = None) -> str:
    table = block.table_context
    if table is None:
        return f"<pre>{html.escape(block.text)}</pre>"
    rows: dict[int, list[Any]] = collections.defaultdict(list)
    for cell in table.cells:
        rows[cell.row_index].append(cell)
    header_rows = declaration["header_row_count"] if declaration else 0
    body = []
    for r in sorted(rows):
        cells = []
        for cell in sorted(rows[r], key=lambda c: c.col_index):
            tag = "th" if r < header_rows else "td"
            cells.append(
                f'<{tag} rowspan="{cell.rowspan}" colspan="{cell.colspan}">'
                f"{html.escape(cell.text or '')}</{tag}>"
            )
        body.append("<tr>" + "".join(cells) + "</tr>")
    return '<table class="grid">' + "".join(body) + "</table>"


def _page(title: str, intro: str, sections: list[str]) -> str:
    style = (
        "body{font:14px sans-serif;margin:20px;max-width:1500px}"
        "section{border-top:2px solid #444;padding:12px 0}"
        ".side{display:grid;grid-template-columns:1fr 1fr;gap:16px}"
        "img{max-width:100%;border:1px solid #bbb}"
        ".grid{border-collapse:collapse;font-size:12px}"
        ".grid td,.grid th{border:1px solid #888;padding:3px 5px;vertical-align:top}"
        ".grid th{background:#e8eefc}.ai{background:#fff6d6;padding:6px}"
        ".blank{background:#f1f1f1;padding:6px}pre{white-space:pre-wrap}"
    )
    blank = "<p class='ai'>Nội dung đề xuất do AI/heuristic tạo, không phải phê duyệt.</p>"
    return (
        f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title>"
        f"<style>{style}</style></head><body><h1>{html.escape(title)}</h1><p>{intro}</p>{blank}"
        + "".join(sections)
        + "</body></html>"
    )


def _blank_block() -> str:
    return (
        "<div class='blank'><b>Người duyệt (để trống cho tới khi người thật duyệt)</b><br>"
        "reviewer_id: ____ &nbsp; reviewed_at: ____ &nbsp; "
        "decision: ACCEPT / CHANGE / REJECT &nbsp; notes: ____</div>"
    )


def _find_node(root: _Node, path: str) -> _Node:
    current = root
    for part in path.strip("/").split("/"):
        match = re.fullmatch(r"(\w+)\[(\d+)\]", part)
        assert match is not None
        tag, wanted = match.group(1), int(match.group(2))
        seen = 0
        for child in current.children:
            if isinstance(child, _Node) and child.tag == tag:
                seen += 1
                if seen == wanted:
                    current = child
                    break
    return current


def _serialize(node: _Node) -> str:
    """Table markup only: attributes other than rowspan/colspan are dropped, so no script,
    style or remote resource from the page can run while the reviewer image is rendered."""
    if node.tag in {"script", "style", "iframe", "img"}:
        return ""
    keep = "".join(
        f' {k}="{html.escape(v)}"' for k, v in node.attrs.items() if k in {"rowspan", "colspan"}
    )
    inner = "".join(html.escape(c) if isinstance(c, str) else _serialize(c) for c in node.children)
    return f"<{node.tag}{keep}>{inner}</{node.tag}>"


def _chrome_shot(source: Path, target: Path, width: int, height: int) -> bool:
    """Headless render with the network blocked and a throwaway profile (callers strip scripts)."""
    if not Path(CHROME).exists():
        return False
    with tempfile.TemporaryDirectory() as profile:
        # Chrome is given an ASCII temp path: it can fail on the project's non-ASCII folder.
        shot = Path(profile) / "shot.png"
        command = [
            CHROME,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-sandbox",
            f"--user-data-dir={Path(profile) / 'p'}",
            "--host-resolver-rules=MAP * ~NOTFOUND",
            f"--window-size={width},{height}",
            f"--screenshot={shot}",
            source.as_uri(),
        ]
        run = subprocess.run(command, capture_output=True, timeout=120, check=False)
        if not shot.exists():
            print("chrome failed", run.returncode, run.stderr[-300:])
            return False
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(shot), target)
    return True


def _as_draft(block: CanonicalBlock) -> BlockDraft:
    return BlockDraft(
        kind=block.kind,
        text=block.text,
        locator=block.locator,
        section_path=block.section_path,
        table_context=block.table_context,
        table_geometry=block.table_geometry,
    )


def main(dataset: Path) -> int:
    dataset = dataset.resolve()
    review = dataset / "review"
    packets = review / "packets"
    if packets.exists():
        shutil.rmtree(packets)
    evidence = review / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    corpus = load_corpus(dataset)
    results = {e.source_id: corpus.ingest(e) for e in corpus.entries}
    paths = {p.name.split("__")[0]: p for p in (dataset / "sources").iterdir()}
    proposed: list[dict[str, Any]] = []
    templates: list[dict[str, Any]] = []
    fp_rows: list[dict[str, Any]] = []

    # ---- 1. UNVERIFIED regions: all sources are classified, 7 priority sources get packets.
    sections = []
    for source_id, result in results.items():
        items = [f for f in result.qa.findings if f.code == "UNVERIFIED_TABLE_STRUCTURE"]
        if not items:
            continue
        data = paths[source_id].read_bytes()
        pdf = pypdfium2.PdfDocument(data)
        pdf.init_forms()
        with pdfplumber.open(paths[source_id]) as plumb:
            for index, finding in enumerate(items, start=1):
                loc = finding.locator
                assert loc is not None
                box = loc.bbox.model_dump()  # type: ignore[union-attr]
                page = plumb.pages[loc.page - 1]  # type: ignore[union-attr]
                lines = _region_lines(page, box)
                label = classify_region(lines, [])
                issue_id = f"UTS-{source_id}-{index:03d}"
                fp_rows.append(
                    {
                        "issue_id": issue_id,
                        "source_id": source_id,
                        "page": loc.page,  # type: ignore[union-attr]
                        "bbox": box,
                        "heuristic": label,
                        "text": [ln["text"] for ln in lines],
                    }
                )
                if source_id not in PRIORITY_UNVERIFIED:
                    continue
                name = f"{issue_id}.png"
                digest = _save_crop(pdf, loc.page, box, evidence / name, 40)  # type: ignore[union-attr]
                ref = f"evidence/{name}"
                templates.append(
                    {
                        "source_id": source_id,
                        "source_sha256": result.run.raw_sha256,
                        "finding_code": finding.code,
                        "locator": loc.model_dump(mode="json"),
                        "issue_id": issue_id,
                        "ai_heuristic": label,
                        "reason": None,
                        "evidence_ref": ref,
                        "evidence_sha256": digest,
                        "reviewer_id": None,
                        "reviewed_at": None,
                    }
                )
                proposal = (
                    "Có vẻ là danh sách thụt đầu dòng, không phải bảng: nếu đúng, duyệt là "
                    "false positive."
                    if label == "HANGING_LIST_SUSPECT"
                    else "Có thể là bảng hoặc bố cục cột thật: cần người xem; nếu là bảng thật "
                    "thì phải trích xuất lại, không duyệt bỏ qua."
                )
                sections.append(
                    f"<section><h3>{issue_id} · trang {loc.page}</h3>"  # type: ignore[union-attr]
                    f"<p>source_sha256: <code>{result.run.raw_sha256}</code><br>"
                    f"finding: {html.escape(finding.message)}<br>bbox: {box}</p>"
                    f"<div class='side'><div><img src='../../{ref}'></div>"
                    f"<div><b>Cấu trúc parse được</b><pre>"
                    f"{html.escape(chr(10).join(ln['text'] for ln in lines))}</pre>"
                    f"<p class='ai'><b>Đề xuất:</b> {proposal}</p>{_blank_block()}</div></div>"
                    "</section>"
                )
        pdf.close()
    target = packets / "01_unverified_7_sources" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        _page(
            "UNVERIFIED_TABLE_STRUCTURE: 7 nguồn ưu tiên (D666)",
            f"{len(sections)} finding. Mỗi finding phải được duyệt riêng theo đúng locator; "
            "một nguồn chỉ qua QA khi mọi finding của nó được duyệt.",
            sections,
        ),
        "utf-8",
    )

    # ---- 2. Tables with structural findings + the HTML inferred-header tables.
    html_sections: list[str] = []
    html_hold_sections: list[str] = []
    table_sections: list[str] = []
    for source_id, result in results.items():
        table_locators = {
            json.dumps(f.locator.model_dump(mode="json"), sort_keys=True)
            for f in result.qa.findings
            if f.locator is not None and (f.code in TABLE_CODES)
        }
        inferred = {
            json.dumps(f.locator.model_dump(mode="json"), sort_keys=True)
            for f in result.qa.findings
            if f.locator is not None
            and f.code in ("HTML_TABLE_HEADER_INFERRED", "HTML_TABLE_HEADERLESS")
        }
        no_header = {
            json.dumps(f.locator.model_dump(mode="json"), sort_keys=True)
            for f in result.qa.findings
            if f.locator is not None and f.code == "HTML_TABLE_HEADERLESS"
        }
        document = result.document
        notes = note_index(document.blocks)
        for index, block in enumerate(document.blocks):
            if block.kind is not BlockKind.TABLE or block.table_context is None:
                continue
            key = json.dumps(block.locator.model_dump(mode="json"), sort_keys=True)
            is_table_a = source_id == "V21-004" and "Vietnam" in block.text
            if key not in table_locators and key not in inferred and not is_table_a:
                continue
            page = getattr(block.locator, "page", None)
            path = getattr(block.locator, "element_path", None)
            fingerprint = table_fingerprint(block.table_context, page)
            rows, cols = (
                block.table_context.grid_dimensions.rows,
                block.table_context.grid_dimensions.cols,
            )

            trials = []
            for header_rows in (1, 2, 3):
                if header_rows >= rows:
                    continue
                for label in (0, None):
                    updated = with_header_structure(_as_draft(block), header_rows, label)
                    context = updated.table_context
                    assert context is not None
                    shell = SimpleNamespace(
                        locator=block.locator, ordinal=block.ordinal, text=block.text
                    )
                    problems = (
                        _grid_findings(context, shell)  # type: ignore[arg-type]
                        + _header_findings(context, shell)  # type: ignore[arg-type]
                        + _note_findings(context, shell, notes)  # type: ignore[arg-type]
                    )
                    trials.append(
                        {
                            "header_row_count": header_rows,
                            "label_column": label,
                            "findings_left": dict(collections.Counter(p.code for p in problems)),
                            "count": len(problems),
                        }
                    )
            best = min(trials, key=lambda t: t["count"]) if trials else None
            if is_table_a:  # D673: three header tiers keep INCOMING/OUTGOING on every value
                best = next(
                    (t for t in trials if (t["header_row_count"], t["label_column"]) == (3, 0)),
                    best,
                )
            if key in no_header:  # CX-006: never propose the first record as column names
                layout, header_rows, label = LayoutType.RECORDS, 0, None
                basis = (
                    "the first row is a record, not column names; each row is read as one whole "
                    "record, with a merged label repeated on every row it spans"
                )
            elif best is not None and best["count"] == 0:
                layout, header_rows, label = (
                    LayoutType.DATA_TABLE,
                    best["header_row_count"],
                    best["label_column"],
                )
                basis = "the QA checks pass with this structure in simulation"
            else:
                layout, header_rows, label = LayoutType.FORM, 0, None
                basis = (
                    "no header structure passes QA in simulation; "
                    "read rows as text only if this really is a form or layout"
                )

            stem = f"TBL-{source_id}-{index:04d}"
            evidence_name = f"{stem}.png"
            data = paths[source_id].read_bytes()
            if page is not None:
                pdf = pypdfium2.PdfDocument(data)
                pdf.init_forms()
                digest = _save_crop(
                    pdf,
                    page,
                    block.locator.bbox.model_dump(),
                    evidence / evidence_name,
                    30,  # type: ignore[union-attr]
                )
                pdf.close()
            else:
                builder = _TreeBuilder()
                builder.feed(data.decode("utf-8"))
                builder.close()
                markup = _serialize(_find_node(builder.root, path))
                with tempfile.TemporaryDirectory() as folder:
                    clean = Path(folder) / "table.html"
                    clean.write_text(
                        "<!doctype html><meta charset='utf-8'>"
                        "<style>body{font:14px sans-serif}td,th{border:1px solid #666;padding:4px}"
                        "table{border-collapse:collapse}</style>" + markup,
                        "utf-8",
                    )
                    _chrome_shot(clean, evidence / evidence_name, 1100, 900)
                digest = _sha((evidence / evidence_name).read_bytes())
                page_shot = evidence / f"PAGE-{source_id}.png"
                if not page_shot.exists():
                    with tempfile.TemporaryDirectory() as folder:
                        copy = Path(folder) / "page.html"
                        copy.write_text(
                            re.sub(
                                r"<script\b.*?</script\s*>",
                                "",
                                data.decode("utf-8"),
                                flags=re.DOTALL | re.IGNORECASE,
                            ),
                            "utf-8",
                        )
                        _chrome_shot(copy, page_shot, 1280, 3200)
            ref = f"evidence/{evidence_name}"
            row = {
                "table_ref": stem,
                "source_id": source_id,
                "source_sha256": result.run.raw_sha256,
                "parser_id": result.run.parser_id,
                "parser_version": result.run.parser_version,
                "page": page,
                "element_path": path,
                "table_fingerprint": fingerprint,
                "header_row_count": header_rows,
                "label_column": label,
                "layout_type": layout.value,
                "evidence_ref": ref,
                "evidence_sha256": digest,
                "rationale": f"AI heuristic proposal, needs human review: {basis}",
                "status": ReviewStatus.PROPOSED.value,
                "reviewer_id": None,
                "approved_at": None,
                "simulation": trials,
            }
            proposed.append(row)
            codes = sorted(
                {
                    f.code
                    for f in result.qa.findings
                    if f.locator is not None
                    and json.dumps(f.locator.model_dump(mode="json"), sort_keys=True) == key
                }
            )
            section = (
                f"<section><h3>{stem} · {source_id} · "
                f"{'trang ' + str(page) if page else html.escape(path or '')}</h3>"
                f"<p>Lưới {rows}×{cols}. source_sha256 <code>{result.run.raw_sha256}</code><br>"
                f"fingerprint <code>{fingerprint}</code><br>finding: {', '.join(codes)}</p>"
                f"<div class='side'><div><img src='../../{ref}'>"
                + (
                    f"<p>Ảnh cả trang gốc (tắt script, chặn mạng nên thiếu CSS ngoài):</p>"
                    f"<img src='../../evidence/PAGE-{source_id}.png'>"
                    if page is None
                    else ""
                )
                + f"</div><div><b>Cấu trúc parse được</b>{_table_grid_html(block, row)}"
                f"<p class='ai'><b>Đề xuất:</b> {layout.value}, header_row_count={header_rows}, "
                f"label_column={'NONE' if label is None else label}. {html.escape(basis)}.<br>"
                f"Mô phỏng: {html.escape(json.dumps(trials, ensure_ascii=False))}</p>"
                f"{_blank_block()}</div></div></section>"
            )
            if key in inferred:
                if source_id == "HUST-038":
                    html_hold_sections.append(section)
                else:
                    html_sections.append(section)
            if key in table_locators and key not in inferred:
                table_sections.append(section)

    for name, title, intro, body in (
        (
            "02a_html_header_only_5_sources",
            "Tiêu đề bảng HTML: 5 nguồn chỉ vướng WARN (D671, CX-009)",
            "DOC-018, HUST-002, HUST-010, HUST-038. Kiểm tra: dòng đầu là nhãn chứ không phải dữ "
            "liệu; colspan/rowspan đúng; bản ghi dữ liệu đầu tiên còn trong thân bảng.",
            html_sections,
        ),
        (
            "02b_html_hust038_headerless",
            "Bảng không có tiêu đề: HUST-038 (D671, CX-006)",
            "Đây là timeline: dòng đầu là một mốc thời gian, không phải tên cột. Parser không còn "
            "dùng nó làm tiêu đề, nên QA giữ HOLD cho tới khi người duyệt khai báo. Đề xuất "
            "RECORDS: mỗi hàng là một bản ghi, nhãn gộp lặp lại trên mọi hàng nó bao phủ.",
            html_hold_sections,
        ),
        (
            "03_table_structure",
            "Khai báo cấu trúc bảng: các bảng có finding cấu trúc (D665)",
            f"{len(table_sections)} bảng. Duyệt từng bảng; sau khi duyệt, parser chạy lại theo "
            "khai báo và QA vẫn kiểm tra như thường.",
            table_sections,
        ),
    ):
        target = packets / name / "index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(_page(title, intro, body), "utf-8")

    # ---- 3. Visual checks (D669).
    visual = []
    for source_id, page_no in (("DOC-026", 1), ("HUST-042", 1), ("V21-004", 6)):
        pdf = pypdfium2.PdfDocument(paths[source_id].read_bytes())
        pdf.init_forms()
        name = f"VISUAL-{source_id}-p{page_no}.png"
        _render(pdf, page_no).save(evidence / name)
        pdf.close()
        blocks = [
            b
            for b in results[source_id].document.blocks
            if getattr(b.locator, "page", None) == page_no
        ]
        text = "\n".join(b.text for b in blocks[:40])
        visual.append(
            f"<section><h3>{source_id} trang {page_no}</h3><div class='side'>"
            f"<div><img src='../../evidence/{name}'></div><div><b>Text sau parse</b><pre>"
            f"{html.escape(text)}</pre>{_blank_block()}</div></div></section>"
        )
    target = packets / "04_visual_checks" / "index.html"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        _page(
            "Kiểm tra trực quan: DOC-026, HUST-042, V21-004 Table A (D669)",
            "So số và ngày quyết định, và Table A, với ảnh trang gốc.",
            visual,
        ),
        "utf-8",
    )

    # ---- 4. Proposals, templates, sample for the false-positive study.
    (review / "table_declarations_PROPOSED.json").write_text(
        json.dumps(proposed, ensure_ascii=False, indent=1), "utf-8"
    )
    (review / "qa_adjudications_TEMPLATE.json").write_text(
        json.dumps(templates, ensure_ascii=False, indent=1), "utf-8"
    )
    study = dataset / "audit" / "fp_study"
    study.mkdir(parents=True, exist_ok=True)
    (study / "all_regions.json").write_text(
        json.dumps(fp_rows, ensure_ascii=False, indent=0), "utf-8"
    )
    print("priority findings", len(templates))
    print(
        "html header tables",
        len(html_sections),
        len(html_hold_sections),
        "structural tables",
        len(table_sections),
    )
    print("proposed", collections.Counter(p["layout_type"] for p in proposed))
    passing = sum(1 for p in proposed if p["layout_type"] == "DATA_TABLE")
    print("simulated passing as DATA_TABLE", passing)
    print("regions", len(fp_rows), collections.Counter(r["heuristic"] for r in fp_rows))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
