"""SEC9C-04: the signed ELT admission allowlist, checked before any fetch, parse or cache lookup.

The source manifest says what the corpus team wants indexed; it is not an approval. The owner
approves exact bytes for one research configuration in an allowlist and signs it with an Ed25519
key that only the owner holds. The job holds the public keys only (``SARAG_ELT_TRUSTED_KEYS``),
so it cannot approve anything itself.

An allowlist binds, per document: ID, exact input object key, SHA-256 of those bytes, MIME type,
edition, research admission and privacy decision; and, for the whole run: the corpus label
(configuration), the input namespace, the parser identity per MIME type and an approval epoch.
Raising ``SARAG_ELT_MIN_APPROVAL_EPOCH`` revokes every older allowlist at once.

A document passes only when every binding matches. Anything else is denied with a stable reason
code before the job reads a byte, looks up a parse cache entry or writes a row for it. There is no
RAW fallback: the job reads exactly the approved key, and a real corpus can be approved only from
a sanitized namespace (``sanitized-strict/`` or ``sanitized-extended/``). A ``raw/`` namespace is
accepted only for synthetic corpora (fixtures).
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from sarag.contracts.ids import canonical_json

SCHEMA = "sarag-elt-allowlist-v1"
# Synthetic fixtures may sit under raw/<…synthetic…>/; a real corpus only under a sanitized store.
NAMESPACE = re.compile(
    r"^(?:sanitized-(?:strict|extended)|raw/[a-z0-9-]*synthetic[a-z0-9-]*)/$"
)
SYNTHETIC_LABEL = re.compile(r"(?:^|-)synthetic(?:-|$)")
OBJECT_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$")
_HEX64 = r"^[0-9a-f]{64}$"
_KEY_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class AdmissionDenied(Exception):
    """A stable reason code; never document text, a key or a signature."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class AllowlistEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    document_id: str = Field(min_length=1, max_length=200)
    input_ref: str = Field(min_length=1, max_length=400)
    sha256: str = Field(pattern=_HEX64)
    mime: str = Field(min_length=1, max_length=100)
    edition: str | None = Field(default=None, max_length=200)
    admission: str  # must be ADMITTED to pass
    privacy: str  # must be APPROVED to pass


class AllowlistPayload(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_: Literal["sarag-elt-allowlist-v1"] = Field(alias="schema")
    allowlist_id: str = Field(min_length=1, max_length=100)
    corpus_label: str = Field(min_length=1, max_length=100)
    namespace: str
    approval_epoch: int = Field(ge=1)
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    parsers: dict[str, str]  # MIME type -> parser key (sarag.jobs.elt.parser_key)
    entries: list[AllowlistEntry] = Field(min_length=1)


class SignatureBlock(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    alg: Literal["Ed25519"]
    key_id: str
    value: str


class SignedAllowlist(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    payload: dict[str, Any]
    signature: SignatureBlock


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def trusted_keys(spec: str) -> dict[str, Ed25519PublicKey]:
    """``SARAG_ELT_TRUSTED_KEYS``: ``key_id=<base64url raw 32-byte Ed25519 public key>`` entries
    separated by commas. A malformed entry is a configuration error, not a skipped key."""
    keys: dict[str, Ed25519PublicKey] = {}
    for item in (part.strip() for part in spec.split(",")):
        if not item:
            continue
        key_id, sep, encoded = item.partition("=")
        if not sep or not _KEY_ID.fullmatch(key_id):
            raise ValueError("SARAG_ELT_TRUSTED_KEYS has a malformed entry")
        try:
            raw = _unb64(encoded.strip())
        except (ValueError, binascii.Error):
            raise ValueError("SARAG_ELT_TRUSTED_KEYS has a malformed key") from None
        if len(raw) != 32:
            raise ValueError("SARAG_ELT_TRUSTED_KEYS has a malformed key")
        keys[key_id] = Ed25519PublicKey.from_public_bytes(raw)
    return keys


def sign_allowlist(payload: Mapping[str, Any], private_key: bytes, key_id: str) -> bytes:
    """Owner side (``sarag-job sign-allowlist``): validates the payload, then signs its canonical
    JSON. The private key is never written anywhere by this function."""
    AllowlistPayload.model_validate(dict(payload))
    if not _KEY_ID.fullmatch(key_id):
        raise ValueError("invalid key id")
    key = Ed25519PrivateKey.from_private_bytes(private_key)
    signature = key.sign(canonical_json(dict(payload)))
    envelope = {
        "payload": dict(payload),
        "signature": {"alg": "Ed25519", "key_id": key_id, "value": _b64(signature)},
    }
    return json.dumps(envelope, ensure_ascii=False, indent=2).encode("utf-8")


@dataclass(frozen=True)
class VerifiedAllowlist:
    """An allowlist whose signature, validity window and epoch were checked."""

    payload: AllowlistPayload
    key_id: str

    @property
    def corpus_label(self) -> str:
        return self.payload.corpus_label

    def check(
        self,
        *,
        document_id: str,
        input_ref: str,
        sha256: str,
        mime: str,
        admission: str,
        edition: str | None,
        parser: str | None,
    ) -> AllowlistEntry:
        """The entry approving exactly this document, or ``AdmissionDenied``. Pure: no I/O."""
        if admission != "ADMITTED":
            raise AdmissionDenied("DENY_ADMISSION")  # the manifest itself does not ask for it
        entry = next((e for e in self.payload.entries if e.document_id == document_id), None)
        if entry is None:
            raise AdmissionDenied("DENY_CONFIG")  # not approved for this configuration
        if entry.admission != "ADMITTED":
            raise AdmissionDenied("DENY_ADMISSION")
        if entry.privacy != "APPROVED":
            raise AdmissionDenied("DENY_PRIVACY")
        if mime != entry.mime or mime not in self.payload.parsers:
            raise AdmissionDenied("DENY_MIME")
        if (
            not OBJECT_KEY.fullmatch(input_ref)
            or input_ref != entry.input_ref
            or not input_ref.startswith(self.payload.namespace)
        ):
            raise AdmissionDenied("DENY_NAMESPACE")
        if (
            sha256 != entry.sha256
            or edition != entry.edition
            or parser is None
            or parser != self.payload.parsers[mime]
        ):
            raise AdmissionDenied("DENY_APPROVAL_BINDING")
        return entry


def verify_allowlist(
    data: bytes,
    keys: Mapping[str, Ed25519PublicKey],
    *,
    corpus_label: str | None,
    min_epoch: int = 1,
    now: datetime | None = None,
) -> VerifiedAllowlist:
    """Checks the envelope, the signature with a trusted key, the validity window, the epoch and
    the configuration. Every failure is ``AdmissionDenied``; nothing is trusted before the
    signature is verified."""
    if not keys:
        raise AdmissionDenied("DENY_SIGNATURE")  # no trusted key configured: deny by default
    try:
        envelope = SignedAllowlist.model_validate_json(data)
        signature = _unb64(envelope.signature.value)
    except (ValidationError, ValueError, binascii.Error):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS") from None
    key = keys.get(envelope.signature.key_id)
    if key is None:
        raise AdmissionDenied("DENY_SIGNATURE")
    try:
        key.verify(signature, canonical_json(envelope.payload))
    except InvalidSignature:
        raise AdmissionDenied("DENY_SIGNATURE") from None
    try:
        payload = AllowlistPayload.model_validate(envelope.payload)
    except ValidationError:
        raise AdmissionDenied("DENY_MANIFEST_FIELDS") from None
    when = now or datetime.now(UTC)
    if not payload.issued_at <= when < payload.expires_at:
        raise AdmissionDenied("DENY_EXPIRED")
    if payload.approval_epoch < min_epoch:
        raise AdmissionDenied("DENY_REVOKED")
    if not NAMESPACE.fullmatch(payload.namespace) or (
        payload.namespace.startswith("raw/") and not SYNTHETIC_LABEL.search(payload.corpus_label)
    ):
        raise AdmissionDenied("DENY_NAMESPACE")
    if corpus_label is None or payload.corpus_label != corpus_label:
        raise AdmissionDenied("DENY_CONFIG")
    if len({e.document_id for e in payload.entries}) != len(payload.entries):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS")
    return VerifiedAllowlist(payload, envelope.signature.key_id)


def generate_key() -> tuple[bytes, str]:
    """A new owner key: (raw private key bytes, base64url public key for the trusted-key list)."""
    from cryptography.hazmat.primitives import serialization

    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    public = key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    return private, _b64(public)
