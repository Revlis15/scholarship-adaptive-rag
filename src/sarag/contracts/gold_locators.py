"""Exact, text-free Gold citation coordinates and release identity."""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sarag.contracts.ids import SHA256Hex

_POS = Annotated[int, Field(ge=1)]
_INDEX = Annotated[int, Field(ge=0)]
_SPAN = _POS | Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
_TABLE = _POS | Annotated[str, Field(pattern=r"^p[1-9][0-9]*-t[0-9]+$")]
_COORD = Annotated[int | float, Field(ge=0, allow_inf_nan=False)]
_ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_:-]{0,199}$")]
_LOCATOR_TEXT = re.compile(
    r"(?:/[A-Za-z0-9_:/@.()\[\]*-]+|"
    r"ScholarshipInfo\.Content#/[A-Za-z0-9_:/@.()\[\]*-]+|"
    r"(?:\$\.ScholarshipInfo|__NEXT_DATA__\.props\.pageProps)(?:\.[A-Za-z][A-Za-z0-9_]*)+|"
    r"field:[A-Za-z][A-Za-z0-9_/-]*/paragraph:[1-9][0-9]*)"
)
_NUM = r"[0-9]+(?:\.[0-9]+)?"
_PHYSICAL = re.compile(rf"physical page ([1-9][0-9]*) bbox ({_NUM}),({_NUM}),({_NUM}),({_NUM})")


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class GoldBox(_Strict):
    x0: _COORD
    top: _COORD
    x1: _COORD
    bottom: _COORD

    @model_validator(mode="after")
    def ordered(self) -> Self:
        if self.x0 > self.x1 or self.top > self.bottom:
            raise ValueError("invalid Gold box")
        return self


GoldBoxList = Annotated[list[_COORD], Field(min_length=4, max_length=4)]


def gold_box(values: list[int | float]) -> GoldBox:
    return GoldBox.model_validate(dict(zip(("x0", "top", "x1", "bottom"), values, strict=True)))


class GoldPhysicalLocator(_Strict):
    page: _POS
    bbox: GoldBox | GoldBoxList | None
    kind: Literal["pdf"] | None = None
    unit: Literal["pdf_points", "native_image_pixels"] | None = None
    table: _TABLE | None = None
    row: _INDEX | None = None
    column: _INDEX | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        if isinstance(self.bbox, list):
            gold_box(self.bbox)
        if self.bbox is None and (self.row is None or self.column is None):
            raise ValueError("Gold locator requires a box or a cell address")
        if isinstance(self.table, str) and not self.table.startswith(f"p{self.page}-"):
            raise ValueError("Gold table ID must belong to its page")
        return self


def check_location(location: GoldPhysicalLocator | str) -> None:
    if isinstance(location, GoldPhysicalLocator):
        return
    physical = _PHYSICAL.fullmatch(location)
    if physical:
        gold_box([float(value) for value in physical.groups()[1:]])
    elif not _LOCATOR_TEXT.fullmatch(location):
        raise ValueError("unsupported Gold locator string")


class GoldCellAddress(_Strict):
    locator: GoldPhysicalLocator | Annotated[str, Field(max_length=2048)]
    row: _INDEX | None = None
    column: _INDEX | None = None
    rowspan: _SPAN | None = None
    colspan: _SPAN | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        check_location(self.locator)
        if isinstance(self.locator, GoldPhysicalLocator) and (self.row, self.column) != (
            self.locator.row,
            self.locator.column,
        ):
            raise ValueError("Gold cell coordinates disagree")
        return self


class GoldCitationIdentity(_Strict):
    document_id: _ID
    edition: Annotated[str, Field(min_length=1, max_length=200)]
    sanitized_sha256: SHA256Hex
    snapshot_version: _ID
    configuration: Literal["STRICT_VERIFIED", "EXTENDED_INTERNAL"]
    approval_digest: SHA256Hex


class GoldCitationLocator(_Strict):
    kind: Literal["gold_sanitized"]
    identity: GoldCitationIdentity
    block_ordinal: _INDEX
    locator: GoldPhysicalLocator | Annotated[str, Field(max_length=2048)]
    page: _POS | None = None
    bbox: GoldBoxList | None = None
    cells: list[GoldCellAddress] | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        check_location(self.locator)
        if (self.page is None) != (self.bbox is None):
            raise ValueError("incomplete Gold block geometry")
        if self.bbox is not None:
            box = gold_box(self.bbox)
            if isinstance(self.locator, GoldPhysicalLocator):
                source = self.locator.bbox
                if isinstance(source, list):
                    source = gold_box(source)
                if self.locator.page != self.page or source != box:
                    raise ValueError("Gold block geometry disagrees")
            elif physical := _PHYSICAL.fullmatch(self.locator):
                # The producer stores a full-precision box and a three-decimal label.
                # Validate both representations and preserve both verbatim.
                if int(physical[1]) != self.page or any(
                    abs(float(shown) - precise) > 0.0005000001
                    for shown, precise in zip(physical.groups()[1:], self.bbox, strict=True)
                ):
                    raise ValueError("Gold text geometry disagrees")
        return self


def check_gold_citation(
    locator: dict[str, Any], document_id: str, configuration: str, metadata: object
) -> None:
    """Reject a Gold anchor detached from its current indexed document or cohort."""
    try:
        typed = GoldCitationLocator.model_validate(locator)
        identity = GoldCitationIdentity.model_validate(metadata)
    except ValidationError as error:
        raise ValueError("GOLD_CITATION_SCHEMA") from error
    if (
        typed.identity != identity
        or identity.document_id != document_id
        or identity.configuration != configuration
    ):
        raise ValueError("GOLD_CITATION_LINEAGE")
