"""LLMPort (PC18 transport) and the deterministic extractive TEST DOUBLE used in CI/staging.

Real providers implement the same port in ``sarag.adapters.llm``; the core never names a
provider. A port raises ``LLMTimeoutError`` or ``LLMProviderError``; the answer service
maps them to ER19 ``UPSTREAM_TIMEOUT`` / ``MODEL_PROVIDER_ERROR``.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterable
from typing import Literal, Protocol

from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec
from sarag.domain.retrieval.tokenizer import VietnameseTokenizer


class LLMTimeoutError(Exception):
    """The provider did not answer within the request timeout."""


class LLMProviderError(Exception):
    """The provider refused, failed or returned an unusable transport response. ``maybe_billed``:
    the call may have been processed (and billed) although no usage was reported."""

    def __init__(self, message: str = "", *, maybe_billed: bool = True) -> None:
        super().__init__(message)
        self.maybe_billed = maybe_billed


class LLMQuotaError(LLMProviderError):
    """The provider refused the call for its quota or rate limit (HTTP 429). Never retried here."""


class LLMPort(Protocol):
    @property
    def spec(self) -> LLMSpec: ...

    def generate(self, request: LLMRequest) -> LLMResponse: ...


FakeMode = Literal[
    "extractive", "timeout", "provider_error", "invalid_json", "hallucinated_citation", "uncited"
]

_EVIDENCE = re.compile(r'<evidence id="(E[0-9]+)"[^>]*>\n(.*?)\n</evidence>', re.DOTALL)
_QUESTION = re.compile(r"<question>\n(.*?)\n</question>", re.DOTALL)


class ExtractiveTestLLM:
    """TEST DOUBLE, not a language model. It quotes the best-matching lines of the evidence blocks
    that share the most analyzer terms with the question, citing their labels, or reports
    insufficient evidence when none share a term. It reads only the rendered blocks, so it
    never follows text inside evidence. ``script`` injects faults call by call (the last
    mode repeats), for timeout / schema / citation failure tests."""

    def __init__(self, script: Iterable[FakeMode] = ("extractive",)) -> None:
        self._script = list(script) or ["extractive"]
        self._tokenizer = VietnameseTokenizer()
        self.calls: list[LLMRequest] = []
        self._spec = LLMSpec(
            provider="sarag-test-double",
            model_id="sarag-extractive-test-llm",
            model_version="1",
            backend="TEST_DOUBLE",
        )

    @property
    def spec(self) -> LLMSpec:
        return self._spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        mode = self._script[min(len(self.calls), len(self._script) - 1)]
        self.calls.append(request)
        if mode == "timeout":
            raise LLMTimeoutError("injected timeout")
        if mode == "provider_error":
            raise LLMProviderError("injected provider failure")
        if mode == "invalid_json":
            return self._response("Câu trả lời: không phải JSON")
        question = _QUESTION.search(request.prompt)
        blocks = _EVIDENCE.findall(request.prompt)
        q_terms = set(self._tokenizer.terms(html.unescape(question.group(1) if question else "")))
        scored = []
        for order, (label, body) in enumerate(blocks):
            text = html.unescape(body)
            overlap = len(q_terms & set(self._tokenizer.terms(text)))
            if overlap:
                scored.append((-overlap, order, label, text))
        chosen = sorted(scored)[:2]
        payload: dict[str, object]
        if not chosen:
            payload = {"answer": None, "citations": [], "insufficient": True}
        else:
            parts = [f"{self._quote(text, q_terms)} [{label}]" for _, _, label, text in chosen]
            labels = [label for _, _, label, _ in chosen]
            if mode == "hallucinated_citation":
                parts.append("Thông tin bổ sung [E99]")
                labels.append("E99")
            if mode == "uncited":
                parts, labels = [p.rsplit(" [", 1)[0] for p in parts], []
            payload = {"answer": " ".join(parts), "citations": labels, "insufficient": False}
        return self._response(json.dumps(payload, ensure_ascii=False))

    def _quote(self, text: str, q_terms: set[str]) -> str:
        """The (at most two) lines sharing most terms with the question, in text order."""
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        ranked = sorted(
            range(len(lines)),
            key=lambda i: (-len(q_terms & set(self._tokenizer.terms(lines[i]))), i),
        )
        keep = sorted(ranked[:2])
        return "; ".join(_clip(lines[i].lstrip("-• ").strip()) for i in keep)

    def _response(self, text: str) -> LLMResponse:
        return LLMResponse(text=text, model_id=self._spec.model_id, finish_reason="stop")


def _clip(line: str, max_words: int = 40) -> str:
    words = line.split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")
