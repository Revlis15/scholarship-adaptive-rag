"""C2 source-bound structural header guards; synthetic-only CI.

The parser fixes must NOT confer C1 approval or C3 admission.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from pydantic import ValidationError

from sarag.adapters.parsers.v22_table_headers import (
    Gamuda2026TableJsonParserAdapter,
    Goertek2027TableJsonParserAdapter,
    RuseMobilityTableHtmlParserAdapter,
)
from sarag.app.v22_staging import V22StagingInput


def _ruse(header: str = "Number") -> bytes:
    return (
        "<html><body><div class='bodytext'><p>Exchange announcement</p>"
        "<table><tbody><tr><td>Mobility</td><td>Period</td>"
        f"<td>Scholarship</td><td>{header}</td></tr>"
        "<tr><td>Undergraduate</td><td>04 months</td>"
        "<td>800 Euro/1 month<br/>1188 Euro for travelling</td><td>2</td></tr>"
        "</tbody></table></div></body></html>"
    ).encode()


def _ctsv(table: str) -> bytes:
    return json.dumps(
        {
            "ScholarshipInfo": {
                "Title": "Fixture 2026",
                "Content": table,
                "CreateMail": "private@example.invalid",
            },
            "private": {"secret": "DO_NOT_EXTRACT"},
        },
        ensure_ascii=False,
    ).encode()


def _gamuda(header: str = "Thời gian dự kiến") -> bytes:
    entries = "".join(
        f"<tr><td>Vòng {n}</td><td>Stage {n}</td><td>May 2026</td></tr>" for n in range(1, 6)
    )
    return _ctsv(
        "<table><tbody><tr><td><strong>Vòng</strong></td>"
        "<td><strong>Nội dung xét tuyển</strong></td>"
        f"<td><strong>{header}</strong></td></tr>{entries}</tbody></table>"
    )


def _goertek(header: str = "Tháng 2~Tháng 6/2027") -> bytes:
    return _ctsv(
        "<table><thead><tr><td>Thời gian</td>"
        "<td><strong>Tháng </strong><strong>05</strong>"
        "<strong>/2026~Tháng 1/2027</strong></td>"
        f"<td><strong>{header}</strong></td></tr></thead><tbody>"
        "<tr><td>Nội dung đào tạo</td><td>HUST</td><td>Shandong</td></tr>"
        "<tr><td>Địa điểm</td><td>Vietnam</td><td>China</td></tr>"
        "<tr><td>Chế độ phúc lợi</td><td>6m VND</td><td>50m VND</td></tr>"
        "</tbody></table>"
    )


@pytest.mark.parametrize(
    ("parser", "data", "expected_ok"),
    [
        (RuseMobilityTableHtmlParserAdapter(), _ruse(), True),
        (RuseMobilityTableHtmlParserAdapter(), _ruse("Seats"), False),
        (Gamuda2026TableJsonParserAdapter(), _gamuda(), True),
        (Gamuda2026TableJsonParserAdapter(), _gamuda("Deadline"), False),
        (Goertek2027TableJsonParserAdapter(), _goertek(), True),
        (Goertek2027TableJsonParserAdapter(), _goertek("TBD"), False),
    ],
)
def test_exact_publisher_table_headers_or_hold(parser, data: bytes, expected_ok: bool) -> None:
    ref = "sha256:" + hashlib.sha256(data).hexdigest()
    result = parser.extract(data, capture_ref=ref)
    assert result.blocks
    assert ("HTML_TABLE_HEADER_INFERRED" not in {x.code for x in result.findings}) == expected_ok
    assert "DO_NOT_EXTRACT" not in " ".join(x.text for x in result.blocks)


@pytest.mark.parametrize(
    ("source_id", "parser_key", "mime"),
    [
        ("HUC-003", "ruse_mobility_table", "text/html"),
        ("V22J-216", "gamuda_2026_table", "application/json"),
        ("V22J-224", "goertek_2027_table", "application/json"),
    ],
)
def test_bind_source_to_reviewer_scope(source_id: str, parser_key: str, mime: str) -> None:
    base = dict(
        source_id=source_id,
        local_path="raw/synthetic",
        sha256="a" * 64,
        mime=mime,
        issuer="synthetic publisher",
        original_url="https://example.invalid/source",
        programme_id=source_id,
        cycle_id="synthetic-cycle",
    )
    assert V22StagingInput(**base, parser_key=parser_key)
    with pytest.raises(ValidationError, match="may not be bypassed"):
        V22StagingInput(
            **base,
            parser_key="ctsv_scholarship_json"
            if mime == "application/json"
            else "hust_news_article",
        )
