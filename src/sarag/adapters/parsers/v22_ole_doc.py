"""V2.2 source-bound legacy Word DOC quarantine.

The Ruse V22A-016 original is a valid OLE/CFBF Word .doc, NOT an OOXML ZIP.
Conservative C2 staging must accept its MIME/magic and record a deterministic
CRITICAL omission instead of misclassifying it as a broken .docx or silently
extracting untyped table rows. A separate hash-pinned operator audit verifies
134 course rows but does not supply original DOC cell locators.
"""

from __future__ import annotations

from sarag.contracts.ids import content_id
from sarag.domain.knowledge.models import Finding, Severity
from sarag.domain.knowledge.normalization import TEXT_NORMALIZATION
from sarag.domain.knowledge.ports import Extraction

OLE_CFB_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")


class V22LegacyWordDocHoldAdapter:
    parser_id = "v22-legacy-word-ole-hold"
    parser_version = "1"
    mimes = frozenset({"application/msword"})

    @property
    def config_hash(self) -> str:
        return content_id(
            "parser_config",
            {
                "parser_id": self.parser_id,
                "parser_version": self.parser_version,
                "text_normalization": TEXT_NORMALIZATION,
                "source_role": "legacy_word_doc_original_table_hold",
            },
        )

    def sniff(self, data: bytes) -> bool:
        return data.startswith(OLE_CFB_MAGIC)

    def extract(self, data: bytes, *, capture_ref: str) -> Extraction:
        # Only original SHA-bound byte registration is permitted by ParserService.
        # No OCR, antiword, LibreOffice, or converted-PDF coordinates here: those
        # would create fabricated original-source locators in the canonical store.
        return Extraction(
            blocks=[],
            findings=[
                Finding(
                    code="LEGACY_OLE_DOC_ORIGINAL_TABLE_LOCATOR_UNVERIFIED",
                    severity=Severity.CRITICAL,
                    message=(
                        "Legacy OLE Word DOC requires verified original table cell "
                        "locators before any textual blocks may be emitted"
                    ),
                )
            ],
        )
