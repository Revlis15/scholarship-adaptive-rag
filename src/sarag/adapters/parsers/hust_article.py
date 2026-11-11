"""Opt-in scoped HTML parsers for the two verified HUST V2.2 publisher layouts.

These adapters use the ORIGINAL DOM and preserve full element paths. A missing or
ambiguous article root fails closed. The generic V2.1 parser is unchanged.
The output is staging evidence only, never corpus admission.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections import Counter, defaultdict

from sarag.contracts.locators import HtmlChildSpanLocator, HtmlLocator
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.ports import BlockDraft, Extraction
from sarag.domain.knowledge.table_structure import apply_declarations

from .html import _DROP, _injected, _Node, _text, _TreeBuilder
from .html_tables import StructuredHtmlParserAdapter, _rows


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

    def _prepare_target(self, target: _Node, capture_ref: str) -> str | None:
        """Optional source-specific DOM cut-off BEFORE block construction."""
        return None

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
        guard_failure = self._prepare_target(target, capture_ref)
        if guard_failure is not None:
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code=guard_failure,
                        severity=Severity.CRITICAL,
                        message="Verified publisher policy boundary missing or unsafe",
                        locator=HtmlLocator(
                            element_path=_original_path(target), capture_ref=capture_ref
                        ),
                    )
                ],
            )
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
        elif child.tag in {"br", "span", "a", "b", "i", "strong", "em"} and not _injected(child):
            if start is None:
                start = index
            parts.append(" " + _text(child, parent_path, capture_ref, []) + " ")
        else:
            flush(index)
    flush(len(node.children))
    return spans


def _matching_child_slices(
    node: _Node, parent_path: str, capture_ref: str, block_text: str
) -> list[tuple[int, int]]:
    """Find minimal exact child slices, not substring positions in a parent.

    This also handles a source-specific DOM cut at a contact marker where an
    otherwise continuous loose-text run is intentionally shortened. If two
    disjoint slices have the same exact text, the caller MUST keep HOLD.
    """
    candidates: list[tuple[int, int]] = []
    for start, end, _ in _direct_loose_ranges(node, parent_path, capture_ref):
        # A bounded per-parent search avoids quadratic publisher HTML growth.
        if end - start > 128:
            continue
        fragments = [
            child if isinstance(child, str) else _text(child, parent_path, capture_ref, [])
            for child in node.children[start:end]
        ]
        for a in range(len(fragments)):
            for b in range(a + 1, len(fragments) + 1):
                if _normalized_visible(" ".join(fragments[a:b])) == block_text:
                    candidates.append((start + a, start + b))
    if not candidates:
        return []
    shortest = min(end - start for start, end in candidates)
    return [(start, end) for start, end in candidates if end - start == shortest]


def _distinct_following_lists(
    node: _Node, spans: list[tuple[int, int]], path: str, capture_ref: str
) -> bool:
    """Prove repeated labels introduce disjoint and different original source lists.

    Plain-text duplicate runs stay CRITICAL HOLD. Distinct evidence lists after
    each occurrence permit an exact ordered span-to-label correspondence.
    """
    evidence: list[str] = []
    for _, end in spans:
        next_child = next(
            (
                item
                for item in node.children[end:]
                if not (isinstance(item, str) and not item.strip())
            ),
            None,
        )
        if not isinstance(next_child, _Node) or next_child.tag not in {"ul", "ol"}:
            return False
        actual = _normalized_visible(_text(next_child, path, capture_ref, []))
        if not actual:
            return False
        evidence.append(actual)
    return len(set(evidence)) == len(spans)


def resolve_html_child_span(node: _Node, locator: HtmlChildSpanLocator) -> str | None:
    """Verify child indexes and original decoded text against immutable digest.

    The caller must first resolve locator.element_path on the SAME original
    raw bytes and confirm locator.capture_ref equals the pinned raw SHA.
    """
    if locator.child_end > len(node.children):
        return None
    subset = node.children[locator.child_start : locator.child_end]
    if any(
        isinstance(child, _Node)
        and (child.tag not in {"br", "span", "a", "b", "i", "strong", "em"} or _injected(child))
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

    parser_version = "6"  # verified duplicate child spans and original tbody row paths

    def _table(
        self,
        node: _Node,
        path: str,
        sections: list[str],
        capture_ref: str,
        blocks: list[BlockDraft],
        findings: list[Finding],
    ) -> None:
        """Repair staging-only synthetic /tr paths when real tbody nodes exist.

        The V2.1 structured parser is untouched. Each emitted row is cited as its
        exact original DOM text and path, without synthetic pipe characters.
        """
        start = len(blocks)
        super()._table(node, path, sections, capture_ref, blocks, findings)
        made = blocks[start:]
        if not made or not all(
            block.kind is BlockKind.PARAGRAPH
            and isinstance(block.locator, HtmlLocator)
            and block.locator.element_path.startswith(path + "/tr[")
            for block in made
        ):
            return
        rows = _rows(node)
        if len(rows) != len(made):
            findings.append(
                Finding(
                    code="HTML_ROW_ORIGIN_MAPPING_UNVERIFIED",
                    severity=Severity.CRITICAL,
                    message="Cannot map every emitted table row to an original DOM row",
                    locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                )
            )
            return
        for index, row in enumerate(rows):
            row_path = _original_path(row)
            original = _normalized_visible(_text(row, row_path, capture_ref, []))
            if not original:
                findings.append(
                    Finding(
                        code="HTML_ROW_ORIGIN_MAPPING_UNVERIFIED",
                        severity=Severity.CRITICAL,
                        message="Original DOM table row has no visible text",
                        locator=HtmlLocator(element_path=row_path, capture_ref=capture_ref),
                    )
                )
                continue
            blocks[start + index] = made[index].model_copy(
                update={
                    "text": original,
                    "locator": HtmlLocator(element_path=row_path, capture_ref=capture_ref),
                }
            )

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
        # Cite repeated labels only if every emitted occurrence maps one-to-one
        # onto non-overlapping original-DOM child spans in source order.
        repeats = Counter(
            (b.locator.element_path, _normalized_visible(b.text))
            for b in extracted.blocks
            if b.kind in {BlockKind.PARAGRAPH, BlockKind.HEADING, BlockKind.FOOTNOTE}
            and isinstance(b.locator, HtmlLocator)
        )
        seen: dict[tuple[str, str], int] = defaultdict(int)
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
            node_text = _normalized_visible(_text(node, locator.element_path, capture_ref, []))
            block_text = _normalized_visible(block.text)
            if node_text != block_text:
                candidates = _matching_child_slices(
                    node, locator.element_path, capture_ref, block_text
                )
                # A repeated label is not unique by text. Resolve its ordinal
                # only when there is a complete exact original-source bijection.
                exact: tuple[int, int] | None = None
                if len(candidates) == 1:
                    exact = candidates[0]
                elif len(candidates) > 1:
                    ordered = sorted(candidates)
                    key = (locator.element_path, block_text)
                    if (
                        repeats[key] == len(ordered)
                        and all(
                            ordered[i][1] <= ordered[i + 1][0]
                            for i in range(len(ordered) - 1)
                        )
                        and _distinct_following_lists(
                            node, ordered, locator.element_path, capture_ref
                        )
                    ):
                        ordinal = seen[key]
                        seen[key] += 1
                        exact = ordered[ordinal]
                if exact is not None:
                    start, end = exact
                    precise = HtmlChildSpanLocator(
                        element_path=locator.element_path,
                        capture_ref=locator.capture_ref,
                        child_start=start,
                        child_end=end,
                        text_sha256=hashlib.sha256(block_text.encode("utf-8")).hexdigest(),
                    )
                    if resolve_html_child_span(node, precise) == block_text:
                        audited.append(block.model_copy(update={"locator": precise}))
                        continue
                findings.append(
                    Finding(
                        code="HTML_LOCATOR_SCOPE_OVERBROAD",
                        severity=Severity.CRITICAL,
                        message=(
                            "Original DOM has no unique exact child-span for this canonical block"
                        ),
                        locator=locator,
                    )
                )
            audited.append(block)
        return Extraction(blocks=audited, findings=findings)


class HustNewsAuditedHtmlParserAdapter(_AuditedScopedHtmlParser):
    parser_id = "hust-news-v22-audited-article-html"
    parser_version = "3"
    article_class_token = "bodytext"


class CiedArticleHtmlParserAdapter(_AuditedScopedHtmlParser):
    """CIED SEOULTECH source article body: source role remains C1 supporting."""

    parser_id = "cied-v22-scholarship-article-html"
    parser_version = "3"
    article_class_token = "entry-content"


class FamiArticleHtmlParserAdapter(_AuditedScopedHtmlParser):
    """HUST FaMI article body, never navigation or unrelated scholarship lists."""

    parser_id = "hust-fami-v22-scholarship-article-html"
    parser_version = "3"
    article_class_token = "article-content"


class SoonGilYoon2026PolicyHtmlParserAdapter(HustNewsAuditedHtmlParserAdapter):
    """Source-bound, fail-closed exclusion of the staff contact section.

    The published article has adjacent scholarship deadline and contact
    text inside one loose-parent block. Remove contact children from the
    *ephemeral DOM* before walking it; never edit archived HTML bytes.
    """

    parser_id = "hust-soon-gil-yoon-2026-policy"
    parser_version = "4"

    def _prepare_target(self, target: _Node, capture_ref: str) -> str | None:
        marker_indices = [
            index
            for index, child in enumerate(target.children)
            if isinstance(child, _Node)
            and child.tag == "strong"
            and "Thắc mắc liên hệ" in _text(child, _original_path(child), capture_ref, [])
        ]
        if len(marker_indices) != 1:
            return "HUST_CONTACT_BOUNDARY_UNVERIFIED"
        cutoff = marker_indices[0]
        public_part = _normalized_visible(
            " ".join(
                child
                if isinstance(child, str)
                else _text(child, _original_path(child), capture_ref, [])
                for child in target.children[:cutoff]
            )
        )
        if not all(
            term in public_part for term in ("Số lượng", "Điều kiện", "Hạn đăng ký", "03/11/2026")
        ):
            return "HUST_CONTACT_BOUNDARY_UNVERIFIED"
        target.children = target.children[:cutoff]
        return None

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        extracted = super().extract(data, capture_ref=capture_ref)
        if not extracted.blocks:
            return extracted
        text = _normalized_visible(" ".join(block.text for block in extracted.blocks))
        if (
            not all(term in text for term in ("7 suất", "Vi điện tử", "03/11/2026"))
            or "Thắc mắc liên hệ" in text
            or "SĐT:" in text
            or "Email:" in text
        ):
            return Extraction(
                blocks=[],
                findings=[
                    Finding(
                        code="HUST_CONTACT_PRIVACY_GUARD",
                        severity=Severity.CRITICAL,
                        message="Unsafe contacts or missing scholarship terms in policy extraction",
                        locator=HtmlLocator(element_path="/", capture_ref=capture_ref),
                    )
                ],
            )
        return extracted
