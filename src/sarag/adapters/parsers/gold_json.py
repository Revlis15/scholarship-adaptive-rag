"""Opt-in Gold parser for the signed, configuration-specific local ELT."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.gold import (
    NAMESPACES,
    GoldBinding,
    GoldCatalog,
    GoldDenied,
    GoldLoader,
    read_confined,
)
from sarag.contracts.gold_locators import GoldCitationIdentity, GoldCitationLocator
from sarag.contracts.ids import content_id


class _NoRead:
    def read(self, input_ref: str) -> bytes:
        raise GoldDenied("DENY_NO_FALLBACK")


class GoldEltInputStore(LocalBlobStore):
    """Read exactly one catalog and its manifest from a separate, confined local root."""

    def __init__(self, root: Path, catalog: GoldCatalog, manifest_key: str) -> None:
        self.catalog = catalog
        self.root = root.absolute()
        if (
            self.root != self.root.resolve(strict=True)
            or manifest_key != f"{NAMESPACES[catalog.configuration]}/manifest.json"
        ):
            raise GoldDenied("DENY_NAMESPACE")
        self.keys = frozenset(
            [manifest_key, *(binding.input_ref for binding in catalog.bindings.values())]
        )
        super().__init__(self.root)

    def read_bounded(self, key: str, limit: int) -> bytes:
        if key not in self.keys:
            raise GoldDenied("DENY_NAMESPACE")
        return read_confined(self.root, key, limit=limit)

    def read(self, key: str) -> bytes:
        return self.read_bounded(key, 25 * 1024 * 1024)

    def write_once(self, key: str, data: bytes, content_type: str) -> bool:
        raise GoldDenied("DENY_INPUT_WRITE")


class GoldJsonImporter:
    parser_id = "scholarlens-gold-json"
    parser_version = "2"

    def __init__(self, catalog: GoldCatalog) -> None:
        self.catalog = catalog
        self._loader = GoldLoader(catalog, _NoRead())

    @property
    def config_hash(self) -> str:
        return content_id(
            "pipeline_parser_config",
            {
                "snapshot": self.catalog.snapshot_version,
                "configuration": self.catalog.configuration,
                "approval_digest": self.catalog.approval_digest,
                "locator_profile": "gold-citation-v1",
            },
        )

    def identity(self, binding: GoldBinding) -> GoldCitationIdentity:
        return GoldCitationIdentity(
            document_id=binding.document_id,
            edition=binding.edition,
            sanitized_sha256=binding.sha256,
            snapshot_version=self.catalog.snapshot_version,
            configuration=self.catalog.configuration,
            approval_digest=self.catalog.approval_digest,
        )

    def check_document(
        self,
        document_id: str,
        edition: str | None,
        digest: str,
        ref: str,
        metadata: Mapping[str, Any],
    ) -> None:
        req = self.catalog.request(document_id)
        binding = self.catalog.authorize(req)
        expected = self.identity(binding).model_dump(mode="json")
        if (edition, digest, ref, metadata) != (
            binding.edition,
            binding.sha256,
            binding.input_ref,
            expected,
        ):
            raise GoldDenied("DENY_APPROVAL_BINDING")

    def import_segments(self, data: bytes, document_id: str) -> list[dict[str, Any]]:
        request = self.catalog.request(document_id)
        document = self._loader.import_approved_bytes(request, data)
        identity = self.identity(document.binding)
        segments = []
        for ordinal, segment in enumerate(document.segments()):
            anchor = typed_gold_anchor(segment.locator, identity, ordinal)
            segments.append(
                {
                    "text": segment.text,
                    "kind": segment.kind,
                    "locator": anchor,
                    "section_path": list(segment.section_path),
                }
            )
        return segments


def typed_gold_anchor(
    anchor: dict[str, Any], identity: GoldCitationIdentity, ordinal: int
) -> dict[str, Any]:
    fields = dict(anchor)
    if fields.get("cells") is not None:
        fields["cells"] = [
            {key: value for key, value in cell.items() if key != "text"} for cell in fields["cells"]
        ]
    return GoldCitationLocator.model_validate(
        {**fields, "identity": identity, "block_ordinal": ordinal}
    ).model_dump(mode="json", exclude_unset=True)
