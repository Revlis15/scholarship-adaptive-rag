"""Candidate release and signature verification (D668, ADR-003).

A candidate release binds an ``ApprovedSourceManifest`` to the build config and corpus snapshot.
It stays CANDIDATE_UNSIGNED until a real owner and a real steward sign it with keys that the
operator placed in the trusted keyring. Nothing here creates identities or signatures; the
keyring is empty by default, so every release is refused.

Owner and steward must be different signers with different keys: D668 forbids one person acting
as two independent approvals. A signature covers the release and its own role, signer, key and
time, so none of those can be altered or back-dated after signing. A key must be a canonical, valid
Ed25519 point of large order: with a low-order key one forged value verifies on any message.

Code can compare keys and labels. It cannot prove that two labels are two people: that stays with
the operator who fills the keyring.
"""

from __future__ import annotations

import base64
import binascii
import unicodedata
from collections.abc import Iterable
from datetime import datetime
from enum import StrEnum

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from sarag.contracts.ids import NonEmptyStr, SHA256Hex, canonical_json, content_id
from sarag.domain.admission.models import AdmissionDecision, ApprovalState
from sarag.domain.index.builds import ApprovedSourceManifest

_FROZEN = ConfigDict(frozen=True, extra="forbid")


class SignerRole(StrEnum):
    OWNER = "OWNER"
    STEWARD = "STEWARD"


class ReleaseStatus(StrEnum):
    CANDIDATE_UNSIGNED = "CANDIDATE_UNSIGNED"  # missing signatures or open blockers
    REJECTED = "REJECTED"  # a presented signature failed verification
    SIGNED = "SIGNED"


class CandidateRelease(BaseModel):
    """What is signed. ``blockers`` are open gates: a release with blockers is never SIGNED."""

    model_config = _FROZEN

    manifest_id: SHA256Hex
    build_config_hash: SHA256Hex
    corpus_snapshot: NonEmptyStr
    corpus_root_sha256: SHA256Hex
    policy_version: NonEmptyStr
    blockers: tuple[str, ...] = ()

    @property
    def release_id(self) -> str:
        return content_id("candidate_release", self.model_dump(mode="json"))

    def signing_payload(self) -> bytes:
        return canonical_json({"release_id": self.release_id, **self.model_dump(mode="json")})


class ReleaseSignature(BaseModel):
    model_config = _FROZEN

    role: SignerRole
    signer_id: NonEmptyStr
    key_id: NonEmptyStr
    signature_b64: NonEmptyStr
    signed_at: AwareDatetime


class TrustedKey(BaseModel):
    """Operator configuration, never request input."""

    model_config = _FROZEN

    key_id: NonEmptyStr
    signer_id: NonEmptyStr
    role: SignerRole
    public_key_b64: NonEmptyStr


class ReleaseVerdict(BaseModel):
    model_config = _FROZEN

    status: ReleaseStatus
    reasons: tuple[str, ...] = ()
    signers: dict[SignerRole, str] = Field(default_factory=dict)


_ED25519_P = 2**255 - 19
# y-coordinates of the Ed25519 points of order 1, 2, 4 and 8 (the sign bit keeps the order).
_LOW_ORDER_Y = frozenset(
    {
        0,
        1,
        _ED25519_P - 1,
        int.from_bytes(
            bytes.fromhex("26e8958fc2b227b045c3f489f2ef98f0d5dfac05d3c63339b13802886d53fc05"),
            "little",
        ),
        int.from_bytes(
            bytes.fromhex("c7176a703d4dd84fba3c0b760d10670f2a2053fa2c39ccc64ec7fd7792ac037a"),
            "little",
        ),
    }
)


def _strict_b64(value: str, size: int) -> bytes | None:
    """Exactly one spelling is accepted, so a stored value means one thing only."""
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return None
    if len(raw) != size or base64.b64encode(raw).decode() != value:
        return None
    return raw


def public_key_bytes(key: TrustedKey) -> bytes | None:
    """The key's 32 bytes, or None for anything that is not a canonical large-order point."""
    raw = _strict_b64(key.public_key_b64, 32)
    if raw is None:
        return None
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    if y >= _ED25519_P or y in _LOW_ORDER_Y:
        return None
    return raw


def _signer_identity(signer_id: str) -> str:
    """Two spellings of one label are one signer: "owner" and "OWNER " do not differ."""
    return unicodedata.normalize("NFKC", signer_id).strip().casefold()


def signature_payload(
    release: CandidateRelease,
    role: SignerRole,
    signer_id: str,
    key_id: str,
    signed_at: datetime,
) -> bytes:
    """What a signer signs: the release and this signature's own metadata."""
    return canonical_json(
        {
            "release": release.signing_payload().decode(),
            "role": role.value,
            "signer_id": signer_id,
            "key_id": key_id,
            "signed_at": signed_at.isoformat(),
        }
    )


def _signature_valid(
    key: TrustedKey, signature: ReleaseSignature, release: CandidateRelease
) -> bool:
    raw = public_key_bytes(key)
    value = _strict_b64(signature.signature_b64, 64)
    if raw is None or value is None:
        return False
    payload = signature_payload(
        release, signature.role, signature.signer_id, signature.key_id, signature.signed_at
    )
    try:
        Ed25519PublicKey.from_public_bytes(raw).verify(value, payload)
    except (InvalidSignature, ValueError):
        return False
    return True


def verify_release(
    release: CandidateRelease,
    signatures: Iterable[ReleaseSignature],
    keyring: Iterable[TrustedKey],
) -> ReleaseVerdict:
    trusted = list(keyring)
    keys = {k.key_id: k for k in trusted}
    if len(keys) != len(trusted):
        return ReleaseVerdict(
            status=ReleaseStatus.REJECTED, reasons=("the keyring repeats a key_id",)
        )
    valid: dict[SignerRole, ReleaseSignature] = {}
    failures: list[str] = []
    for signature in signatures:
        key = keys.get(signature.key_id)
        if key is None:
            failures.append(f"{signature.role.value}: key is not in the trusted keyring")
        elif key.role is not signature.role or key.signer_id != signature.signer_id:
            failures.append(f"{signature.role.value}: signer or role differs from the keyring")
        elif not _signature_valid(key, signature, release):
            failures.append(f"{signature.role.value}: signature does not verify")
        else:
            valid[signature.role] = signature
    if failures:
        return ReleaseVerdict(status=ReleaseStatus.REJECTED, reasons=tuple(failures))
    owner, steward = valid.get(SignerRole.OWNER), valid.get(SignerRole.STEWARD)
    if (
        owner
        and steward
        and (
            _signer_identity(owner.signer_id) == _signer_identity(steward.signer_id)
            or owner.key_id == steward.key_id
            or public_key_bytes(keys[owner.key_id]) == public_key_bytes(keys[steward.key_id])
        )
    ):
        return ReleaseVerdict(
            status=ReleaseStatus.REJECTED,
            reasons=("owner and steward must be different signers with different keys",),
        )
    reasons = [f"open blocker: {b}" for b in release.blockers]
    reasons += [f"missing {r.value} signature" for r in SignerRole if r not in valid]
    if reasons:
        return ReleaseVerdict(status=ReleaseStatus.CANDIDATE_UNSIGNED, reasons=tuple(reasons))
    assert owner is not None and steward is not None
    return ReleaseVerdict(
        status=ReleaseStatus.SIGNED,
        signers={SignerRole.OWNER: owner.signer_id, SignerRole.STEWARD: steward.signer_id},
    )


class SignedReleaseAuthority:
    """ManifestAuthorityPort + AdmissionPort backed by verified releases only.

    ``auth_ref`` is a release_id. Admissions are derived from the manifest of a SIGNED release,
    so their signer references always come from verified signatures, never from input.
    """

    def __init__(
        self,
        releases: Iterable[tuple[CandidateRelease, ApprovedSourceManifest, list[ReleaseSignature]]],
        keyring: Iterable[TrustedKey],
        *,
        policy_version: str,
        reviewed_at: datetime,
    ) -> None:
        trusted = list(keyring)
        self._signed: dict[str, str] = {}
        self._config_hashes: dict[str, str] = {}
        self._admissions: dict[str, AdmissionDecision] = {}
        for release, manifest, signatures in releases:
            verdict = verify_release(release, signatures, trusted)
            if verdict.status is not ReleaseStatus.SIGNED:
                continue
            if release.manifest_id != manifest.manifest_id:
                continue
            self._signed[release.release_id] = manifest.manifest_id
            self._config_hashes[release.release_id] = release.build_config_hash
            for entry in manifest.sources:
                if entry.admission_ref is None:
                    continue
                decision = AdmissionDecision(
                    approval_id=entry.admission_ref,
                    source_variant_id=entry.source_variant_id,
                    policy_version=policy_version,
                    decision=ApprovalState.APPROVED,
                    role=entry.role,
                    approved_scopes=list(entry.scope_ids),
                    allowlisted_spans=list(entry.allowlisted_spans),
                    owner_signer_id=verdict.signers[SignerRole.OWNER],
                    steward_signer_id=verdict.signers[SignerRole.STEWARD],
                    reviewed_at=reviewed_at,
                )
                self._admissions[str(entry.admission_ref)] = decision

    def is_signed(self, manifest_id: str, auth_ref: str) -> bool:
        return self._signed.get(auth_ref) == manifest_id

    def signed_config_hash(self, auth_ref: str) -> str | None:
        """The build config the signers approved: a build under any other config is refused."""
        return self._config_hashes.get(auth_ref)

    def resolve(self, admission_ref: str) -> AdmissionDecision | None:
        return self._admissions.get(admission_ref)
