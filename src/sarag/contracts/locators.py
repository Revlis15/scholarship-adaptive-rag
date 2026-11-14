"""SC07 TypedLocator: PDF physical 1-based page + bounded bbox, HTML element + capture ref,
XLSX sheet/row/col. Shared by blocks (SC07), chunks (SC09) and later evidence (SC17)."""

from __future__ import annotations

import math
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt, model_validator

from sarag.contracts.ids import canonical_json

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class BBox(BaseModel):
    """PDF-space box in points, top-left origin (x0, top, x1, bottom)."""

    model_config = _FROZEN

    x0: float
    top: float
    x1: float
    bottom: float

    @model_validator(mode="after")
    def _bounded(self) -> Self:
        values = (self.x0, self.top, self.x1, self.bottom)
        if not all(math.isfinite(v) and v >= 0 for v in values):
            raise ValueError("bbox coordinates must be finite and non-negative")
        if self.x0 > self.x1 or self.top > self.bottom:
            raise ValueError("bbox must satisfy x0<=x1 and top<=bottom")
        return self

    def contains(self, other: BBox, tolerance: float = 0.5) -> bool:
        return (
            other.x0 >= self.x0 - tolerance
            and other.top >= self.top - tolerance
            and other.x1 <= self.x1 + tolerance
            and other.bottom <= self.bottom + tolerance
        )

    @staticmethod
    def union(boxes: list[BBox]) -> BBox:
        return BBox(
            x0=min(b.x0 for b in boxes),
            top=min(b.top for b in boxes),
            x1=max(b.x1 for b in boxes),
            bottom=max(b.bottom for b in boxes),
        )


class PdfLocator(BaseModel):
    model_config = _FROZEN

    kind: Literal["pdf"] = "pdf"
    page: PositiveInt
    bbox: BBox


class HtmlLocator(BaseModel):
    model_config = _FROZEN

    kind: Literal["html"] = "html"
    element_path: str = Field(min_length=1)
    capture_ref: str = Field(min_length=1)


class HtmlChildSpanLocator(BaseModel):
    """Exact contiguous direct-child span in the original HTMLParser DOM (0-based).

    Each child slot is either a decoded direct text node or a whole inline
    element subtree. The half-open interval and normalized visible-text SHA
    prevent attribution to an overbroad parent element. Only V2.2 audited
    parsers emit this type; legacy HtmlLocator JSON/IDs remain unchanged.
    """

    model_config = _FROZEN

    kind: Literal["html_child_span"] = "html_child_span"
    element_path: str = Field(min_length=1)
    capture_ref: str = Field(min_length=1)
    child_start: NonNegativeInt
    child_end: PositiveInt
    text_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def _ordered_children(self) -> HtmlChildSpanLocator:
        if self.child_end <= self.child_start:
            raise ValueError("HTML child span must have positive length")
        return self


class DocxLocator(BaseModel):
    """Physical Word document.xml body child index; never an inferred page number."""

    model_config = _FROZEN

    kind: Literal["docx"] = "docx"
    part: Literal["word/document.xml"] = "word/document.xml"
    body_block_index: PositiveInt


class XlsxLocator(BaseModel):
    model_config = _FROZEN

    kind: Literal["xlsx"] = "xlsx"
    sheet: str = Field(min_length=1)
    row: PositiveInt
    col: PositiveInt


TypedLocator = Annotated[
    PdfLocator | HtmlLocator | HtmlChildSpanLocator | DocxLocator | XlsxLocator,
    Field(discriminator="kind"),
]


def locator_within(inner: TypedLocator, outer: TypedLocator) -> bool:
    """True when ``inner`` lies entirely inside the allowlisted span ``outer``."""
    if isinstance(inner, PdfLocator) and isinstance(outer, PdfLocator):
        return inner.page == outer.page and outer.bbox.contains(inner.bbox)
    if isinstance(inner, HtmlChildSpanLocator):
        if isinstance(outer, HtmlChildSpanLocator):
            return (
                inner.capture_ref == outer.capture_ref
                and inner.element_path == outer.element_path
                and inner.child_start >= outer.child_start
                and inner.child_end <= outer.child_end
            )
        if isinstance(outer, HtmlLocator):
            return inner.capture_ref == outer.capture_ref and (
                inner.element_path == outer.element_path
                or inner.element_path.startswith(outer.element_path + "/")
            )
    if isinstance(outer, HtmlChildSpanLocator):
        # Without original DOM child indexes, an element cannot be proven
        # fully contained in a selected slice of its ancestor.
        return False
    if isinstance(inner, HtmlLocator) and isinstance(outer, HtmlLocator):
        return inner.capture_ref == outer.capture_ref and (
            inner.element_path == outer.element_path
            or inner.element_path.startswith(outer.element_path + "/")
        )
    if isinstance(inner, DocxLocator) and isinstance(outer, DocxLocator):
        return inner == outer
    if isinstance(inner, XlsxLocator) and isinstance(outer, XlsxLocator):
        return inner == outer
    return False


def canonical_locator_set(locators: list[TypedLocator]) -> list[Any]:
    """V32-04a E4/E5: complete JSON objects, exact byte-duplicates removed, sorted by the
    bytes of each element's canonical JSON. No geometric normalization."""
    encoded = {canonical_json(loc.model_dump(mode="json")): loc for loc in locators}
    return [encoded[key].model_dump(mode="json") for key in sorted(encoded)]


def locators_overlap(a: TypedLocator, b: TypedLocator) -> bool:
    """True when ``a`` and ``b`` share any content: nested HTML elements either way, PDF boxes
    on one page with a positive-area intersection, or the same XLSX cell."""
    if isinstance(a, PdfLocator) and isinstance(b, PdfLocator):
        return (
            a.page == b.page
            and min(a.bbox.x1, b.bbox.x1) > max(a.bbox.x0, b.bbox.x0)
            and min(a.bbox.bottom, b.bbox.bottom) > max(a.bbox.top, b.bbox.top)
        )
    if isinstance(a, HtmlChildSpanLocator) and isinstance(b, HtmlChildSpanLocator):
        if a.capture_ref != b.capture_ref:
            return False
        if a.element_path == b.element_path:
            return min(a.child_end, b.child_end) > max(a.child_start, b.child_start)
        # Different ancestor paths may refer to nested content; do not
        # declare them disjoint without inspecting the original DOM.
        return a.element_path.startswith(b.element_path + "/") or b.element_path.startswith(
            a.element_path + "/"
        )
    if isinstance(a, (HtmlLocator, HtmlChildSpanLocator)) and isinstance(
        b, (HtmlLocator, HtmlChildSpanLocator)
    ):
        if a.capture_ref != b.capture_ref:
            return False
        if isinstance(a, HtmlChildSpanLocator) or isinstance(b, HtmlChildSpanLocator):
            # Conservative overlap for path ancestors; exact child containment
            # needs the immutable original DOM and is checked at extraction.
            return (
                a.element_path == b.element_path
                or a.element_path.startswith(b.element_path + "/")
                or b.element_path.startswith(a.element_path + "/")
            )
        return locator_within(a, b) or locator_within(b, a)
    return a == b
