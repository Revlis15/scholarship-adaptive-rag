"""SEC9C-09: the one HTTP transport for outbound model calls (generation and embeddings).

* Redirects are refused, never followed: ``urllib`` would otherwise resend the request,
  credential headers included, to whatever host a 3xx response names.
* The response body is read up to ``max_bytes`` only; a larger body is a provider error.
* Callers pass an https URL fixed in code (or a loopback URL for a local server); nothing here
  takes a URL from a request, a document or a model output.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from typing import IO, Any

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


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


def fetch(
    request: urllib.request.Request, timeout: float, max_bytes: int = MAX_RESPONSE_BYTES
) -> bytes:
    with _OPENER.open(request, timeout=timeout) as response:
        body: bytes = response.read(max_bytes + 1)
    if len(body) > max_bytes:
        raise ResponseTooLarge()
    return body
