"""The last check before a research run reaches an external model: budget, redaction, a log.

``GuardedLLM`` wraps any LLMPort. It redacts what no owner decision allows out, refuses if an
address is still there, stops at a hard limit of calls and tokens, and logs digests and counts,
never text.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field

from sarag.domain.answer.llm import LLMPort, LLMProviderError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec
from sarag.domain.knowledge.contacts import (
    ContactClass,
    classify_email,
    find_emails,
    normal_address,
)

PHONE_MASK = "[PHONE]"
LINK_MASK = "[PRIVATE_LINK]"
SECRET_MASK = "[SECRET]"
# A mobile number is personal. An office line next to a published contact is left alone: the owner
# decision names e-mail, name and title, and no decision covers office lines either way (N11).
_MOBILE = re.compile(r"(?<![\w.])(?:\+?84[\s.\-]?|0)[35789](?:[\s.\-]?\d){8}(?![\w])")
_PRIVATE_LINK = re.compile(
    r"https?://(?:drive|docs)\.google\.com/\S+|https?://\S+?[?&](?:token|sig|signature|key)=\S+",
    re.IGNORECASE,
)
_SECRET = re.compile(
    r"\bsk-[A-Za-z0-9_\-]{16,}|\bAIza[0-9A-Za-z_\-]{20,}|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bBearer\s+[A-Za-z0-9._\-]{16,}"
)


def redact(text: str) -> tuple[str, dict[str, int]]:
    text, secrets = _SECRET.subn(SECRET_MASK, text)
    text, links = _PRIVATE_LINK.subn(LINK_MASK, text)
    text, phones = _MOBILE.subn(PHONE_MASK, text)
    return text, {"secrets": secrets, "private_links": links, "mobile_numbers": phones}


def undisclosed_addresses(text: str, disclosed: tuple[str, ...] = ()) -> int:
    """An independent recount over the final text, after every mask has run."""
    allowed = set(disclosed)
    return sum(
        1
        for address in find_emails(text)
        if classify_email(address) is not ContactClass.ROLE
        and normal_address(address) not in allowed
    )


@dataclass
class PayloadLog:
    calls: int = 0
    refused: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    redactions: dict[str, int] = field(
        default_factory=lambda: {"secrets": 0, "private_links": 0, "mobile_numbers": 0}
    )
    payload_sha256: list[str] = field(default_factory=list)
    disclosed_contacts: int = 0


class GuardedLLM:
    def __init__(self, inner: LLMPort, *, max_calls: int, max_tokens: int) -> None:
        self._inner = inner
        self._max_calls = max_calls
        self._max_tokens = max_tokens
        self.log = PayloadLog()

    @property
    def spec(self) -> LLMSpec:
        return self._inner.spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        log = self.log
        if log.calls >= self._max_calls or log.input_tokens + log.output_tokens >= self._max_tokens:
            log.refused += 1
            raise LLMProviderError("the research budget is spent")
        prompt, counts = redact(request.prompt)
        system, system_counts = redact(request.system)
        for key in log.redactions:
            log.redactions[key] += counts[key] + system_counts[key]
        if undisclosed_addresses(prompt, request.disclosed_contacts) or undisclosed_addresses(
            system
        ):
            log.refused += 1
            raise LLMProviderError("a contact is still in the outbound payload")
        final = request.model_copy(update={"prompt": prompt, "system": system})
        log.calls += 1
        log.disclosed_contacts += len(request.disclosed_contacts)
        log.payload_sha256.append(
            hashlib.sha256(
                json.dumps([final.system, final.prompt], ensure_ascii=False).encode("utf-8")
            ).hexdigest()
        )
        response = self._inner.generate(final)
        log.input_tokens += response.input_tokens or 0
        log.output_tokens += response.output_tokens or 0
        return response
