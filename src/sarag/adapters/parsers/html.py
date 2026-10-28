"""HTML parser adapter (stdlib): sanitised DOM -> heading/paragraph/list blocks.

Scripts, styles and browser-extension injected elements are removed and reported, so
injected text can never reach the knowledge base (T32). HTML tables are not flattened:
they raise a CRITICAL finding until a structured HTML table parser exists.
"""

from __future__ import annotations

from html.parser import HTMLParser

from sarag.contracts.ids import content_id
from sarag.contracts.locators import HtmlLocator
from sarag.domain.knowledge.footnotes import note_marker
from sarag.domain.knowledge.models import BlockKind, Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import BlockDraft, Extraction

PARSER_ID = "stdlib-html-structured"
PARSER_VERSION = "1"

_VOID = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "source",
    "track",
    "wbr",
}
_DROP = {"script", "style", "noscript", "template", "iframe", "head"}
_EXTENSION_SCHEMES = ("chrome-extension://", "moz-extension://", "safari-web-extension://")
_HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


class _Node:
    def __init__(self, tag: str, attrs: dict[str, str], parent: _Node | None) -> None:
        self.tag = tag
        self.attrs = attrs
        self.parent = parent
        self.children: list[_Node | str] = []
        self.path = ""


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = _Node("#root", {}, None)
        self.current = self.root

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = _Node(tag, {k: v or "" for k, v in attrs}, self.current)
        self.current.children.append(node)
        if tag not in _VOID:
            self.current = node

    def handle_endtag(self, tag: str) -> None:
        node: _Node | None = self.current
        while node is not None and node.tag != tag:
            node = node.parent
        if node is not None and node.parent is not None:
            self.current = node.parent

    def handle_data(self, data: str) -> None:
        self.current.children.append(data)


def _text(node: _Node | str) -> str:
    if isinstance(node, str):
        return node
    return " ".join(" ".join(_text(c) for c in node.children).split())


def _injected(node: _Node) -> bool:
    return any(v.startswith(_EXTENSION_SCHEMES) for v in node.attrs.values())


class HtmlParserAdapter:
    parser_id = PARSER_ID
    parser_version = PARSER_VERSION
    mimes = frozenset({"text/html"})

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "options": {},
                "text_normalization": TEXT_NORMALIZATION,
            },
        )

    def sniff(self, data: bytes) -> bool:
        head = data.lstrip(b"\xef\xbb\xbf \t\r\n")[:64].lower()
        return head.startswith((b"<!doctype html", b"<html"))

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        builder = _TreeBuilder()
        builder.feed(data.decode("utf-8"))
        builder.close()
        blocks: list[BlockDraft] = []
        findings: list[Finding] = []
        self._walk(builder.root, "", [], capture_ref, blocks, findings)
        return Extraction(blocks=blocks, findings=findings)

    def _walk(
        self,
        node: _Node,
        path: str,
        sections: list[str],
        capture_ref: str,
        blocks: list[BlockDraft],
        findings: list[Finding],
    ) -> None:
        counts: dict[str, int] = {}
        loose: list[str] = []

        def emit_loose() -> None:
            text = " ".join(" ".join(loose).split())
            loose.clear()
            if text:
                self._emit(BlockKind.PARAGRAPH, text, path or "/", sections, capture_ref, blocks)

        for child in node.children:
            if isinstance(child, str):
                loose.append(child)
                continue
            counts[child.tag] = counts.get(child.tag, 0) + 1
            child_path = f"{path}/{child.tag}[{counts[child.tag]}]"
            if child.tag in _DROP:
                continue
            if _injected(child):
                findings.append(
                    Finding(
                        code="INJECTED_CONTENT_REMOVED",
                        severity=Severity.WARN,
                        message="browser-extension element removed from clean content",
                        locator=HtmlLocator(element_path=child_path, capture_ref=capture_ref),
                    )
                )
                continue
            if child.tag in _HEADINGS:
                emit_loose()
                text = _text(child)
                level = int(child.tag[1])
                del sections[level - 1 :]
                sections.append(text)
                self._emit(BlockKind.HEADING, text, child_path, sections, capture_ref, blocks)
            elif child.tag == "p":
                emit_loose()
                kind = BlockKind.FOOTNOTE if note_marker(_text(child)) else BlockKind.PARAGRAPH
                self._emit(kind, _text(child), child_path, sections, capture_ref, blocks)
            elif child.tag in {"ul", "ol"}:
                emit_loose()
                items = [
                    _text(li)
                    for li in child.children
                    if isinstance(li, _Node) and li.tag == "li" and not _injected(li)
                ]
                text = "\n".join(f"- {i}" for i in items if i)
                self._emit(BlockKind.LIST, text, child_path, sections, capture_ref, blocks)
            elif child.tag == "table":
                emit_loose()
                findings.append(
                    Finding(
                        code="HTML_TABLE_UNSUPPORTED",
                        severity=Severity.CRITICAL,
                        message="HTML table structure not supported by this parser version",
                        locator=HtmlLocator(element_path=child_path, capture_ref=capture_ref),
                    )
                )
            elif child.tag in {"br", "span", "a", "b", "i", "strong", "em"}:
                loose.append(" " + _text(child) + " ")
            else:
                emit_loose()
                self._walk(child, child_path, sections, capture_ref, blocks, findings)
        emit_loose()

    @staticmethod
    def _emit(
        kind: BlockKind,
        text: str,
        path: str,
        sections: list[str],
        capture_ref: str,
        blocks: list[BlockDraft],
    ) -> None:
        if kind is not BlockKind.LIST and not text:
            return
        blocks.append(
            BlockDraft(
                kind=kind,
                text=text,
                locator=HtmlLocator(element_path=path, capture_ref=capture_ref),
                section_path=list(sections) or None,
            )
        )
