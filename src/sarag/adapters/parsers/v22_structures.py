"""V2.2 staging-only source-bound ASPX, CTT and NextData evidence adapters.

All output remains technical evidence, not a publication decision. Roots and
embedded data are checked against the immutable original source, and unrelated
panels, footer, suggested programmes and state blobs are excluded.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from sarag.contracts.ids import content_id
from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

from .html import _DROP, _Node, _text, _TreeBuilder
from .html_tables import StructuredHtmlParserAdapter
from .hust_article import _AuditedScopedHtmlParser, _original_path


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


class HustCttArticleParserAdapter(_BoundedHtmlParser):
    parser_id = "hust-ctt-v22-notice-scoped"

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
            return _fail(
                capture_ref,
                "CTT_POLICY_ROOT_UNVERIFIED",
                "No unique CTT scholarship heading",
            )
        siblings = titles[0].parent.children
        following = [c for c in siblings[siblings.index(titles[0]) + 1 :] if isinstance(c, _Node)]
        if not following or following[0].tag != "div":
            return _fail(
                capture_ref,
                "CTT_POLICY_BODY_UNVERIFIED",
                "CTT article body not adjacent",
            )
        body = following[0]
        if "text-align: justify" not in body.attrs.get("style", ""):
            return _fail(
                capture_ref,
                "CTT_POLICY_BODY_UNVERIFIED",
                "CTT body signature changed",
            )
        result = self._walk_selected([titles[0], body], capture_ref)
        # This publisher uses a single nested span with <br> as section boundaries.
        # Do not call its enclosing paragraph a claim-specific citation.
        if result.blocks:
            result = result.model_copy(
                update={
                    "findings": [
                        *result.findings,
                        Finding(
                            code="CTT_CLAIM_GRANULARITY_UNVERIFIED",
                            severity=Severity.WARN,
                            message="CTT nested inline text has unverified claim spans",
                            locator=HtmlLocator(
                                element_path=_original_path(body), capture_ref=capture_ref
                            ),
                        ),
                    ]
                }
            )
        return result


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
        if not any(
            "NUS" in b.text or "Singapore" in b.text for b in result.blocks
        ):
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
