"""BFF -> API identity assertion (ADR-002 AD2-07/AD2-13): a short-lived HS256 JWS.

The Next.js BFF authenticates the tester (Google OIDC + invite allowlist) and signs, per
request, ``{iss: "sarag-bff", aud: "sarag-api", sub: <verified email>, iat, exp, jti}``
with a secret shared only between the two hosts. The API derives the principal solely
from a verified assertion: wrong algorithm or signature, other issuer/audience, expired,
too long-lived, from the future, replayed, or a subject outside the API's own allowlist
are all rejected. Stdlib only; the same format is produced by ``web/lib/assertion.ts``.

Inside a BFF dispatch the assertion also carries the reservation (``rid``, ``tok``), the generation
mode (``gen``) and the SHA-256 of the exact request body (``bdy``). The verifier checks their form
only; the API compares ``bdy`` with the body it received and then consumes the reservation in the
shared replay store (``sarag.app.replay``, C2), so one reservation is one generation for every
instance. The in-process ``jti`` memory below stays as a first, local layer.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from sarag.domain.answer.models import AuthContext

ISSUER = "sarag-bff"
AUDIENCE = "sarag-api"
MAX_LIFETIME_S = 120
CLOCK_SKEW_S = 30
MIN_KEY_BYTES = 32
MAX_DISPATCH_TOKENS = 200_000
# F-02: the generation modes a BFF dispatch may authorise (claim ``gen``); the API generates only
# when the claim equals its own configured mode (SARAG_GENERATION_PROVIDER).
GENERATION_MODES = frozenset({"test-double", "gemini", "openai"})
_RID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class Dispatch:
    """A budget reservation the BFF has moved to DISPATCHED (V12-SEC-02). Its holder may spend at
    most ``tokens`` on one generation call; the BFF settles it from the reported usage."""

    reservation_id: str
    tokens: int
    generation: str | None = None  # claim ``gen``: the mode the BFF's privacy text promises
    body_sha256: str = ""  # claim ``bdy``: SHA-256 (hex) of the exact request body
    jti: str = ""
    expires_at: int = 0


class AuthenticationError(Exception):
    """No verified identity (HTTP 401). The reason stays server-side."""


class NotInvitedError(Exception):
    """A verified identity that is not on the tester allowlist (HTTP 403)."""


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _unb64url(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(claims: dict[str, Any], key: bytes) -> str:
    """Used by tests and the local smoke; production assertions come from the BFF."""
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64url(json.dumps(claims, separators=(",", ":")).encode())
    mac = hmac.new(key, f"{header}.{body}".encode("ascii"), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64url(mac)}"


class AssertionVerifier:
    def __init__(
        self,
        key: bytes,
        testers: Iterable[str],
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if len(key) < MIN_KEY_BYTES:
            raise ValueError("the assertion key must be at least 32 bytes")
        self._key = key
        self._testers = frozenset(t.strip().lower() for t in testers if t.strip())
        self._clock = clock
        self._seen: dict[str, float] = {}  # jti -> exp: local replay layer (this process only)
        self._lock = threading.Lock()

    def verify(self, authorization: str | None) -> AuthContext:
        return self.verify_claims(authorization)[0]

    def verify_claims(self, authorization: str | None) -> tuple[AuthContext, Dispatch | None]:
        """The principal and, when the BFF signed one, the budget reservation it dispatched
        (claims ``rid`` + ``tok`` + ``bdy``, added only inside the BFF's SEC-02 dispatch). The
        reservation is not consumed here: see ``sarag.app.replay``."""
        if not authorization or not authorization.startswith("Bearer "):
            raise AuthenticationError("missing bearer assertion")
        token = authorization.removeprefix("Bearer ").strip()
        try:
            header_b64, body_b64, mac_b64 = token.split(".")
            header = json.loads(_unb64url(header_b64))
            claims = json.loads(_unb64url(body_b64))
            mac = _unb64url(mac_b64)
        except (ValueError, json.JSONDecodeError):
            raise AuthenticationError("malformed assertion") from None
        if header != {"alg": "HS256", "typ": "JWT"}:
            raise AuthenticationError("unexpected assertion header")
        expected = hmac.new(
            self._key, f"{header_b64}.{body_b64}".encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(mac, expected):
            raise AuthenticationError("bad assertion signature")
        if not isinstance(claims, dict):
            raise AuthenticationError("bad assertion claims")
        now = self._clock()
        iat, exp, sub, jti = (claims.get(k) for k in ("iat", "exp", "sub", "jti"))
        if (
            claims.get("iss") != ISSUER
            or claims.get("aud") != AUDIENCE
            or not isinstance(iat, int)
            or not isinstance(exp, int)
            or not isinstance(sub, str)
            or not isinstance(jti, str)
            or not 16 <= len(jti) <= 128
        ):
            raise AuthenticationError("bad assertion claims")
        if exp <= now or iat > now + CLOCK_SKEW_S or exp - iat > MAX_LIFETIME_S:
            raise AuthenticationError("assertion expired or not yet valid")
        with self._lock:
            self._seen = {j: e for j, e in self._seen.items() if e > now}
            if jti in self._seen:
                raise AuthenticationError("assertion replayed")
            self._seen[jti] = exp
        rid, tok, gen, bdy = (claims.get(k) for k in ("rid", "tok", "gen", "bdy"))
        dispatch: Dispatch | None = None
        if rid is not None or tok is not None or gen is not None or bdy is not None:
            if (
                not isinstance(rid, str)
                or not _RID.fullmatch(rid)
                or not isinstance(tok, int)
                or isinstance(tok, bool)
                or not 1 <= tok <= MAX_DISPATCH_TOKENS
                or (gen is not None and gen not in GENERATION_MODES)
                or not isinstance(bdy, str)
                or not _HEX64.fullmatch(bdy)
            ):
                raise AuthenticationError("bad dispatch claims")
            dispatch = Dispatch(
                reservation_id=rid,
                tokens=tok,
                generation=gen,
                body_sha256=bdy,
                jti=jti,
                expires_at=exp,
            )
        principal = sub.strip().lower()
        if principal not in self._testers:
            raise NotInvitedError("not an invited tester")
        return AuthContext(principal_id=principal, auth_method="bff-assertion"), dispatch
