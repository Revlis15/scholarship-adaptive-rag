"""Admission-gated reader for an internal, sanitized Gold document store."""

from __future__ import annotations

import ctypes
import json
import math
import os
import re
import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Literal, Protocol, Self

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sarag.contracts.ids import SHA256Hex, canonical_json, content_id, sha256_hex
from sarag.jobs.admission import AdmissionDenied, verify_allowlist
from sarag.pipeline.chunkers import Segment

Configuration = Literal["STRICT_VERIFIED", "EXTENDED_INTERNAL"]
NAMESPACES: dict[Configuration, str] = {
    "STRICT_VERIFIED": "sanitized-strict",
    "EXTENDED_INTERNAL": "sanitized-extended",
}
GOLD_PROFILE = "scholarlens-gold-json"
GOLD_VERSION = "1"
GOLD_MIME = "application/json"
_ID = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_:-]{0,199}$")]
_NONEMPTY = Annotated[str, Field(min_length=1)]
_POSITIVE = Annotated[int, Field(ge=1)]
_INDEX = Annotated[int, Field(ge=0)]
_SPAN = _POSITIVE | Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
_TABLE = _POSITIVE | Annotated[str, Field(pattern=r"^p[1-9][0-9]*-t[0-9]+$")]
_GOLD_KEY = re.compile(r"sanitized-(?:strict|extended)/[A-Za-z0-9][A-Za-z0-9_-]{0,199}\.json")
_BBOX_FIELDS = ("x0", "top", "x1", "bottom")


class GoldDenied(ValueError):
    """Stable reason code without document text or storage credentials."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, strict=True, extra="forbid")


class _Box(_Strict):
    x0: int | float
    top: int | float
    x1: int | float
    bottom: int | float


def _check_bbox(box: _Box | list[int | float]) -> None:
    values = [getattr(box, name) for name in _BBOX_FIELDS] if isinstance(box, _Box) else box
    if len(values) != 4 or any(not math.isfinite(v) or v < 0 for v in values):
        raise GoldDenied("DENY_LOCATOR")
    if values[0] > values[2] or values[1] > values[3]:
        raise GoldDenied("DENY_LOCATOR")


class GoldLocator(_Strict):
    page: _POSITIVE
    bbox: _Box | list[int | float] | None
    kind: Literal["pdf"] | None = None
    unit: Literal["pdf_points", "native_image_pixels"] | None = None
    table: _TABLE | None = None
    row: _INDEX | None = None
    column: _INDEX | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        if self.bbox is not None:
            _check_bbox(self.bbox)
        elif self.row is None or self.column is None:
            raise GoldDenied("DENY_LOCATOR")
        if isinstance(self.table, str) and not self.table.startswith(f"p{self.page}-"):
            raise GoldDenied("DENY_LOCATOR")
        return self


class GoldCell(_Strict):
    text: str
    locator: GoldLocator | _NONEMPTY
    row: _INDEX | None = None
    column: _INDEX | None = None
    rowspan: _SPAN | None = None
    colspan: _SPAN | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        if isinstance(self.locator, GoldLocator):
            if (self.row, self.column) != (self.locator.row, self.locator.column):
                raise GoldDenied("DENY_LOCATOR")
        elif not self.locator.strip():
            raise GoldDenied("DENY_LOCATOR")
        return self


class GoldBlock(_Strict):
    kind: _NONEMPTY = "paragraph"
    text: str
    locator: GoldLocator | _NONEMPTY
    page: _POSITIVE | None = None
    bbox: list[int | float] | None = None
    cells: list[GoldCell] | None = None

    @model_validator(mode="after")
    def checked(self) -> Self:
        if (self.page is None) != (self.bbox is None):
            raise GoldDenied("DENY_LOCATOR")
        if self.bbox is not None:
            _check_bbox(self.bbox)
            if isinstance(self.locator, GoldLocator) and (
                self.locator.page != self.page or self.locator.bbox != self.bbox
            ):
                raise GoldDenied("DENY_LOCATOR")
        if isinstance(self.locator, str) and not self.locator.strip():
            raise GoldDenied("DENY_LOCATOR")
        return self


class GoldPayload(_Strict):
    source_id: _ID | None = None
    document_id: _ID | None = None  # Also accepted in the owner-provided synthetic schema.
    edition: _NONEMPTY
    raw_sha256: SHA256Hex | None = None
    generation: str | None = None
    profile: str | None = None
    title: str | None = None
    admission: str | None = None
    human_privacy: str | None = None
    blocks: Annotated[list[GoldBlock], Field(min_length=1)]


class ProgrammeCycle(_Strict):
    programme_id: str
    cycle: str | None
    basis: str


class GoldBinding(_Strict):
    """A bound descriptor produced by verified release controls, independent of a request."""

    document_id: _ID
    edition: _NONEMPTY
    sha256: SHA256Hex
    input_ref: str
    mime: str = GOLD_MIME
    parser_profile: str = GOLD_PROFILE
    parser_version: str = GOLD_VERSION
    research_admission: str
    privacy: str
    publication: str
    raw_sha256: SHA256Hex | None = None
    raw_generation: str | None = None
    historical_origin: str | None = None
    original_mime: str | None = None
    authority_url: str | None = None
    gold_generation: str | None = None
    bytes: _POSITIVE | None = None
    programme_cycles: tuple[ProgrammeCycle, ...] = ()
    published_at: str | None = None
    publisher_date_status: str = "UNKNOWN"
    scope_status: str = "READY"
    handoff_scope_status: str = "READY"
    conditional_ctsv_scope: bool = False

    @property
    def elt_parser_key(self) -> str:
        return content_id(
            "gold_elt_profile",
            {"profile": self.parser_profile, "version": self.parser_version},
        )


class GoldRequest(_Strict):
    document_id: _ID
    edition: _NONEMPTY
    sha256: SHA256Hex
    input_ref: str
    mime: str
    snapshot_version: str
    configuration: Configuration
    parser_profile: str
    parser_version: str
    purpose: Literal["internal_research", "public_publication"] = "internal_research"


@dataclass(frozen=True)
class GoldCatalog:
    snapshot_version: str
    configuration: Configuration
    approval_digest: str
    bindings: Mapping[str, GoldBinding]
    # The temporal policy applies to the catalog. Conditional CTSV rows have an explicit exception.
    snapshot_window: tuple[str, str] | None = None
    rolling_window: tuple[str, str | None] | None = None

    def __post_init__(self) -> None:
        if not self.snapshot_version or not re.fullmatch(r"[0-9a-f]{64}", self.approval_digest):
            raise GoldDenied("DENY_OWNER_APPROVAL")
        object.__setattr__(self, "bindings", MappingProxyType(dict(self.bindings)))

    @property
    def elt_corpus_label(self) -> str:
        return f"gold-{self.snapshot_version.lower()}-{NAMESPACES[self.configuration]}"

    def request(self, document_id: str) -> GoldRequest:
        binding = self.bindings.get(document_id)
        if binding is None:
            raise GoldDenied("DENY_CONFIG")
        return GoldRequest(
            document_id=document_id,
            edition=binding.edition,
            sha256=binding.sha256,
            input_ref=binding.input_ref,
            mime=binding.mime,
            snapshot_version=self.snapshot_version,
            configuration=self.configuration,
            parser_profile=binding.parser_profile,
            parser_version=binding.parser_version,
        )

    def authorize(self, req: GoldRequest) -> GoldBinding:
        """Check the dataset decision without opening a store."""
        binding = self.bindings.get(req.document_id)
        if req.configuration != self.configuration or binding is None:
            raise GoldDenied("DENY_CONFIG")
        if req.snapshot_version != self.snapshot_version:
            raise GoldDenied("DENY_SNAPSHOT")
        if binding.research_admission != "APPROVED_INTERNAL":
            raise GoldDenied("DENY_ADMISSION")
        if binding.privacy != "APPROVED_FOR_EXACT_SANITIZED_BYTES":
            raise GoldDenied("DENY_PRIVACY")
        if req.purpose != "internal_research" or binding.publication != "PENDING_SEPARATE":
            raise GoldDenied("DENY_PUBLICATION")
        if req.mime != GOLD_MIME or binding.mime != GOLD_MIME:
            raise GoldDenied("DENY_MIME")
        if (
            not _GOLD_KEY.fullmatch(req.input_ref)
            or not req.input_ref.startswith(NAMESPACES[self.configuration] + "/")
            or req.input_ref != binding.input_ref
        ):
            raise GoldDenied("DENY_NAMESPACE")
        if (req.document_id, req.edition, req.sha256, req.parser_profile, req.parser_version) != (
            binding.document_id,
            binding.edition,
            binding.sha256,
            binding.parser_profile,
            binding.parser_version,
        ):
            raise GoldDenied("DENY_APPROVAL_BINDING")
        return binding


class GoldInput(Protocol):
    def read(self, input_ref: str) -> bytes: ...


class GoldCache(Protocol):
    def get(self, key: str) -> bytes | None: ...

    def put(self, key: str, value: bytes) -> None: ...


def _unlinked(path: Path) -> os.stat_result:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise GoldDenied("DENY_NAMESPACE")
    return info


def _windows_handle_matches(fd: int, path: Path) -> bool:
    """Check the opened handle, before reading, against a junction swap on Windows."""
    import msvcrt

    final_path = ctypes.windll.kernel32.GetFinalPathNameByHandleW
    final_path.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32)
    final_path.restype = ctypes.c_uint32
    buffer = ctypes.create_unicode_buffer(32768)
    size = final_path(msvcrt.get_osfhandle(fd), buffer, len(buffer), 0)
    if not size or size >= len(buffer):
        return False
    opened = buffer.value
    if opened.startswith("\\\\?\\UNC\\"):
        opened = "\\\\" + opened[8:]
    else:
        opened = opened.removeprefix("\\\\?\\")
    return os.path.normcase(opened) == os.path.normcase(str(path))


def read_confined(root: Path, relative: str, *, limit: int | None = None) -> bytes:
    """Read a known local file without following a symlink, junction or hard link."""
    parts = relative.split("/")
    if not parts or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", p) for p in parts):
        raise GoldDenied("DENY_NAMESPACE")
    if root != root.resolve(strict=True):
        raise GoldDenied("DENY_NAMESPACE")
    _unlinked(root)
    path = root
    for part in parts:
        path /= part
        info = _unlinked(path)
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise GoldDenied("DENY_NAMESPACE")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as data:
        opened = os.fstat(data.fileno())
        if not os.path.samestat(opened, info) or opened.st_nlink != 1:
            raise GoldDenied("DENY_NAMESPACE")
        if os.name == "nt" and not _windows_handle_matches(data.fileno(), path):
            raise GoldDenied("DENY_NAMESPACE")
        if path != path.resolve(strict=True) or not os.path.samestat(opened, _unlinked(path)):
            raise GoldDenied("DENY_NAMESPACE")
        if limit is None:
            return data.read()
        result = data.read(limit + 1)
        if len(result) > limit:
            from sarag.adapters.blobstore import ObjectTooLarge

            raise ObjectTooLarge(relative)
        return result


class LocalGoldInputStore:
    """Bind one filesystem directory to one sanitized configuration namespace."""

    def __init__(self, root: Path, configuration: Configuration) -> None:
        self._root = root.absolute()
        self._namespace = NAMESPACES[configuration]
        if (
            self._root.name != self._namespace
            or not self._root.is_dir()
            or self._root != self._root.resolve(strict=True)
        ):
            raise GoldDenied("DENY_NAMESPACE")
        _unlinked(self._root)

    def read(self, input_ref: str) -> bytes:
        if not _GOLD_KEY.fullmatch(input_ref) or not input_ref.startswith(self._namespace + "/"):
            raise GoldDenied("DENY_NAMESPACE")
        return read_confined(self._root, input_ref.split("/", 1)[1])


def _json_object(data: bytes) -> dict[str, object]:
    def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise GoldDenied("DENY_SCHEMA")
        return obj

    def invalid_number(_: str) -> None:
        raise GoldDenied("DENY_SCHEMA")

    try:
        doc = json.loads(
            data.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid_number
        )
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise GoldDenied("DENY_MIME") from None
    if not isinstance(doc, dict):
        raise GoldDenied("DENY_SCHEMA")
    return doc


@dataclass(frozen=True)
class GoldDocument:
    binding: GoldBinding
    payload: GoldPayload
    snapshot_version: str
    configuration: Configuration
    approval_digest: str
    snapshot_window: tuple[str, str] | None
    rolling_window: tuple[str, str | None] | None

    @property
    def document_id(self) -> str:
        return self.binding.document_id

    def segments(self) -> tuple[Segment, ...]:
        """Phase 10B handoff. Keep citation/table structure in the segment envelope."""
        return tuple(
            Segment(
                block.text,
                {
                    "kind": "gold_sanitized",
                    **block.model_dump(mode="json", exclude={"kind", "text"}, exclude_unset=True),
                },
                block.kind,
            )
            for block in self.payload.blocks
        )


class GoldLoader:
    def __init__(
        self, catalog: GoldCatalog, store: GoldInput, cache: GoldCache | None = None
    ) -> None:
        self.catalog = catalog
        self._store = store
        self._cache = cache

    def load_for_elt(
        self,
        document_id: str,
        *,
        signed_allowlist: bytes,
        trusted_keys: Mapping[str, Ed25519PublicKey],
        min_epoch: int,
    ) -> GoldDocument:
        """Opt-in boundary for a later ELT caller using the Phase 9C admission gate."""
        req = self.catalog.request(document_id)
        binding = self.catalog.bindings[document_id]
        try:
            allowlist = verify_allowlist(
                signed_allowlist,
                trusted_keys,
                corpus_label=self.catalog.elt_corpus_label,
                min_epoch=min_epoch,
            )
            if allowlist.payload.namespace != NAMESPACES[self.catalog.configuration] + "/":
                raise AdmissionDenied("DENY_CONFIG")
            allowlist.check(
                document_id=req.document_id,
                input_ref=req.input_ref,
                sha256=req.sha256,
                mime=req.mime,
                admission="ADMITTED"
                if binding.research_admission == "APPROVED_INTERNAL"
                else "PENDING",
                edition=req.edition,
                parser=binding.elt_parser_key,
            )
        except AdmissionDenied as exc:
            raise GoldDenied(exc.code) from None
        return self.load(req)

    def load(self, request: GoldRequest | Mapping[str, object]) -> GoldDocument:
        try:
            req = GoldRequest.model_validate(request)
        except ValidationError:
            raise GoldDenied("DENY_MANIFEST_FIELDS") from None
        self.catalog.authorize(req)
        try:
            data = self._store.read(req.input_ref)
        except FileNotFoundError:
            raise GoldDenied("DENY_NO_FALLBACK") from None
        return self.import_approved_bytes(req, data)

    def import_approved_bytes(self, req: GoldRequest, data: bytes) -> GoldDocument:
        """Validate an already fetched artifact without resolving another object key."""
        catalog = self.catalog
        binding = catalog.authorize(req)
        if sha256_hex(data) != binding.sha256 or (
            binding.bytes is not None and len(data) != binding.bytes
        ):
            raise GoldDenied("DENY_DIGEST")
        raw = _json_object(data)
        try:
            payload = GoldPayload.model_validate(raw)
        except ValidationError as exc:
            if any(
                "locator" in err["loc"]
                or "bbox" in err["loc"]
                or getattr(err.get("ctx", {}).get("error"), "code", None) == "DENY_LOCATOR"
                for err in exc.errors()
            ):
                raise GoldDenied("DENY_LOCATOR") from None
            raise GoldDenied("DENY_SCHEMA") from None
        identifiers = [v for v in (payload.source_id, payload.document_id) if v is not None]
        if len(identifiers) != 1 or identifiers[0] != binding.document_id:
            raise GoldDenied("DENY_SOURCE_ID")
        if (
            payload.edition != binding.edition
            or (binding.raw_sha256 is not None and payload.raw_sha256 != binding.raw_sha256)
            or (binding.raw_generation is not None and payload.generation != binding.raw_generation)
        ):
            raise GoldDenied("DENY_APPROVAL_BINDING")
        if self._cache is not None:
            key = content_id(
                "gold_parse",
                {
                    "sha256": binding.sha256,
                    "profile": binding.parser_profile,
                    "version": binding.parser_version,
                },
            )
            canonical = canonical_json(payload.model_dump(mode="json", exclude_unset=True))
            previous = self._cache.get(key)
            if previous is None:
                self._cache.put(key, canonical)
            elif previous != canonical:
                raise GoldDenied("DENY_CACHE_POISONING")
        return GoldDocument(
            binding,
            payload,
            catalog.snapshot_version,
            catalog.configuration,
            catalog.approval_digest,
            catalog.snapshot_window,
            catalog.rolling_window,
        )
