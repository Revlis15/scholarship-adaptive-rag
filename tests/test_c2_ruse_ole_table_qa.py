"""Synthetic negative and page-break tests; not source admission or real-RAG QA."""

from __future__ import annotations

from pathlib import Path
from runpy import run_path

import pytest

# The operator CLI is deliberately excluded from the installed sarag package.
# Load it by repository-relative path so pytest also works with src-layout CI.
_audit = run_path(
    str(Path(__file__).resolve().parents[1] / "scripts" / "v22_ruse_doc_table_audit.py"),
    run_name="v22_ruse_doc_table_audit_test",
)
RuseSourceHold = _audit["RuseSourceHold"]
audit = _audit["audit"]
extract_rows = _audit["extract_rows"]


def _row(code: int, title: str, *, s1: str = "YES", s2: str = "YES") -> list[str]:
    return [f"S{code:05d}", title, "5", "Example teacher never exported", s1, s2]


def _tables() -> list[list[list[list[str]]]]:
    all_rows = [
        _row(
            i,
            f"Course {i}",
            s1="NO" if i <= 2 else "YES",
            s2="NO" if 3 <= i <= 12 else "YES",
        )
        for i in range(1, 135)
    ]
    all_rows[34][1] = "Management of Electrical"
    all_rows[69][1] = "Cryptography and Data"
    blank = ["", "", "", "", "", ""]
    return [
        [[blank, *all_rows[:35]]],
        [[["", "Engineering", "", "", "", ""], *all_rows[35:70]]],
        [[["", "Security", "", "", "", ""], *all_rows[70:102]]],
        [[*all_rows[102:122]]],
        [[*all_rows[122:]]],
    ]


def test_pagebreak_continuations_preserve_course_identity_and_flags() -> None:
    rows = extract_rows(_tables())
    assert len(rows) == 134
    assert rows[34]["title"] == "Management of Electrical Engineering"
    assert rows[69]["title"] == "Cryptography and Data Security"
    assert rows[34]["conversion_locator"] == [
        {"page": 1, "table": 1, "row": 36},
        {"page": 2, "table": 1, "row": 1},
    ]
    assert sum(r["semester_1"] == "NO" for r in rows) == 2
    assert sum(r["semester_2"] == "NO" for r in rows) == 10
    assert all("teacher" not in r for r in rows)


def test_reject_mismatched_table_geometry() -> None:
    data = _tables()
    data[2][0][5].append("EXTRA COLUMN")
    with pytest.raises(RuseSourceHold, match="exactly 6 columns"):
        extract_rows(data)


def test_reject_modified_semester_flags() -> None:
    data = _tables()
    data[4][0][1][5] = "TBA"
    with pytest.raises(RuseSourceHold, match="semester fields not intact"):
        extract_rows(data)


def test_reject_unexpected_pagebreak_title() -> None:
    data = _tables()
    data[1][0][0][1] = "Grant amount EUR 1000"
    with pytest.raises(RuseSourceHold, match="unexpected cross-page title continuation"):
        extract_rows(data)


def test_reject_invented_duplicate_course_id() -> None:
    data = _tables()
    data[2][0][4][0] = "S00001"
    with pytest.raises(RuseSourceHold, match="duplicate course ID"):
        extract_rows(data)


def test_reject_wrong_original_raw_sha(tmp_path: Path) -> None:
    bad = tmp_path / "V22A-016.doc"
    bad.write_bytes(b"PK\\x03\\x04" + b"broken doc")
    with pytest.raises(RuseSourceHold, match="SHA-256 mismatch"):
        audit(bad, tmp_path / "converted.pdf")
