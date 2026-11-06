"""Open-span report and Gold RC2 correction proposal (D674). Local; Gold RC1 is only read.

Run after check_evidence_spans.py: uv run python scripts/build_gate_d_report.py dataset

Gate D is not evaluated here: these numbers come from preview units, not from the real chunker.
A proposal changes nothing until an owner approves a new Gold version.
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import json
import re
import sys
import unicodedata
import zipfile
from pathlib import Path

ZIP = "gold_rc1/HUST_V21_Gold_RC1_AIdelegated.zip"
# Each repair was checked against the page image and the parser text. The quote stays RC1's own
# wording. The rules quote the corpus, so they live with it, in dataset/review/gold_rc2_proposal.
RULES_FILE = "review/gold_rc2_proposal/repair_rules.json"
SPLIT_WORD_REPAIRS: dict[tuple[str, str], list[tuple[str, str]]] = {}
FOOTER_CUTS: dict[tuple[str, str], str] = {}
RC2_CASES: set[tuple[str, str]] = set()
EXPECTED_RC2_CASES = {
    ("HQ-017", "DOC-022"),
    ("HQ-025", "HUST-042"),
    ("HQ-039", "HUST-039"),
    ("HQ-048", "HUST-039"),
    ("HQ-051", "V21-010"),
    ("HQ-052", "V21-010"),
}
TEST_GOVERNANCE = (
    "TEST split: quote spelling only. Needs a recorded Gold version change and human approval; "
    "no mapper rule or threshold may be tuned on this case."
)
CAUSES = {
    "OPEN_TEXT_INTACT_MAPPER_LOW": (
        "Chữ còn liền mạch và đúng thứ tự, nhưng span có từ bị tách hoặc nằm qua ranh giới chunk "
        "nên n-gram của mapper thấp.",
        "Kiểm tra lại trên chunker thật; có thể chấp nhận bằng tay.",
    ),
    "OPEN_ALL_TOKENS_ORDER_DIFFERS": (
        "Đủ mọi từ, nhưng span đọc bảng theo thứ tự tuyến tính, còn chunk tách theo dòng và lặp "
        "lại tiêu đề.",
        "Sau khi duyệt cấu trúc bảng, ánh xạ span tới các dòng của bảng cha trong QREL mức chunk.",
    ),
    "OPEN_TOKENS_DIFFER": (
        "Span chứa từ không có trong nội dung đã trích xuất.",
        "Xem đề xuất RC2 nếu có; nếu không, kiểm tra bảng nguồn.",
    ),
}


def _letters(text: str) -> str:
    return "".join(c.casefold() for c in unicodedata.normalize("NFC", text) if c.isalnum())


def _tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).casefold())


def _proposal(key: tuple[str, str], rc1: str) -> tuple[str, list[dict[str, str]], str]:
    """RC1's quote with only the listed repairs applied. Raises if a repair does not apply once."""
    quote = unicodedata.normalize("NFC", rc1)
    if key in FOOTER_CUTS:
        marker = FOOTER_CUTS[key]
        if quote.count(marker) != 1:
            raise ValueError(f"{key}: footer marker does not occur exactly once")
        return quote[: quote.index(marker)], [{"remove_from": marker.strip()}], "FOOTER_REMOVED"
    repairs = []
    for wrong, right in SPLIT_WORD_REPAIRS[key]:
        if quote.count(wrong) != 1:
            raise ValueError(f"{key}: {wrong!r} does not occur exactly once")
        quote = quote.replace(wrong, right)
        repairs.append({"from": wrong, "to": right})
    return quote, repairs, "SPLIT_WORDS_JOINED"


def _verify(rc1: str, proposed: str, kind: str, source_text: str) -> dict[str, object]:
    """Mechanical checks that a person can re-run. They do not replace looking at the page."""
    have = set(_tokens(source_text))
    missing = sorted(set(_tokens(proposed)) - have)
    if kind == "SPLIT_WORDS_JOINED":
        same_letters = _letters(rc1) == _letters(proposed)
    else:
        same_letters = _letters(rc1).startswith(_letters(proposed))
    return {
        "no_cell_separator": "|" not in proposed,
        "letters_unchanged_from_rc1": same_letters,
        "words_missing_from_parser_text": missing,
        "share_of_rc1_letters_kept": round(len(_letters(proposed)) / len(_letters(rc1)), 3),
    }


def _load_rules(dataset: Path) -> None:
    rules = json.loads((dataset / RULES_FILE).read_text("utf-8"))
    for key, pairs in rules["split_word_repairs"].items():
        SPLIT_WORD_REPAIRS[tuple(key.split("|"))] = [(a, b) for a, b in pairs]  # type: ignore[index]
    for key, marker in rules["footer_cuts"].items():
        FOOTER_CUTS[tuple(key.split("|"))] = marker  # type: ignore[index]
    RC2_CASES.update(SPLIT_WORD_REPAIRS, FOOTER_CUTS)


def _check_rules() -> None:
    """A proposal must not shrink because one case dropped out of the rules file."""
    if set(RC2_CASES) != EXPECTED_RC2_CASES:
        missing, extra = EXPECTED_RC2_CASES - set(RC2_CASES), set(RC2_CASES) - EXPECTED_RC2_CASES
        raise ValueError(f"{RULES_FILE}: missing {sorted(missing)}, unexpected {sorted(extra)}")


def coverage_tiers(spans: list[dict[str, str]], indexable: set[str]) -> dict[str, object]:
    """Three different questions. Never quote the first number as if it answered the other two."""
    preserved = [s for s in spans if s["verdict"] == "PRESERVED"]
    usable = [s for s in preserved if s["source_id"] in indexable]
    cases: dict[str, list[dict[str, str]]] = {}
    for span in spans:
        cases.setdefault(span["case_id"], []).append(span)

    def covered(span: dict[str, str]) -> bool:
        return span["verdict"] == "PRESERVED" and span["source_id"] in indexable

    per_split = {}
    for split in sorted({s["split"] for s in spans}):
        in_split = [s for s in spans if s["split"] == split]
        split_cases = {k: v for k, v in cases.items() if v[0]["split"] == split}
        per_split[split] = {
            "spans": len(in_split),
            "preview_preserved": sum(s["verdict"] == "PRESERVED" for s in in_split),
            "indexable_preserved": sum(covered(s) for s in in_split),
            "positive_cases": len(split_cases),
            "cases_fully_covered": sum(all(covered(s) for s in v) for v in split_cases.values()),
        }
    return {
        "note": "Preview measurement, not Gate D. Gold RC2 is a proposal and is not applied.",
        "tier1_preview_all_60_sources": {"preserved": len(preserved), "spans": len(spans)},
        "tier2_indexable_sources_only": {
            "sources": len(indexable),
            "preserved": len(usable),
            "spans_total": len(spans),
            "spans_on_indexable_sources": sum(s["source_id"] in indexable for s in spans),
        },
        "tier3_per_case": {
            "positive_cases": len(cases),
            "fully_covered": sum(all(covered(s) for s in v) for v in cases.values()),
            "partly_covered": sum(
                any(covered(s) for s in v) and not all(covered(s) for s in v)
                for v in cases.values()
            ),
            "not_covered": sum(not any(covered(s) for s in v) for v in cases.values()),
        },
        "per_split": per_split,
        "open_spans": len(spans) - len(preserved),
    }


def main(dataset: Path) -> int:
    _load_rules(dataset)
    _check_rules()
    with zipfile.ZipFile(dataset / ZIP) as package:
        qrels = json.loads(package.read("qrel_evidence_spans96.json"))
    zip_sha = hashlib.sha256((dataset / ZIP).read_bytes()).hexdigest()
    rows = [
        json.loads(line)
        for line in (dataset / "derived" / "preview_chunks.jsonl").read_text("utf-8").splitlines()
    ]
    spans = list(
        csv.DictReader((dataset / "audit" / "gate_d_spans.csv").open(encoding="utf-8-sig"))
    )
    open_spans = [s for s in spans if s["verdict"] != "PRESERVED"]
    gate_c = json.loads((dataset / "audit" / "gate_c_qa.json").read_text("utf-8"))
    indexable = {k for k, v in gate_c.items() if v["indexable"]}
    tiers = coverage_tiers(spans, indexable)
    (dataset / "audit" / "gate_d_coverage.json").write_text(json.dumps(tiers, indent=1), "utf-8")

    patches = []
    for qrel in qrels:
        key = (qrel["case_id"], qrel["source_id"])
        if key not in RC2_CASES:
            continue
        text = " ".join(r["text"] for r in rows if r["source_id"] == qrel["source_id"])
        for number, span in enumerate(qrel["spans"], start=1):
            state = next(
                s
                for s in spans
                if (s["case_id"], s["source_id"], s["span_no"]) == (*key, str(number))
            )
            if state["verdict"] == "PRESERVED":
                continue
            proposed, repairs, kind = _proposal(key, span["text"])
            checks = _verify(span["text"], proposed, kind, text)
            if not (
                checks["no_cell_separator"]
                and checks["letters_unchanged_from_rc1"]
                and not checks["words_missing_from_parser_text"]
            ):
                raise ValueError(f"{key}: proposal failed its checks: {checks}")
            patches.append(
                {
                    "case_id": qrel["case_id"],
                    "source_id": qrel["source_id"],
                    "span_no": number,
                    "split": state["split"],
                    "page": span.get("page"),
                    "rc1_text": span["text"],
                    "rc1_text_sha256": hashlib.sha256(span["text"].encode()).hexdigest(),
                    "proposed_text": proposed,
                    "repair_kind": kind,
                    "repairs": repairs,
                    "checks": checks,
                    "change_type": "QUOTE_ONLY",
                    "answer_changed": False,
                    "governance": TEST_GOVERNANCE if state["split"] == "TEST" else None,
                    "status": "PROPOSED_NOT_APPLIED",
                    "reviewer_id": None,
                    "reviewed_at": None,
                }
            )
    target = dataset / "review" / "gold_rc2_proposal"
    target.mkdir(parents=True, exist_ok=True)
    (target / "patch.json").write_text(
        json.dumps(
            {
                "base": "GOLD_V21_RC1_AI_DELEGATED",
                "base_zip_sha256": zip_sha,
                "note": "Gold RC1 is unchanged. Applying this needs owner approval.",
                "patches": patches,
            },
            ensure_ascii=False,
            indent=1,
        ),
        "utf-8",
    )
    diff = ["# Đề xuất Gold RC2: chỉ sửa trích dẫn (D674)\n"]
    diff.append(f"Cơ sở: `{zip_sha}`. Gold RC1 không bị sửa; đáp án không đổi.\n")
    for patch in patches:
        diff.append(
            f"## {patch['case_id']} · {patch['source_id']} · span {patch['span_no']} "
            f"· {patch['split']} · {patch['repair_kind']}\n"
        )
        if patch["governance"]:
            diff.append(f"{patch['governance']}\n")
        diff.append("```diff")
        diff.extend(
            line
            for line in difflib.ndiff([patch["rc1_text"]], [patch["proposed_text"]])
            if not line.startswith("?")
        )
        diff.append("```\n")
    (target / "diff.md").write_text("\n".join(diff), "utf-8")

    lines = [
        "# Span mở: báo cáo theo nguồn dữ liệu preview (D674)\n",
        "Đây chưa phải đánh giá Gate D: chunker thật chưa chạy vì chưa có admission được ký.\n",
        f"Tổng: {len(spans)} span, {len(spans) - len(open_spans)} PRESERVED, "
        f"{len(open_spans)} mở.\n",
        "| Case | Nguồn | Span | Split | QA | Mapper | Phủ | Token | Liền mạch | Số chunk liền kề "
        "| Phân loại | Nguyên nhân | Việc tiếp theo | Quyết định | Người duyệt |",
        "|" + "---|" * 15,
    ]
    for span in open_spans:
        cause, action = CAUSES[span["verdict"]]
        key = (span["case_id"], span["source_id"])
        if key in RC2_CASES:
            action = "Xem gold_rc2_proposal/diff.md."
        lines.append(
            f"| {span['case_id']} | {span['source_id']} | {span['span_no']} | {span['split']} "
            f"| {span['source_qa']} | {span['mapper_status']} | {span['mapper_coverage']} "
            f"| {span['tokens_in_source']} | {span['longest_contiguous_ratio']} "
            f"| {span['adjacent_chunks_holding_all_tokens']} | {span['verdict']} | {cause} "
            f"| {action} |  |  |"
        )
    (dataset / "audit" / "gate_d_open_spans_report.md").write_text("\n".join(lines), "utf-8")
    print("open spans", len(open_spans), "patches", len(patches))
    for patch in patches:
        print(patch["case_id"], patch["repair_kind"], patch["checks"], patch["split"])
    for span in open_spans:
        print(
            span["case_id"],
            span["source_id"],
            span["span_no"],
            span["source_qa"],
            span["verdict"],
            span["mapper_status"],
            span["mapper_coverage"],
            span["tokens_in_source"],
            span["longest_contiguous_ratio"],
            span["adjacent_chunks_holding_all_tokens"],
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
