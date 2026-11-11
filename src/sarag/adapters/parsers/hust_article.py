"""Opt-in scoped HTML parsers for the two verified HUST V2.2 publisher layouts.

These adapters use the ORIGINAL DOM and preserve full element paths. A missing or
ambiguous article root fails closed. The generic V2.1 parser is unchanged.
The output is staging evidence only, never corpus admission.
"""

from __future__ import annotations

import hashlib

from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.models import Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import apply_declarations

from .html import _DROP, _injected, _Node, _TreeBuilder
from .html_tables import StructuredHtmlParserAdapter


def _original_path(node: _Node) -> str:
    """Generate the same sibling-index path as the original HTML block walker."""
    parts: list[str] = []
    current = node
    while current.parent is not None:
        siblings = [
            child
            for child in current.parent.children
            if isinstance(child, _Node) and child.tag == current.tag
        ]
        parts.append(f"/{current.tag}[{siblings.index(current) + 1}]")
        current = current.parent
    return "".join(reversed(parts))


class _ScopedHustHtmlParser(StructuredHtmlParserAdapter):
    """A fixed article-root class token, selected without touching raw bytes."""

    article_class_token: str

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        tree = _TreeBuilder()
        tree.feed(data.decode("utf-8-sig"))
        tree.close()
        found: list[_Node] = []

        def visit(node: _Node) -> None:
            for child in node.children:
                if not isinstance(child, _Node):
                    continue
                if child.tag in _DROP or _injected(child):
                    continue
                classes = child.attrs.get("class", "").split()
                if child.tag == "div" and self.article_class_token in classes:
                    found.append(child)
                visit(child)

        visit(tree.root)
        if len(found) != 1:
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="HUST_ARTICLE_ROOT_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="Expected exactly one verified publisher article root",
                        locator=HtmlLocator(element_path="/", capture_ref=capture_ref),
                    )
                ],
            )
        target = found[0]
        blocks: list[BlockDraft] = []
        findings: list[Finding] = []
        self._walk(target, _original_path(target), [], capture_ref, blocks, findings)
        if not blocks:
            findings.append(
                Finding(
                    code="HUST_ARTICLE_CONTENT_EMPTY",
                    severity=Severity.CRITICAL,
                    message="Verified publisher article root yielded no content blocks",
                    locator=HtmlLocator(
                        element_path=_original_path(target), capture_ref=capture_ref
                    ),
                )
            )
        return apply_declarations(
            Extraction(blocks=blocks, findings=findings),
            self._declarations,
            raw_sha256=hashlib.sha256(data).hexdigest(),
            parser_id=self.parser_id,
            parser_version=self.parser_version,
        )


class SoictArticleHtmlParserAdapter(_ScopedHustHtmlParser):
    parser_id = "hust-soict-v22-article-html"
    parser_version = "1"
    article_class_token = "entry-content"


class HustNewsArticleHtmlParserAdapter(_ScopedHustHtmlParser):
    parser_id = "hust-news-v22-article-html"
    parser_version = "1"
    article_class_token = "bodytext"
