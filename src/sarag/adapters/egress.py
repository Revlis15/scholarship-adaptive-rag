"""SEC9C-09, C5: the one HTTP transport for outbound model calls (generation and embeddings).

* Destinations are allowlisted: the Gemini and OpenAI API hosts over https, or a loopback
  address over http (a local test server). Anything else is refused before a connection opens.
* Redirects are refused, never followed: ``urllib`` would otherwise resend the request,
  credential headers included, to whatever host a 3xx response names.
* The response body is read up to ``max_bytes`` only; a larger body is a provider error.
* Every call has a timeout. Errors are typed (``urllib.error``/``OSError``) and carry no body;
  callers map them to provider codes without the message.
* Callers pass a URL fixed in code; nothing here takes a URL from a request, a document or a
  model output.

The web BFF applies the same policy to its own provider calls (``web/lib/server/egress.mjs``).
"""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from typing import IO, Any

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
ALLOWED_HOSTS = frozenset({"generativelanguage.googleapis.com", "api.openai.com"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class _RefuseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise urllib.error.HTTPError(req.full_url, code, "redirect refused", headers, fp)


_OPENER = urllib.request.build_opener(_RefuseRedirects())


class ResponseTooLarge(urllib.error.URLError):
    def __init__(self) -> None:
        super().__init__("response too large")


class DestinationNotAllowed(urllib.error.URLError):
    def __init__(self) -> None:
        super().__init__("destination not allowed")


def destination_allowed(url: str) -> bool:
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.username or parts.password:
        return False
    if parts.scheme == "https":
        return host in ALLOWED_HOSTS or host in LOOPBACK_HOSTS
    return parts.scheme == "http" and host in LOOPBACK_HOSTS


def fetch(
    request: urllib.request.Request, timeout: float, max_bytes: int = MAX_RESPONSE_BYTES
) -> bytes:
    if not destination_allowed(request.full_url):
        raise DestinationNotAllowed()
    with _OPENER.open(request, timeout=timeout) as response:
        body: bytes = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ResponseTooLarge()
    return body
