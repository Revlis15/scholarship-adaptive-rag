"""Dashboard and priority review packets (D670, D672, D673). Run after build_review_packets.py.

Run: uv run python scripts/build_priority_packets.py dataset

Review fields stay blank. The 72-sample labelling packet does not show the AI labels, so a human
label stays independent (D672). Nothing here changes QA state.
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import sys
from pathlib import Path
from typing import Any

import pypdfium2  # type: ignore[import-untyped]

from build_review_packets import _blank_block, _page, _render, _save_crop
from sarag.app.corpus import CHUNK_CONFIG, load_corpus, preview_rows
from sarag.domain.knowledge.models import BlockKind
from sarag.domain.knowledge.ports import BlockDraft
from sarag.domain.knowledge.table_structure import with_header_structure

HW_ONLY = ["DOC-018", "HUST-002", "HUST-003", "HUST-004", "HUST-010"]
UV_ONLY = ["DOC-006", "DOC-007", "DOC-009", "DOC-022", "V21-003", "V21-005", "V21-019"]
CONTROLS = {"r3_unruled_table.pdf": "TRUE_TABLE", "r3_prose_control.pdf": "FALSE_POSITIVE"}


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, "utf-8")


def _dashboard(dataset: Path, packets: Path) -> None:
    qa = json.loads((dataset / "audit" / "gate_c_qa.json").read_text("utf-8"))
    rows = []
    for source_id, item in qa.items():
        if source_id in HW_ONLY:
            step = "1. HTML WARN"
            packet = "02a_html_header_only_5_sources"
        elif source_id in UV_ONLY:
            step = "2. UNVERIFIED"
            packet = "01_unverified_7_sources"
        elif item["indexable"]:
            step = "PASS (kiểm tra mẫu D673)"
            packet = "07_pass_multitier_sample"
        else:
            step = "3. Cấu trúc bảng và UNVERIFIED còn lại"
            packet = "03_table_structure"
        rows.append(
            {
                "source_id": source_id,
                "qa": item["qa"],
                "step_D670": step,
                "packet": packet,
                "open_findings": "; ".join(f"{k}={v}" for k, v in sorted(item["codes"].items())),
                "review_status": "NOT_REVIEWED",
                "reviewer_id": "",
                "reviewed_at": "",
            }
        )
    rows.sort(key=lambda r: (r["step_D670"], r["source_id"]))
    with (dataset / "review" / "review_status.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    body = "".join(
        "<tr>" + "".join(f"<td>{html.escape(str(r[k]))}</td>" for k in rows[0]) + "</tr>"
        for r in rows
    )
    head = "".join(f"<th>{k}</th>" for k in rows[0])
    table = f"<table class='grid'><tr>{head}</tr>{body}</table>"
    _write(
        packets / "00_dashboard.html",
        _page(
            "Trạng thái duyệt Gate C",
            "Thứ tự theo D670. Chưa có reviewer nào được chỉ định, nên mọi nguồn đều NOT_REVIEWED.",
            [table],
        ),
    )


def _labels_packet(dataset: Path, packets: Path) -> None:
    """Blind: sample order is shuffled already; AI labels and heuristics are not shown."""
    study = dataset / "audit" / "fp_study"
    sample = json.loads((study / "sample72.json").read_text("utf-8"))
    paths = {p.name.split("__")[0]: p for p in (dataset / "sources").iterdir()}
    target = packets / "05_detector_v2_labels_72"
    sections, rows = [], []
    for item in sample:
        name = f"{item['issue_id']}.png"
        with pypdfium2.PdfDocument(paths[item["source_id"]].read_bytes()) as pdf:
            _save_crop(pdf, item["page"], item["bbox"], target / name, 40)
        sections.append(
            f"<section><h3>{item['issue_id']} · {item['source_id']} trang {item['page']}</h3>"
            f"<img src='{name}'><p>TRUE_TABLE / FALSE_POSITIVE / UNCLEAR: ____</p></section>"
        )
        rows.append({"issue_id": item["issue_id"], "kind": "SAMPLE"})
    root = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
    for number, fixture in enumerate(CONTROLS, start=1):
        path = next(root.rglob(fixture))
        with pypdfium2.PdfDocument(path.read_bytes()) as pdf:
            image = _render(pdf, 1)
        name = f"CTRL-{number:02d}.png"
        target.mkdir(parents=True, exist_ok=True)
        image.save(target / name)
        sections.append(
            f"<section><h3>CTRL-{number:02d} (đối chứng tổng hợp)</h3><img src='{name}'>"
            "<p>TRUE_TABLE / FALSE_POSITIVE / UNCLEAR: ____</p></section>"
        )
        rows.append({"issue_id": f"CTRL-{number:02d}", "kind": "SEEDED_CONTROL"})
    with (dataset / "review" / "detector_v2_human_labels_TEMPLATE.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["issue_id", "kind", "human_label", "reviewer_id", "reviewed_at"]
        )
        writer.writeheader()
        writer.writerows(
            {**r, "human_label": "", "reviewer_id": "", "reviewed_at": ""} for r in rows
        )
    (study / "control_expected_labels.json").write_text(
        json.dumps(
            {f"CTRL-{i:02d}": v for i, v in enumerate(CONTROLS.values(), start=1)}, indent=1
        ),
        "utf-8",
    )
    _write(
        target / "index.html",
        _page(
            "Gán nhãn mù 72 mẫu cho detector v2 (D672)",
            "TRUE_TABLE: hàng hoặc cột mang ý nghĩa mà văn bản thường sẽ mất. FALSE_POSITIVE: văn "
            "xuôi, danh sách, tiêu đề, chữ lề, banner, bản đồ. UNCLEAR: dạng thẻ hoặc infographic. "
            "Ghi kết quả vào review/detector_v2_human_labels_TEMPLATE.csv.",
            sections,
        ),
    )


def _as_draft(block: Any) -> BlockDraft:
    return BlockDraft(
        kind=block.kind,
        text=block.text,
        locator=block.locator,
        section_path=block.section_path,
        table_context=block.table_context,
        table_geometry=block.table_geometry,
    )


def table_a_rows(block: Any) -> list[dict[str, str]]:
    """Every non-empty value of Table A with its row label and three-tier column path."""
    draft = with_header_structure(_as_draft(block), 3, 0)
    assert draft.table_context is not None
    out = []
    for cell in sorted(draft.table_context.cells, key=lambda c: (c.row_index, c.col_index)):
        if cell.row_index >= 3 and cell.col_index > 0 and (cell.text or "").strip():
            out.append(
                {
                    "row": " ".join(h.text for h in cell.row_header_refs),
                    "column": " / ".join(h.text for h in cell.col_header_refs),
                    "value": cell.text or "",
                }
            )
    return out


def _table_a(dataset: Path, packets: Path) -> None:
    terms = json.loads((dataset / "review" / "table_a_terms.json").read_text("utf-8"))
    starred_row, starred_value = terms["starred_row"], terms["starred_value"]
    note_phrase, total_row = terms["note_phrase"], terms["total_row"]
    corpus = load_corpus(dataset)
    entry = next(e for e in corpus.entries if e.source_id == "V21-004")
    result = corpus.ingest(entry)
    block = next(
        b
        for b in result.document.blocks
        if b.kind is BlockKind.TABLE and getattr(b.locator, "page", 0) == 6 and "Vietnam" in b.text
    )
    assert block.table_context is not None
    values = table_a_rows(block)
    rows_seen = {line.split(" | ")[0].strip() for line in block.text.split("\n")}
    claims = {
        "Vietnam có dòng trong bảng": "Vietnam" in rows_seen,
        "Vietnam không có giá trị ở mọi cột": not [v for v in values if v["row"] == "Vietnam"],
        "Japan = 1 ở Students / INCOMING / (to Portugal)": {
            "row": "Japan",
            "column": "Students / INCOMING / (to Portugal)",
            "value": "1",
        }
        in values,
        "China = 1 ở Staff / INCOMING / (to Portugal)": {
            "row": "China",
            "column": "Staff / INCOMING / (to Portugal)",
            "value": "1",
        }
        in values,
        "Tổng Region 5 = 1 ở Students / INCOMING": {
            "row": total_row,
            "column": "Students / INCOMING / (to Portugal)",
            "value": "1",
        }
        in values,
        "Tổng Region 5 = 1 ở Staff / INCOMING": {
            "row": total_row,
            "column": "Staff / INCOMING / (to Portugal)",
            "value": "1",
        }
        in values,
        "Không có giá trị nào ở cột OUTGOING": not [v for v in values if "OUTGOING" in v["column"]],
        "Lưới 21 hàng x 5 cột: 3 hàng tiêu đề + 18 hàng thân": (
            block.table_context.grid_dimensions.rows,
            block.table_context.grid_dimensions.cols,
        )
        == (21, 5),
        "Hàng có dấu * là một hàng": starred_row in rows_seen,
        "Hàng có dấu *: Students / INCOMING giữ đủ 2* và chú thích": {
            "row": starred_row,
            "column": "Students / INCOMING / (to Portugal)",
            "value": starred_value,
        }
        in values,
        "Hàng có dấu *: Staff / INCOMING = 2, một lần": [
            v for v in values if v["row"] == starred_row and v["column"].startswith("Staff")
        ]
        == [
            {
                "row": starred_row,
                "column": "Staff / INCOMING / (to Portugal)",
                "value": "2",
            }
        ],
        "Dấu * liên kết tới chú thích ở chính trang 6": any(
            getattr(ref, "page", None) == 6 for ref in block.table_context.footnote_refs or []
        ),
        "Hàng có dấu * trong preview có chú thích": any(
            f"{starred_row} | 2*" in u["text"] and note_phrase in u["text"]
            for u in preview_rows(result, "V21-004", CHUNK_CONFIG.max_chars)
        ),
    }
    target = packets / "06_table_a_v21_004_p6"
    target.mkdir(parents=True, exist_ok=True)
    with pypdfium2.PdfDocument(next((dataset / "sources").glob("V21-004__*")).read_bytes()) as pdf:
        _render(pdf, 6).save(target / "page6.png")
    digest = hashlib.sha256((target / "page6.png").read_bytes()).hexdigest()
    rows_html = "".join(
        f"<tr><td>{html.escape(v['row'])}</td><td>{html.escape(v['column'])}</td>"
        f"<td>{html.escape(v['value'])}</td></tr>"
        for v in values
    )
    claims_html = "".join(
        f"<tr><td>{html.escape(k)}</td><td>{'KHỚP' if ok else 'KHÔNG KHỚP'}</td></tr>"
        for k, ok in claims.items()
    )
    section = (
        "<section><div class='side'><div><img src='page6.png'>"
        f"<p>SHA ảnh: <code>{digest}</code><br>source_sha256: "
        f"<code>{result.run.raw_sha256}</code></p></div><div>"
        "<p class='ai'><b>Đề xuất:</b> DATA_TABLE, header_row_count=3, label_column=0.</p>"
        f"<b>Đối chiếu tự động (parser, không phải xác nhận của người)</b>"
        f"<table class='grid'>{claims_html}</table>"
        "<b>Mọi giá trị khác rỗng theo hướng cột</b>"
        f"<table class='grid'><tr><th>Dòng</th><th>Cột</th><th>Giá trị</th></tr>{rows_html}"
        "</table><p>Lưu ý: hai dòng của hàng có dấu * được ghép vì giữa chúng không có "
        "đường kẻ nhìn thấy; vị trí đường bị bỏ được ghi trong finding INFO TABLE_ROWS_JOINED. "
        "V21-004 còn HOLD do các finding khác, nên bảng này không làm nguồn PASS.</p>"
        f"{_blank_block()}</div></div></section>"
    )
    _write(
        target / "index.html",
        _page(
            "Table A, V21-004 trang 6 (D673, HIGH_PRIORITY_CRITICAL_TABLE)",
            "Đối chiếu với ảnh trang gốc. Liên quan HQ-047, HQ-048, HQ-049.",
            [section],
        ),
    )
    (dataset / "audit" / "table_a_check.json").write_text(
        json.dumps({"claims": claims, "values": values}, ensure_ascii=False, indent=1), "utf-8"
    )
    print("table A claims", claims)


def _multitier(dataset: Path, packets: Path) -> None:
    corpus = load_corpus(dataset)
    sections, count = [], 0
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        if not result.indexable:
            continue
        for block in result.document.blocks:
            table = block.table_context
            if block.kind is not BlockKind.TABLE or table is None:
                continue
            first_row_merged = any(c.row_index == 0 and c.colspan > 1 for c in table.cells)
            spanning = any(c.row_index == 0 and c.rowspan > 1 for c in table.cells)
            if not (first_row_merged or spanning):
                continue
            count += 1
            sections.append(
                f"<section><h3>{entry.source_id} · "
                f"{html.escape(str(getattr(block.locator, 'page', '') or block.locator))}</h3>"
                f"<pre>{html.escape(block.text[:1500])}</pre>{_blank_block()}</section>"
            )
    _write(
        packets / "07_pass_multitier_sample" / "index.html",
        _page(
            "Bảng có thể có tiêu đề nhiều tầng trong nguồn PASS (D673)",
            f"{count} bảng. PASS không chứng minh tiêu đề đúng nghĩa; xem mẫu các bảng này.",
            sections or ["<p>Không có bảng nào khớp dấu hiệu tiêu đề gộp.</p>"],
        ),
    )
    print("pass multi-tier tables", count)


def main(dataset: Path) -> int:
    dataset = dataset.resolve()
    packets = dataset / "review" / "packets"
    _dashboard(dataset, packets)
    _labels_packet(dataset, packets)
    _table_a(dataset, packets)
    _multitier(dataset, packets)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
