"""Synthetic-only regression for source-bound SEM SEED-2 mirror parsing."""

from __future__ import annotations

import hashlib

import pytest
from pydantic import ValidationError

from sarag.adapters.parsers.v22_seed2 import SemSeed2MirrorParserAdapter
from sarag.app.v22_staging import V22StagingInput
from sarag.contracts.locators import HtmlLocator

_ISSUER = (
    "https://hust.edu.vn/vi/hop-tac-doi-ngoai/tin-tuc-hoc-bong/"
    "thong-bao-chuong-trinh-hoc-bong-va-trao-doi-giao-duc-vi-phat-trien-"
    "giai-doan-2-seed-2-2026-2027-653412.html"
)
_TITLE = "SEED-2 TẠI CANADA NĂM HỌC 2026-2027"


def _source() -> str:
    return (
        "<html><body><aside>PRIVATE_NAV</aside>"
        "<div class='ast-article-single post-21302'>"
        f"<div><h1>{_TITLE}</h1></div>"
        "<div class='elementor-widget-theme-post-content'>"
        "<div class='gt-vi-content notranslate'>"
        f"<div><div dir='auto'>THÔNG BÁO {_TITLE}</div></div>"
        f"<div><div dir='auto'>Thông tin chi tiết <a href='{_ISSUER}"
        "?fbclid=TRACKING'>xem tại</a>:</div></div></div>"
        "<div class='gt-en-merged'>DUPLICATE_TRANSLATION</div></div>"
        "<section><article>UNRELATED-1</article>"
        "<article>UNRELATED-2</article></section></div>"
        "<footer>UNRELATED-FOOTER</footer></body></html>"
    )


def _run(source: str):
    data = source.encode("utf-8")
    return SemSeed2MirrorParserAdapter().extract(
        data, capture_ref="sha256:" + hashlib.sha256(data).hexdigest()
    )


def test_seed2_uses_visible_post_without_related_or_translated_copy() -> None:
    result = _run(_source())
    assert result.findings == []
    assert len(result.blocks) == 3
    assert all(isinstance(b.locator, HtmlLocator) for b in result.blocks)
    assert len({b.locator.element_path for b in result.blocks}) == 3
    body = " ".join(b.text for b in result.blocks)
    assert _TITLE in body
    assert not any(x in body for x in ["DUPLICATE", "UNRELATED", "TRACKING", "PRIVATE_NAV"])


@pytest.mark.parametrize(
    ("source", "code"),
    [
        (
            _source().replace("gt-vi-content", "gt-deleted-content"),
            "SEM_SEED2_LANGUAGE_ROOT_UNVERIFIED",
        ),
        (
            _source().replace("hust.edu.vn", "attacker.example"),
            "SEM_SEED2_ISSUER_LINK_UNVERIFIED",
        ),
        (
            _source().replace("2026-2027", "2027-2028"),
            "SEM_SEED2_CYCLE_UNVERIFIED",
        ),
        (
            _source().replace(
                "</div><div class='gt-en-merged'>",
                "<div dir='auto'>EXTRA POLICY</div></div><div class='gt-en-merged'>",
            ),
            "SEM_SEED2_VISIBLE_LINES_UNVERIFIED",
        ),
        (
            _source().replace("<h1>", "<h1>other</h1><h1>"),
            "SEM_SEED2_TITLE_BODY_UNVERIFIED",
        ),
    ],
)
def test_seed2_mutations_hold(source: str, code: str) -> None:
    result = _run(source)
    assert result.blocks == []
    assert {f.code for f in result.findings} == {code}


def test_seed2_parser_source_id_and_bypass_are_rejected() -> None:
    record = {
        "source_id": "V22G-047",
        "local_path": "src/seed.html",
        "sha256": "a" * 64,
        "mime": "text/html",
        "parser_key": "sem_seed2_mirror",
        "issuer": "HUST SEM",
        "original_url": "https://sem.hust.edu.vn/seed2",
        "programme_id": "SEED2-2026-27",
        "cycle_id": "2026-27",
    }
    assert V22StagingInput.model_validate(record).parser_key == "sem_seed2_mirror"
    with pytest.raises(ValidationError):
        V22StagingInput.model_validate({**record, "source_id": "HLK-001"})
    with pytest.raises(ValidationError):
        V22StagingInput.model_validate({**record, "parser_key": "hust_news_article"})
