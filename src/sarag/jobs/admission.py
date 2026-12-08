"""SEC9C-04: the signed ELT admission allowlist, checked before any fetch, parse or cache lookup.

The source manifest says what the corpus team wants indexed; it is not an approval. The owner
approves exact bytes for one research configuration in an allowlist and signs it with an Ed25519
key that only the owner holds. The job holds the public keys only (``SARAG_ELT_TRUSTED_KEYS``),
so it cannot approve anything itself.

An allowlist (``sarag-elt-allowlist-v2``) binds:

* the run: configuration (corpus label) and corpus class, input namespace, the exact manifest
  (object key and SHA-256), the pipeline build (``PipelineConfig.config_hash``), the target index,
  the parser identity per MIME type, an approval epoch and a validity window (C1, C6);
* per document: ID, exact input object key, SHA-256 of those bytes, MIME type, edition, research
  admission and privacy decision;
* optionally, the only remote embedding the run may use, with its destination, task, data class
  and a text/character budget (C5). Without it a remote embedder is refused.

A document passes only when every binding matches. Anything else is denied with a stable reason
code before the job reads a byte, looks up a parse cache entry or writes a row for it. There is no
RAW fallback: the job reads exactly the approved key. A real corpus can be approved only from a
sanitized namespace (``sanitized-strict/`` or ``sanitized-extended/``); a ``raw/`` namespace and the
``synthetic`` class are accepted only when every approved byte string is a tracked synthetic
fixture (``sarag.jobs.synthetic_registry``), never because of a name (C1).

Approvals can be withdrawn while a job runs (C6): ``ApprovalPolicy`` re-reads the append-only
revocations in PostgreSQL and the clock before every document read and before the index commit,
and fails closed when the policy cannot be read.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.synthetic_registry import all_synthetic

SCHEMA = "sarag-elt-allowlist-v2"
# A sanitized store for every corpus; raw/<prefix>/ only for proven synthetic fixtures.
NAMESPACE = re.compile(r"^(?:sanitized-(?:strict|extended)|raw/[a-z0-9][a-z0-9-]{0,62})/$")
OBJECT_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9][A-Za-z0-9._-]*)*$")
_HEX64 = r"^[0-9a-f]{64}$"
_KEY_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_INDEX_ID = r"^[A-Za-z0-9._-]{1,80}$"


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


class RunBinding(BaseModel):
    """What one approval is for: exactly this manifest, pipeline build and index (C1, C6)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    manifest_key: str = Field(min_length=1, max_length=400)
    manifest_sha256: str = Field(pattern=_HEX64)
    pipeline_config_hash: str = Field(pattern=_HEX64)
    index_id: str = Field(pattern=_INDEX_ID)


class RemoteEmbeddingApproval(BaseModel):
    """C5: the one remote embedding a run may use, and how much text it may send."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    provider: Literal["gemini"]
    model_id: str = Field(min_length=1, max_length=100)
    destination: Literal["generativelanguage.googleapis.com"]
    task: Literal["RETRIEVAL_DOCUMENT"]
    data_class: Literal["SYNTHETIC", "SANITIZED_INTERNAL"]
    max_texts: int = Field(ge=1, le=100_000)
    max_chars: int = Field(ge=1, le=50_000_000)


class AllowlistPayload(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)

    schema_: Literal["sarag-elt-allowlist-v2"] = Field(alias="schema")
    allowlist_id: str = Field(min_length=1, max_length=100)
    corpus_label: str = Field(min_length=1, max_length=100)
    corpus_class: Literal["synthetic", "research"]
    namespace: str
    approval_epoch: int = Field(ge=1)
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    binding: RunBinding
    parsers: dict[str, str]  # MIME type -> parser key (sarag.jobs.elt.parser_key)
    entries: list[AllowlistEntry] = Field(min_length=1)
    remote_embedding: RemoteEmbeddingApproval | None = None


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
    separated by commas. A malformed entry, a key ID listed twice or one public key listed under
    two IDs is a configuration error, never a silently overwritten or aliased key (C6)."""
    keys: dict[str, Ed25519PublicKey] = {}
    seen: set[bytes] = set()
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
        if key_id in keys:
            raise ValueError("SARAG_ELT_TRUSTED_KEYS lists a key ID twice")
        if raw in seen:
            raise ValueError("SARAG_ELT_TRUSTED_KEYS lists one public key under two IDs")
        seen.add(raw)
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


class RevocationSource(Protocol):
    def revocations(self) -> tuple[int, frozenset[str]]:
        """(highest revoked epoch floor, revoked allowlist IDs) as currently committed."""
        ...


@dataclass(frozen=True)
class VerifiedAllowlist:
    """An allowlist whose signature, validity window, epoch and provenance were checked."""

    payload: AllowlistPayload
    key_id: str
    digest: str  # SHA-256 of the canonical signed payload

    @property
    def corpus_label(self) -> str:
        return self.payload.corpus_label

    def check_run(
        self,
        *,
        manifest_key: str,
        manifest_sha256: str,
        corpus_label: str | None,
        pipeline_config_hash: str,
        index_id: str,
    ) -> None:
        """The run must be exactly the one approved: configuration, manifest bytes, pipeline build
        and target index. Pure; raises before the job writes any state. The manifest key is an
        object key like every input key: the seal finds the store root from it (0007)."""
        if corpus_label != self.payload.corpus_label:
            raise AdmissionDenied("DENY_CONFIG")
        binding = self.payload.binding
        if (
            not OBJECT_KEY.fullmatch(manifest_key)
            or manifest_key != binding.manifest_key
            or manifest_sha256 != binding.manifest_sha256
            or pipeline_config_hash != binding.pipeline_config_hash
            or index_id != binding.index_id
        ):
            raise AdmissionDenied("DENY_APPROVAL_BINDING")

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

    def binding_record(self) -> dict[str, Any]:
        """What an index built under this approval is pinned to (``rag.indexes.binding``): what
        was approved, not when it was signed, so the same approval re-signed with a new window
        continues the same index, and anything else needs a new one."""
        p = self.payload
        entries = [
            e.model_dump(mode="json") for e in sorted(p.entries, key=lambda e: e.document_id)
        ]
        return {
            "allowlist_id": p.allowlist_id,
            "entries_sha256": sha256_hex(canonical_json(entries)),
            "approval_epoch": p.approval_epoch,
            "corpus_label": p.corpus_label,
            "corpus_class": p.corpus_class,
            "namespace": p.namespace,
            "manifest_key": p.binding.manifest_key,
            "manifest_sha256": p.binding.manifest_sha256,
            "pipeline_config_hash": p.binding.pipeline_config_hash,
            "parsers": dict(sorted(p.parsers.items())),
        }


@dataclass
class ApprovalPolicy:
    """The approval in force during one job (C6). ``assert_active`` is called before every
    document read and inside the index commit: the window must still be open and neither the
    allowlist nor its epoch revoked. The floor only rises during a run (a stale or rolled-back read
    cannot lower it). Any failure to read the revocations denies (fail closed)."""

    allowlist: VerifiedAllowlist
    source: RevocationSource | None = None
    min_epoch: int = 1
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)

    def assert_active(self) -> None:
        p = self.allowlist.payload
        revoked: frozenset[str] = frozenset()
        if self.source is not None:
            try:
                floor, revoked = self.source.revocations()
            except Exception:  # any read failure: the policy is unknown, so nothing proceeds
                raise AdmissionDenied("DENY_POLICY_UNAVAILABLE") from None
            self.min_epoch = max(self.min_epoch, floor)
        # The revocation lookup can block, so use the time at the decision.
        if not p.issued_at <= self.clock() < p.expires_at:
            raise AdmissionDenied("DENY_EXPIRED")
        if p.approval_epoch < self.min_epoch or p.allowlist_id in revoked:
            raise AdmissionDenied("DENY_REVOKED")


def verify_allowlist(
    data: bytes,
    keys: Mapping[str, Ed25519PublicKey],
    *,
    corpus_label: str | None,
    min_epoch: int = 1,
    now: datetime | None = None,
) -> VerifiedAllowlist:
    """Checks the envelope, the signature with a trusted key, the validity window, the epoch, the
    namespace and synthetic provenance, and the configuration. Every failure is
    ``AdmissionDenied``; nothing is trusted before the signature is verified."""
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
    signed_bytes = canonical_json(envelope.payload)
    try:
        key.verify(signature, signed_bytes)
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
    if not NAMESPACE.fullmatch(payload.namespace):
        raise AdmissionDenied("DENY_NAMESPACE")
    synthetic = payload.corpus_class == "synthetic"
    if synthetic and not all_synthetic(e.sha256 for e in payload.entries):
        raise AdmissionDenied("DENY_PROVENANCE")  # "synthetic" only for tracked fixture bytes
    if payload.namespace.startswith("raw/") and not synthetic:
        raise AdmissionDenied("DENY_NAMESPACE")
    embedding = payload.remote_embedding
    if embedding is not None and (embedding.data_class == "SYNTHETIC") != synthetic:
        raise AdmissionDenied("DENY_MANIFEST_FIELDS")
    if corpus_label is None or payload.corpus_label != corpus_label:
        raise AdmissionDenied("DENY_CONFIG")
    if len({e.document_id for e in payload.entries}) != len(payload.entries):
        raise AdmissionDenied("DENY_MANIFEST_FIELDS")
    return VerifiedAllowlist(payload, envelope.signature.key_id, sha256_hex(signed_bytes))


def generate_key() -> tuple[bytes, str]:
    """A new owner key: (raw private key bytes, base64url public key for the trusted-key list)."""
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
