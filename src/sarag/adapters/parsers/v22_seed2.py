"""Source-bound SEM SEED-2 2026-27 mirror parser (non-admitting).

Related <article> cards and hidden GTranslate copy are not programme evidence.
This post redirects to a separate issuer document, whose facts need their own QA.
"""

from __future__ import annotations

from urllib.parse import urlsplit

from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import BlockKind
from sarag.domain.knowledge.ports import BlockDraft, Extraction

from .html import _Node, _text
from .hust_article import _normalized_visible, _original_path
from .v22_structures import _BoundedHtmlParser, _fail, _nodes, _tree


class SemSeed2MirrorParserAdapter(_BoundedHtmlParser):
    """Only the single HUST SEM post and its visible Vietnamese link notice."""

    parser_id = "hust-sem-seed2-v22-mirror"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        nodes = list(_nodes(_tree(data)))

        def tokens(node: _Node) -> set[str]:
            return set(node.attrs.get("class", "").split())

        posts = [
            node
            for node in nodes
            if node.tag == "div" and {"ast-article-single", "post-21302"} <= tokens(node)
        ]
        if len(posts) != 1:
            return _fail(capture_ref, "SEM_SEED2_POST_ROOT_UNVERIFIED", "Ambiguous post root")
        children = list(_nodes(posts[0]))
        titles = [n for n in children if n.tag == "h1"]
        widgets = [
            n
            for n in children
            if n.tag == "div" and "elementor-widget-theme-post-content" in tokens(n)
        ]
        if len(titles) != 1 or len(widgets) != 1:
            return _fail(capture_ref, "SEM_SEED2_TITLE_BODY_UNVERIFIED", "Title/body missing")
        title = _normalized_visible(_text(titles[0], _original_path(titles[0]), capture_ref, []))
        if "SEED-2" not in title or "2026-2027" not in title or "CANADA" not in title.upper():
            return _fail(capture_ref, "SEM_SEED2_CYCLE_UNVERIFIED", "Wrong programme cycle")
        content = list(_nodes(widgets[0]))
        visible = [n for n in content if n.tag == "div" and "gt-vi-content" in tokens(n)]
        copies = [n for n in content if n.tag == "div" and "gt-en-merged" in tokens(n)]
        if len(visible) != 1 or len(copies) != 1:
            return _fail(
                capture_ref, "SEM_SEED2_LANGUAGE_ROOT_UNVERIFIED", "Language panels changed"
            )
        lines = [
            n for n in _nodes(visible[0]) if n.tag == "div" and n.attrs.get("dir") == "auto"
        ]
        if len(lines) != 2:
            return _fail(capture_ref, "SEM_SEED2_VISIBLE_LINES_UNVERIFIED", "Visible copy changed")
        values = [
            _normalized_visible(_text(n, _original_path(n), capture_ref, []))
            for n in lines
        ]
        if (
            "SEED-2" not in values[0]
            or "2026-2027" not in values[0]
            or "Thông tin chi tiết" not in values[1]
        ):
            return _fail(
                capture_ref, "SEM_SEED2_VISIBLE_CLAIM_UNVERIFIED", "Visible claim mismatch"
            )
        anchors = [n for n in _nodes(visible[0]) if n.tag == "a"]
        if len(anchors) != 1 or anchors[0] not in list(_nodes(lines[1])):
            return _fail(capture_ref, "SEM_SEED2_ISSUER_LINK_UNVERIFIED", "Link count changed")
        target = urlsplit(anchors[0].attrs.get("href", ""))
        if (
            target.scheme != "https"
            or target.hostname != "hust.edu.vn"
            or not target.path.endswith(
                "/thong-bao-chuong-trinh-hoc-bong-va-trao-doi-giao-duc-vi-phat-trien-"
                "giai-doan-2-seed-2-2026-2027-653412.html"
            )
        ):
            return _fail(capture_ref, "SEM_SEED2_ISSUER_LINK_UNVERIFIED", "Link target changed")
        visible_text = _normalized_visible(
            _text(visible[0], _original_path(visible[0]), capture_ref, [])
        )
        if visible_text != _normalized_visible(" ".join(values)):
            return _fail(capture_ref, "SEM_SEED2_VISIBLE_TEXT_LOSS", "Some article text omitted")
        blocks = [
            BlockDraft(
                kind=BlockKind.HEADING,
                text=title,
                locator=HtmlLocator(
                    element_path=_original_path(titles[0]), capture_ref=capture_ref
                ),
            )
        ]
        for node, value in zip(lines, values, strict=True):
            blocks.append(
                BlockDraft(
                    kind=BlockKind.PARAGRAPH,
                    text=value,
                    locator=HtmlLocator(
                        element_path=_original_path(node), capture_ref=capture_ref
                    ),
                )
            )
        return Extraction(blocks=blocks)
