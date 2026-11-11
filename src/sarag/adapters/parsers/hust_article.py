"""Opt-in scoped HTML parsers for the two verified HUST V2.2 publisher layouts.

These adapters use the ORIGINAL DOM and preserve full element paths. A missing or
ambiguous article root fails closed. The generic V2.1 parser is unchanged.
The output is staging evidence only, never corpus admission.
"""

from __future__ import annotations

import hashlib
import unicodedata

from sarag.contracts.locators import HtmlChildSpanLocator, HtmlLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import apply_declarations

from .html import _DROP, _injected, _Node, _text, _TreeBuilder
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

    def _policy_prefixes(self, target: _Node) -> list[str]:
        """Explicit document regions to retain; generic subclasses keep the whole root."""
        return [_original_path(target)]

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
        prefixes = self._policy_prefixes(target)
        if not prefixes:
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="HUST_POLICY_REGION_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="Publisher policy section markers missing or ambiguous",
                        locator=HtmlLocator(
                            element_path=_original_path(target), capture_ref=capture_ref
                        ),
                    )
                ],
            )
        blocks: list[BlockDraft] = []
        findings: list[Finding] = []
        self._walk(target, _original_path(target), [], capture_ref, blocks, findings)

        def within(path: str) -> bool:
            return any(path == prefix or path.startswith(prefix + "/") for prefix in prefixes)

        blocks = [
            b
            for b in blocks
            if isinstance(b.locator, HtmlLocator) and within(b.locator.element_path)
        ]
        findings = [
            f
            for f in findings
            if f.locator is None
            or (isinstance(f.locator, HtmlLocator) and within(f.locator.element_path))
        ]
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


class SoictStp2026PolicyHtmlParserAdapter(SoictArticleHtmlParserAdapter):
    """Only the 2026 second-call scholarship paragraphs, not recruiter contact or site news."""

    parser_id = "hust-soict-stp-2026-master-policy"
    parser_version = "1"

    def _policy_prefixes(self, target: _Node) -> list[str]:
        direct = [c for c in target.children if isinstance(c, _Node)]
        texts = [_text(c, _original_path(c), "policy-probe", []) for c in direct]
        intro = [
            i
            for i, c in enumerate(direct)
            if c.tag == "p" and "Samsung STP" in texts[i] and "IT3680" in texts[i]
        ]
        heading = [
            i
            for i, c in enumerate(direct)
            if c.tag == "h2" and "Thông tin học bổng thạc sĩ Samsung STP" in texts[i]
        ]
        calls = [
            i
            for i, c in enumerate(direct)
            if c.tag == "ul" and "6.000 USD" in texts[i] and "18/10/2026" in texts[i]
        ]
        if len(intro) != 1 or len(heading) != 1 or len(calls) != 1:
            return []
        if not intro[0] < heading[0] < calls[0]:
            return []
        return [_original_path(direct[i]) for i in (intro[0], heading[0], calls[0])]


class HustLgdTrack2026PolicyHtmlParserAdapter(HustNewsArticleHtmlParserAdapter):
    """Only LGD Track scholarship body, not the Nov-13 company-visit registration."""

    parser_id = "hust-lgd-track-2026-scholarship-policy"
    parser_version = "1"

    def _policy_prefixes(self, target: _Node) -> list[str]:
        matches = []
        for child in target.children:
            if not isinstance(child, _Node) or child.tag != "div":
                continue
            text = _text(child, _original_path(child), "policy-probe", []).casefold()
            if "cơ hội học bổng lgd track 2026" in text and "50 triệu" in text:
                matches.append(child)
        return [_original_path(matches[0])] if len(matches) == 1 else []


def _normalized_visible(value: str) -> str:
    """Unicode-NFC, whitespace-collapsed text used by the HTML block walker."""
    return unicodedata.normalize("NFC", " ".join(value.split()))


def _direct_loose_ranges(
    node: _Node, parent_path: str, capture_ref: str
) -> list[tuple[int, int, str]]:
    """The exact direct-child runs that the V2 HTML walker can emit as loose text.

    Indexes address original HTMLParser children, including decoded text nodes
    and inline element subtrees. Non-inline elements terminate a loose run;
    a source-specific citation must never silently include adjacent lists or
    paragraphs. No fuzzy substring matching is used.
    """
    spans: list[tuple[int, int, str]] = []
    start: int | None = None
    parts: list[str] = []

    def flush(end: int) -> None:
        nonlocal start
        text = _normalized_visible(" ".join(parts))
        if start is not None and text:
            spans.append((start, end, text))
        parts.clear()
        start = None

    for index, child in enumerate(node.children):
        if isinstance(child, str):
            if start is None:
                start = index
            parts.append(child)
        elif (
            child.tag in {"br", "span", "a", "b", "i", "strong", "em"}
            and not _injected(child)
        ):
            if start is None:
                start = index
            parts.append(" " + _text(child, parent_path, capture_ref, []) + " ")
        else:
            flush(index)
    flush(len(node.children))
    return spans


def resolve_html_child_span(
    node: _Node, locator: HtmlChildSpanLocator
) -> str | None:
    """Verify child indexes and original decoded text against immutable digest.

    The caller must first resolve locator.element_path on the SAME original
    raw bytes and confirm locator.capture_ref equals the pinned raw SHA.
    """
    if locator.child_end > len(node.children):
        return None
    subset = node.children[locator.child_start : locator.child_end]
    if any(
        isinstance(child, _Node)
        and (child.tag not in {"br", "span", "a", "b", "i", "strong", "em"}
             or _injected(child))
        for child in subset
    ):
        return None
    text = _normalized_visible(
        " ".join(
            child
            if isinstance(child, str)
            else _text(child, locator.element_path, locator.capture_ref, [])
            for child in subset
        )
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return text if text and digest == locator.text_sha256 else None


class _AuditedScopedHtmlParser(_ScopedHustHtmlParser):
    """C2 staging: cite original direct-child spans; HOLD when no exact range exists.

    A path resolving to a parent with additional surrounding text is not a
    claim-specific citation even when its substring appears in that element.
    New child-span locators are exact, SHA-verified and typed. Legacy
    HtmlLocator values, parser identities and V2.1 semantics are unchanged.
    """

    parser_version = "4"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        extracted = super().extract(data, capture_ref=capture_ref)
        if not extracted.blocks:
            return extracted
        tree = _TreeBuilder()
        tree.feed(data.decode("utf-8-sig"))
        tree.close()
        by_path: dict[str, _Node] = {}

        def visit(node: _Node) -> None:
            for child in node.children:
                if not isinstance(child, _Node):
                    continue
                by_path[_original_path(child)] = child
                visit(child)

        visit(tree.root)
        findings = list(extracted.findings)
        audited: list[BlockDraft] = []
        for block in extracted.blocks:
            if block.kind not in {BlockKind.PARAGRAPH, BlockKind.HEADING, BlockKind.FOOTNOTE}:
                audited.append(block)
                continue
            locator = block.locator
            if not isinstance(locator, HtmlLocator):
                audited.append(block)
                continue
            node = by_path.get(locator.element_path)
            if node is None:
                findings.append(
                    Finding(
                        code="HTML_LOCATOR_NOT_RESOLVED",
                        severity=Severity.CRITICAL,
                        message="Canonical block path cannot be resolved in original publisher DOM",
                        locator=locator,
                    )
                )
                audited.append(block)
                continue
            node_text = _normalized_visible(
                _text(node, locator.element_path, capture_ref, [])
            )
            block_text = _normalized_visible(block.text)
            if node_text != block_text:
                candidates = [
                    (start, end)
                    for start, end, text in _direct_loose_ranges(
                        node, locator.element_path, capture_ref
                    )
                    if text == block_text
                ]
                if len(candidates) == 1:
                    start, end = candidates[0]
                    precise = HtmlChildSpanLocator(
                        element_path=locator.element_path,
                        capture_ref=locator.capture_ref,
                        child_start=start,
                        child_end=end,
                        text_sha256=hashlib.sha256(
                            block_text.encode("utf-8")
                        ).hexdigest(),
                    )
                    if resolve_html_child_span(node, precise) == block_text:
                        audited.append(
                            block.model_copy(update={"locator": precise})
                        )
                        continue
                findings.append(
                    Finding(
                        code="HTML_LOCATOR_SCOPE_OVERBROAD",
                        severity=Severity.CRITICAL,
                        message=(
                            "Original DOM has no unique exact child-span "
                            "for this canonical block"
                        ),
                        locator=locator,
                    )
                )
            audited.append(block)
        return Extraction(blocks=audited, findings=findings)


class HustNewsAuditedHtmlParserAdapter(_AuditedScopedHtmlParser):
    parser_id = "hust-news-v22-audited-article-html"
    parser_version = "1"
    article_class_token = "bodytext"


class CiedArticleHtmlParserAdapter(_AuditedScopedHtmlParser):
    """CIED SEOULTECH source article body: source role remains C1 supporting."""

    parser_id = "cied-v22-scholarship-article-html"
    parser_version = "1"
    article_class_token = "entry-content"


class FamiArticleHtmlParserAdapter(_AuditedScopedHtmlParser):
    """HUST FaMI article body, never navigation or unrelated scholarship lists."""

    parser_id = "hust-fami-v22-scholarship-article-html"
    parser_version = "1"
    article_class_token = "article-content"


class SoonGilYoon2026PolicyHtmlParserAdapter(HustNewsAuditedHtmlParserAdapter):
    """Exclude source-verified staff contacts without erasing scholarship rules.

    The source's contact heading is a structural cut-off. Missing, repeated
    or reordered markers fail closed; no phone or private email enters a
    canonical block. This is confined to the audited V22G-005 candidate.
    """

    parser_id = "hust-soon-gil-yoon-2026-policy"
    parser_version = "1"

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        tree = _TreeBuilder()
        tree.feed(data.decode("utf-8-sig"))
        tree.close()
        roots: list[_Node] = []

        def visit(node: _Node) -> None:
            for child in node.children:
                if not isinstance(child, _Node):
                    continue
                if child.tag == "div" and "bodytext" in child.attrs.get("class", "").split():
                    roots.append(child)
                visit(child)

        visit(tree.root)

        def deny(code: str) -> Extraction:
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code=code,
                        severity=Severity.CRITICAL,
                        message="Publisher policy/contact boundary cannot be verified",
                        locator=HtmlLocator(element_path="/", capture_ref=capture_ref),
                    )
                ],
            )

        if len(roots) != 1:
            return deny("HUST_CONTACT_BOUNDARY_UNVERIFIED")
        root = roots[0]
        root_path = _original_path(root)
        markers = [
            i
            for i, child in enumerate(root.children)
            if isinstance(child, _Node)
            and child.tag == "strong"
            and "Thắc mắc liên hệ" in _text(
                child, _original_path(child), capture_ref, []
            )
        ]
        if len(markers) != 1:
            return deny("HUST_CONTACT_BOUNDARY_UNVERIFIED")
        cutoff = markers[0]
        before = _normalized_visible(
            " ".join(
                child if isinstance(child, str)
                else _text(child, _original_path(child), capture_ref, [])
                for child in root.children[:cutoff]
            )
        )
        if not all(
            token in before
            for token in ("Số lượng", "Điều kiện", "Hạn đăng ký", "03/11/2026")
        ):
            return deny("HUST_CONTACT_BOUNDARY_UNVERIFIED")

        extracted = super().extract(data, capture_ref=capture_ref)
        safe: list[BlockDraft] = []
        for block in extracted.blocks:
            loc = block.locator
            if not isinstance(loc, HtmlLocator):
                return deny("HUST_CONTACT_LOCATOR_UNVERIFIED")
            if loc.element_path == root_path:
                if not isinstance(loc, HtmlChildSpanLocator):
                    return deny("HUST_CONTACT_LOCATOR_UNVERIFIED")
                if loc.child_start >= cutoff:
                    continue
                if loc.child_end > cutoff:
                    return deny("HUST_CONTACT_LOCATOR_UNVERIFIED")
                safe.append(block)
                continue
            indices = [
                i
                for i, child in enumerate(root.children)
                if isinstance(child, _Node)
                and (
                    loc.element_path == _original_path(child)
                    or loc.element_path.startswith(_original_path(child) + "/")
                )
            ]
            if len(indices) != 1:
                return deny("HUST_CONTACT_LOCATOR_UNVERIFIED")
            if indices[0] < cutoff:
                safe.append(block)

        body = _normalized_visible(" ".join(block.text for block in safe))
        if (
            not all(token in body for token in ("7 suất", "03/11/2026", "Vi điện tử"))
            or "Thắc mắc liên hệ" in body
            or "SĐT:" in body
            or "Email:" in body
        ):
            return deny("HUST_CONTACT_PRIVACY_GUARD")
        # No cross-source contact numbers are logged or retained in this
        # sanitized output; unrelated upstream QA findings still propagate.
        return Extraction(blocks=safe, findings=extracted.findings)
