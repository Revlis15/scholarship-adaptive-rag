"""V2.2 staging-only source-bound ASPX, CTT and NextData evidence adapters.

All output remains technical evidence, not a publication decision. Roots and
embedded data are checked against the immutable original source, and unrelated
panels, footer, suggested programmes and state blobs are excluded.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from typing import Any

from sarag.contracts.ids import content_id
from sarag.contracts.locators import HtmlChildSpanLocator, HtmlLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

from .html import _DROP, _Node, _text, _TreeBuilder
from .html_tables import StructuredHtmlParserAdapter
from .hust_article import (
    _AuditedScopedHtmlParser,
    _normalized_visible,
    _original_path,
    resolve_html_child_span,
)


def _tree(raw: bytes) -> _Node:
    document = _TreeBuilder()
    document.feed(raw.decode("utf-8-sig"))
    document.close()
    return document.root


def _nodes(root: _Node) -> Iterable[_Node]:
    for child in root.children:
        if isinstance(child, _Node) and child.tag not in _DROP:
            yield child
            yield from _nodes(child)


def _fail(capture_ref: str, code: str, message: str) -> Extraction:
    return Extraction(
        blocks=[],
        findings=[
            Finding(
                code=code,
                severity=Severity.CRITICAL,
                message=message,
                locator=HtmlLocator(element_path="/", capture_ref=capture_ref),
            )
        ],
    )


class _BoundedHtmlParser(StructuredHtmlParserAdapter):
    parser_version = "1"

    def __init__(self) -> None:
        super().__init__()

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def _walk_selected(self, nodes: list[_Node], capture_ref: str) -> Extraction:
        blocks: list[BlockDraft] = []
        findings: list[Finding] = []
        for node in nodes:
            path = _original_path(node)
            if node.tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                blocks.append(
                    BlockDraft(
                        kind=BlockKind.HEADING,
                        text=_text(node, path, capture_ref, []),
                        locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                    )
                )
            else:
                self._walk(node, path, [], capture_ref, blocks, findings)
        if not blocks:
            return _fail(
                capture_ref,
                "V22_BOUND_SOURCE_EMPTY",
                "Verified article has no policy blocks",
            )
        return Extraction(blocks=blocks, findings=findings)


class HustAsPxArticleParserAdapter(_BoundedHtmlParser):
    parser_id = "hust-aspx-v22-article-scoped"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        nodes = list(_nodes(_tree(data)))
        title = [n for n in nodes if n.attrs.get("id") == "MainContent_ctl00_ctl00_lblName"]
        body = [n for n in nodes if n.attrs.get("id") == "MainContent_ctl00_ctl00_lblPageContent"]
        if len(title) != 1 or len(body) != 1 or not _text(title[0], "", capture_ref, []):
            return _fail(
                capture_ref,
                "ASPX_POLICY_ROOT_UNVERIFIED",
                "ASPX title/body selectors changed",
            )
        # These are the publisher's exact article fields; siblings such as
        # related-news lists, navigation tables and attachment widgets are excluded.
        result = self._walk_selected([body[0]], capture_ref)
        if not result.blocks:
            return result
        return Extraction(
            blocks=[
                BlockDraft(
                    kind=BlockKind.HEADING,
                    text=_text(title[0], _original_path(title[0]), capture_ref, []),
                    locator=HtmlLocator(
                        element_path=_original_path(title[0]), capture_ref=capture_ref
                    ),
                ),
                *result.blocks,
            ],
            findings=result.findings,
        )



class HustAsPxNestedPhdPolicyParserAdapter(_BoundedHtmlParser):
    """Keep each original ASPX paragraph for the Hanoi PhD funding news item.

    The original issuer snapshot contains a nested paragraph wrapper whose
    descendant paragraphs are not separate blocks in the generic HTML walker.
    Only one source-ID can select this parser in the staging registry. Reject
    document-shape changes instead of silently mis-citing a 1,294-char block.
    This checks structure, never audience eligibility or C1 admission.
    """

    parser_id = "hust-aspx-v22-phd-nested-paragraphs"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        nodes = list(_nodes(_tree(data)))
        titles = [
            node for node in nodes if node.attrs.get("id") == "MainContent_ctl00_ctl00_lblName"
        ]
        bodies = [
            node
            for node in nodes
            if node.attrs.get("id") == "MainContent_ctl00_ctl00_lblPageContent"
        ]
        if len(titles) != 1 or len(bodies) != 1:
            return _fail(capture_ref, "ASPX_PHD_ROOT_UNVERIFIED", "Title/body fields not unique")
        title = _normalized_visible(
            _text(titles[0], _original_path(titles[0]), capture_ref, [])
        )
        if "Hà Nội" not in title or "nghiên cứu sinh" not in title.casefold():
            return _fail(capture_ref, "ASPX_PHD_ISSUE_UNVERIFIED", "Wrong source title or cycle")

        # A very specific invalid-but-preserved ASP.NET DOM: a blank leading
        # <p>, followed by a <p> wrapper containing 6 real paragraphs and an
        # ordered list of two document references. Counts may change in a later
        # publisher snapshot: that must trigger source-bound QA, not fallback.
        body = bodies[0]
        if any(isinstance(child, str) and child.strip() for child in body.children):
            return _fail(capture_ref, "ASPX_PHD_OUTER_LOOSE_TEXT", "Outer policy text unlocated")
        direct = [child for child in body.children if isinstance(child, _Node)]
        if len(direct) != 2 or any(child.tag != "p" for child in direct):
            return _fail(capture_ref, "ASPX_PHD_BODY_SHAPE_UNVERIFIED", "Body changed")
        if _normalized_visible(_text(direct[0], _original_path(direct[0]), capture_ref, [])):
            return _fail(capture_ref, "ASPX_PHD_LEADING_TEXT_UNVERIFIED", "Leading policy omitted")
        wrapper = direct[1]
        parts: list[_Node] = []
        paragraph_count = 0
        list_count = 0
        for child in wrapper.children:
            if isinstance(child, str):
                if child.strip():
                    return _fail(
                        capture_ref, "ASPX_PHD_LOOSE_TEXT_UNVERIFIED", "Unlocated body text"
                    )
                continue
            if child.tag not in {"p", "ol"}:
                return _fail(capture_ref, "ASPX_PHD_CHILD_SHAPE_UNVERIFIED", "Unexpected node")
            if child.tag == "p":
                paragraph_count += 1
                parts.append(child)
                continue
            list_count += 1
            list_items = [item for item in child.children if isinstance(item, _Node)]
            if not list_items or any(item.tag != "li" for item in list_items):
                return _fail(capture_ref, "ASPX_PHD_LIST_UNVERIFIED", "Document list changed")
            if any(isinstance(item, str) and item.strip() for item in child.children):
                return _fail(capture_ref, "ASPX_PHD_LIST_UNVERIFIED", "Loose list text")
            parts.extend(list_items)

        if paragraph_count != 6 or list_count != 1 or len(parts) != 8:
            return _fail(capture_ref, "ASPX_PHD_BODY_INSUFFICIENT", "Article sections changed")
        blocks: list[BlockDraft] = [
            BlockDraft(
                kind=BlockKind.HEADING,
                text=title,
                locator=HtmlLocator(
                    element_path=_original_path(titles[0]), capture_ref=capture_ref
                ),
            )
        ]
        for node in parts:
            path = _original_path(node)
            text = _normalized_visible(_text(node, path, capture_ref, []))
            if not text:
                return _fail(capture_ref, "ASPX_PHD_EMPTY_CLAIM", "Empty policy item")
            blocks.append(
                BlockDraft(
                    kind=BlockKind.PARAGRAPH,
                    text=text,
                    locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                )
            )
        parent_text = _normalized_visible(_text(wrapper, _original_path(wrapper), capture_ref, []))
        if parent_text != _normalized_visible(" ".join(block.text for block in blocks[1:])):
            return _fail(capture_ref, "ASPX_PHD_TEXT_LOSS", "Claim text differs from original")
        return Extraction(blocks=blocks)


class HustCttArticleParserAdapter(_BoundedHtmlParser):
    """HUST CTT article with exact source child spans between original <br> tags.

    A broad enclosing paragraph is never issued as a citation. Only a unique
    verified inner span can be split into original half-open child-index ranges.
    The complete article body text must be preserved, otherwise fail closed.
    """

    parser_id = "hust-ctt-v22-notice-scoped"
    parser_version = "2"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        nodes = list(_nodes(_tree(data)))
        titles = [
            n
            for n in nodes
            if n.tag == "h3"
            and "Trần Đại Nghĩa" in _text(n, "", capture_ref, [])
            and "2026-2027" in _text(n, "", capture_ref, [])
        ]
        if len(titles) != 1 or titles[0].parent is None:
            return _fail(capture_ref, "CTT_POLICY_ROOT_UNVERIFIED", "No unique CTT heading")
        siblings = titles[0].parent.children
        following = [c for c in siblings[siblings.index(titles[0]) + 1 :] if isinstance(c, _Node)]
        if not following or following[0].tag != "div":
            return _fail(capture_ref, "CTT_POLICY_BODY_UNVERIFIED", "No adjacent body")
        body = following[0]
        if "text-align: justify" not in body.attrs.get("style", ""):
            return _fail(capture_ref, "CTT_POLICY_BODY_UNVERIFIED", "Body signature changed")
        candidates = [
            n
            for n in _nodes(body)
            if n.tag == "span"
            and sum(isinstance(c, _Node) and c.tag == "br" for c in n.children) >= 2
        ]
        if len(candidates) != 1:
            return _fail(
                capture_ref,
                "CTT_CHILDSPAN_ROOT_UNVERIFIED",
                "No unique original line-broken policy span",
            )
        original = candidates[0]
        parent_path = _original_path(original)
        visible = _normalized_visible(_text(body, _original_path(body), capture_ref, []))
        if not visible or visible != _normalized_visible(
            _text(original, parent_path, capture_ref, [])
        ):
            return _fail(
                capture_ref,
                "CTT_CHILDSPAN_BODY_MISMATCH",
                "Article body has text outside exact policy span",
            )

        fragments: list[tuple[int, int, str]] = []
        start = 0

        def flush(end: int) -> None:
            nonlocal start
            if start >= end:
                return
            selected = original.children[start:end]
            fragment = _normalized_visible(
                " ".join(
                    c if isinstance(c, str) else _text(c, parent_path, capture_ref, [])
                    for c in selected
                )
            )
            if fragment:
                fragments.append((start, end, fragment))

        for index, child in enumerate(original.children):
            if isinstance(child, _Node) and child.tag == "br":
                flush(index)
                start = index + 1
        flush(len(original.children))
        if (
            len(fragments) < 2
            or _normalized_visible(" ".join(s for _, _, s in fragments)) != visible
        ):
            return _fail(
                capture_ref,
                "CTT_CHILDSPAN_TEXT_NOT_PRESERVED",
                "Line segmentation lost or changed original text",
            )

        blocks: list[BlockDraft] = [
            BlockDraft(
                kind=BlockKind.HEADING,
                text=_normalized_visible(_text(titles[0], "", capture_ref, [])),
                locator=HtmlLocator(
                    element_path=_original_path(titles[0]), capture_ref=capture_ref
                ),
            )
        ]
        for begin, end, fragment in fragments:
            locator = HtmlChildSpanLocator(
                element_path=parent_path,
                capture_ref=capture_ref,
                child_start=begin,
                child_end=end,
                text_sha256=hashlib.sha256(fragment.encode("utf-8")).hexdigest(),
            )
            if resolve_html_child_span(original, locator) != fragment:
                return _fail(
                    capture_ref,
                    "CTT_CHILDSPAN_ORIGIN_UNVERIFIED",
                    "Original-source child span did not validate",
                )
            blocks.append(BlockDraft(kind=BlockKind.PARAGRAPH, text=fragment, locator=locator))
        return Extraction(blocks=blocks)


class CttKkhtDetail2026ParserAdapter(_BoundedHtmlParser):
    """Bounded CTT KKHT 2026.1 detail notices, never a multi-article listing.

    Only the two SHA-pinned source IDs permitted by the staging manifest may
    use this adapter. Every visible article paragraph or line has an original
    DOM path or a verified half-open direct-child span; uncertain layouts HOLD.
    This does not verify the publisher's policy, dates or C1 source role.
    """

    parser_id = "hust-ctt-kkht-2026-detail"
    parser_version = "1"
    _title_signals = (
        "Thông báo về kết quả đánh giá điều kiện được xét học bổng kỳ 2026.1",
        "Thông báo về việc điều chỉnh thời gian công bố kết quả xét cấp học bổng",
    )

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        article_roots = [
            node
            for node in _nodes(_tree(data))
            if node.tag == "div"
            and {"col-md-9", "col-xs-12"}.issubset(node.attrs.get("class", "").split())
        ]
        if len(article_roots) != 1:
            return _fail(capture_ref, "CTT_KKHT_DETAIL_ROOT_UNVERIFIED", "No unique detail root")
        root = article_roots[0]
        if any(
            node.tag == "li" and "serviceContent" in node.attrs.get("class", "").split()
            for node in _nodes(root)
        ):
            return _fail(
                capture_ref, "CTT_KKHT_LISTING_NOT_ARTICLE", "Index cards are not detail claims"
            )
        headings = [node for node in root.children if isinstance(node, _Node) and node.tag == "h3"]
        if len(headings) != 1:
            return _fail(capture_ref, "CTT_KKHT_TITLE_UNVERIFIED", "No unique direct heading")
        title = _normalized_visible(
            _text(headings[0], _original_path(headings[0]), capture_ref, [])
        )
        if not any(signal in title for signal in self._title_signals):
            return _fail(
                capture_ref, "CTT_KKHT_EDITION_UNVERIFIED", "Unexpected CTT programme or cycle"
            )

        blocks: list[BlockDraft] = []
        for child in root.children:
            if isinstance(child, str):
                if child.strip():
                    return _fail(
                        capture_ref, "CTT_KKHT_LOOSE_TEXT_UNVERIFIED", "Loose article text"
                    )
                continue
            path = _original_path(child)
            visible = _normalized_visible(_text(child, path, capture_ref, []))
            if not visible:
                continue
            if child is headings[0]:
                blocks.append(
                    BlockDraft(
                        kind=BlockKind.HEADING,
                        text=visible,
                        locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                    )
                )
                continue
            if child.tag not in {"span", "div"}:
                return _fail(
                    capture_ref, "CTT_KKHT_BODY_SHAPE_UNVERIFIED", "Unexpected article child"
                )

            candidates = [
                node
                for node in _nodes(child)
                if sum(isinstance(part, _Node) and part.tag == "br" for part in node.children) >= 2
            ]
            if len(candidates) > 1:
                return _fail(capture_ref, "CTT_KKHT_CHILDSPAN_AMBIGUOUS", "Multiple line roots")
            if not candidates:
                if any(node.tag == "br" for node in _nodes(child)):
                    return _fail(capture_ref, "CTT_KKHT_UNSPLIT_LINES", "Unverified line breaks")
                blocks.append(
                    BlockDraft(
                        kind=BlockKind.PARAGRAPH,
                        text=visible,
                        locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                    )
                )
                continue

            original = candidates[0]
            parent_path = _original_path(original)
            if visible != _normalized_visible(_text(original, parent_path, capture_ref, [])):
                return _fail(
                    capture_ref, "CTT_KKHT_CHILDSPAN_BODY_MISMATCH", "Some article text omitted"
                )
            fragments: list[tuple[int, int, str]] = []
            start = 0
            for end in range(len(original.children) + 1):
                if end < len(original.children):
                    part = original.children[end]
                    if not (isinstance(part, _Node) and part.tag == "br"):
                        continue
                if start < end:
                    fragment = _normalized_visible(
                        " ".join(
                            part
                            if isinstance(part, str)
                            else _text(part, parent_path, capture_ref, [])
                            for part in original.children[start:end]
                        )
                    )
                    if fragment:
                        fragments.append((start, end, fragment))
                start = end + 1
            if (
                len(fragments) < 2
                or _normalized_visible(" ".join(part for _, _, part in fragments)) != visible
            ):
                return _fail(
                    capture_ref, "CTT_KKHT_CHILDSPAN_TEXT_LOSS", "Claim lines not preserved"
                )
            for begin, end, fragment in fragments:
                locator = HtmlChildSpanLocator(
                    element_path=parent_path,
                    capture_ref=capture_ref,
                    child_start=begin,
                    child_end=end,
                    text_sha256=hashlib.sha256(fragment.encode("utf-8")).hexdigest(),
                )
                if resolve_html_child_span(original, locator) != fragment:
                    return _fail(
                        capture_ref,
                        "CTT_KKHT_CHILDSPAN_ORIGIN_UNVERIFIED",
                        "Claim line does not resolve to original DOM",
                    )
                blocks.append(BlockDraft(kind=BlockKind.PARAGRAPH, text=fragment, locator=locator))
        if len(blocks) < 3:
            return _fail(capture_ref, "CTT_KKHT_CONTENT_INSUFFICIENT", "No detailed notice")
        return Extraction(blocks=blocks)


_NEXT_SCRIPT = re.compile(
    r'<script\b(?=[^>]*\bid=["\\\']__NEXT_DATA__["\\\'])[^>]*>(.*?)</script\s*>',
    re.IGNORECASE | re.DOTALL,
)


def _pageprops(data: bytes, capture_ref: str) -> dict[str, Any] | None:
    html = data.decode("utf-8-sig")
    scripts = _NEXT_SCRIPT.findall(html)
    if len(scripts) != 1:
        return None
    try:
        outer = json.loads(scripts[0])
        result = outer["props"]["pageProps"]
    except (ValueError, TypeError, KeyError):
        return None
    return result if isinstance(result, dict) else None


class QldtDiscoverNusNextDataParserAdapter(_AuditedScopedHtmlParser):
    parser_id = "hust-qldt-discovernus-v22-nextdata"
    parser_version = "1"
    article_class_token = "scholarship-info-detail_content-main"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        props = _pageprops(data, capture_ref)
        selected = props.get("exchange") if props else None
        if not isinstance(selected, dict) or not isinstance(selected.get("name"), str):
            return _fail(
                capture_ref,
                "QLDT_NEXTDATA_TARGET_UNVERIFIED",
                "Missing selected exchange",
            )
        if selected["name"] != "DiscoverNUS Semester 2 AY2026-27 (Jan–May 2027)":
            return _fail(
                capture_ref,
                "QLDT_NEXTDATA_TARGET_UNVERIFIED",
                "Wrong selected exchange or edition",
            )
        # The SSR detail view is this one matching target's policy body;
        # pageProps.exchanges and the initialState cache are NEVER traversed.
        result = super().extract(data, capture_ref=capture_ref)
        if not result.blocks:
            # Real QLDT snapshot has an empty selected SSR detail root and an empty
            # pageProps.exchange.content. Other programme cards have tables, but
            # these are NOT evidence about this selected DiscoverNUS edition.
            return _fail(
                capture_ref,
                "QLDT_SELECTED_POLICY_EMPTY",
                "Selected exchange has no policy body; related programme cards are excluded",
            )
        if not any("NUS" in b.text or "Singapore" in b.text for b in result.blocks):
            return _fail(
                capture_ref,
                "QLDT_NEXTDATA_BODY_MISMATCH",
                "SSR content does not match selected exchange",
            )
        return result


class EhustScholarshipNextDataParserAdapter(_BoundedHtmlParser):
    parser_id = "hust-ehust-v22-nextdata-scholarship"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        props = _pageprops(data, capture_ref)
        selected = props.get("currentScholarship") if props else None
        if not isinstance(selected, dict):
            return _fail(
                capture_ref,
                "EHUST_NEXTDATA_TARGET_UNVERIFIED",
                "Missing selected scholarship",
            )
        name, html = selected.get("name"), selected.get("description")
        if (
            not isinstance(name, str)
            or not name.strip()
            or not isinstance(html, str)
            or not html.strip()
        ):
            return _fail(
                capture_ref,
                "EHUST_NEXTDATA_CONTENT_UNVERIFIED",
                "No public selected policy",
            )
        if name != "Học bổng Nhật Minh năm 2026":
            return _fail(
                capture_ref,
                "EHUST_NEXTDATA_EDITION_UNVERIFIED",
                "Unexpected scholarship or cycle",
            )
        # The immutable original HTML contains the JSON string at this exact
        # path. Never emit registration counts, user IDs, names or initialState.
        wrapped = "<html><body><article>" + html + "</article></body></html>"
        evidence = StructuredHtmlParserAdapter().extract(
            wrapped.encode("utf-8"), capture_ref=capture_ref
        )
        if not evidence.blocks:
            return _fail(
                capture_ref,
                "EHUST_NEXTDATA_CONTENT_UNVERIFIED",
                "Public policy yielded no blocks",
            )
        blocks = [
            BlockDraft(
                kind=BlockKind.HEADING,
                text=name,
                locator=HtmlLocator(
                    element_path="/__NEXT_DATA__/props/pageProps/currentScholarship/name",
                    capture_ref=capture_ref,
                ),
            )
        ]
        # The embedded fragment parser only emits HTML locators.
        # Reject unexpected types instead of inventing a JSON provenance path.
        if any(not isinstance(block.locator, HtmlLocator) for block in evidence.blocks):
            return _fail(
                capture_ref,
                "EHUST_NEXTDATA_LOCATOR_UNVERIFIED",
                "Unexpected embedded document locator",
            )
        blocks.extend(
            block.model_copy(
                update={
                    "locator": HtmlLocator(
                        element_path="/__NEXT_DATA__/props/pageProps/currentScholarship/description"
                        + block.locator.element_path,  # type: ignore[union-attr]
                        capture_ref=capture_ref,
                    )
                }
            )
            for block in evidence.blocks
        )
        findings = [
            f.model_copy(
                update={
                    "locator": HtmlLocator(
                        element_path="/__NEXT_DATA__/props/pageProps/currentScholarship/description"
                        + f.locator.element_path,
                        capture_ref=capture_ref,
                    )
                }
            )
            if isinstance(f.locator, HtmlLocator)
            else f
            for f in evidence.findings
        ]
        return Extraction(blocks=blocks, findings=findings)
