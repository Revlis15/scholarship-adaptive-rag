"""Grounded generation for the unified chat path (``POST /api/v1/answer``).

retrieved ``ContextPack`` (``sarag.pipeline.context``) -> prompt ``baseline-grounded-v1``
(``sarag.domain.answer.prompt``: escaped evidence blocks, strict JSON output) -> ``LLMPort``
(the extractive test double, or an OpenAI-compatible provider from ``sarag.adapters.llm``) ->
labels checked against this request's evidence only.

One provider call per request: the BFF holds one budget reservation for it (V12-SEC-02), so there
is no repair attempt here; an invalid output is an error and is charged in full by the BFF. Only
the paid provider has a fallback, one call to the free provider when it is not available
(``sarag.app.llm_budget``). The output allowance is capped so prompt + output fit the reserved
tokens.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sarag.contracts.errors import ContractError
from sarag.domain.answer import prompt as prompts
from sarag.domain.answer.llm import (
    ExtractiveTestLLM,
    LLMPort,
    LLMProviderError,
    LLMQuotaError,
    LLMTimeoutError,
)
from sarag.domain.answer.models import LLMRequest
from sarag.pipeline.context import ContextPack, Evidence

MIN_OUTPUT_TOKENS = 64
PROMPT_OVERHEAD = 64


def estimate_tokens(text: str) -> int:
    """The BFF's conservative estimate (``web/lib/server/ratelimit.mjs`` estimateTokens): half a
    token per character. Used to fit a call into its reservation and, for a provider that reports
    no usage (the test double), as the reported usage."""
    return math.ceil(len(text) / 2)


class GenerationError(Exception):
    """``code`` is the public error code; the cause stays server-side."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Generated:
    answer: str | None  # None: the model reported insufficient evidence
    cited: list[Evidence]
    reason: str | None  # ABSTAIN reason when nothing is cited
    input_tokens: int | None
    output_tokens: int | None
    usage_source: str  # "provider" | "estimate" | "unknown"
    prompt_sha256: str
    # What really answered: provider, model_id and, after a fallback, its reason.
    served_by: dict[str, str]


def render(question: str, history: Sequence[Mapping[str, str]], pack: ContextPack) -> str:
    """Same block format as ``prompts.render`` (escaped), over pipeline evidence. Earlier turns are
    data in a ``<history>`` block; retrieval used the question only."""
    blocks = []
    if history:
        turns = "\n".join(
            f"{'Người hỏi' if h['role'] == 'user' else 'Trợ lý'}: {prompts.escape(h['content'])}"
            for h in history
        )
        blocks.append(f"<history>\n{turns}\n</history>")
    blocks.append(f"<question>\n{prompts.escape(question)}\n</question>")
    for rank, e in enumerate(pack.evidence, start=1):
        blocks.append(
            f'<evidence id="{e.label}" rank="{rank}">\n{prompts.escape(e.text)}\n</evidence>'
        )
    return "\n\n".join(blocks)


# D2-06: below this many seconds left for the caller, a model call is not started.
MIN_CALL_S = 3.0


class GroundedGenerator:
    def __init__(
        self,
        llm: LLMPort,
        *,
        max_output_tokens: int = 400,
        timeout_s: float = 20.0,
        mode: str | None = None,
    ) -> None:
        self.llm = llm
        self.max_output_tokens = max_output_tokens
        self.timeout_s = timeout_s
        # F-02: the configured generation mode (SARAG_GENERATION_PROVIDER). A test double is
        # always "test-double"; a remote model never is, so the mode cannot hide a network call.
        test_double = llm.spec.backend == "TEST_DOUBLE"
        self.mode = mode or ("test-double" if test_double else llm.spec.provider)
        if (self.mode == "test-double") != test_double:
            raise ValueError("generation mode does not match the model backend")
        # Other modes a BFF may authorise on this API (F-02). A web release whose privacy text
        # names Gemini only signs "gemini": its questions go to Gemini and never to OpenAI.
        self.alternates: dict[str, GroundedGenerator] = {}

    def for_mode(self, mode: str | None) -> GroundedGenerator | None:
        """The generator the authorised mode allows; None: refuse before retrieval."""
        return self if mode == self.mode else self.alternates.get(mode or "")

    @property
    def spec(self) -> dict[str, str]:
        s = self.llm.spec
        return {"provider": s.provider, "model_id": s.model_id, "backend": s.backend}

    def generate(
        self,
        question: str,
        history: Sequence[Mapping[str, str]],
        pack: ContextPack,
        budget_tokens: int,
        *,
        deadline_s: float | None = None,
    ) -> Generated:
        """``deadline_s``: the seconds the caller still waits (D2-06). The model call gets at most
        that long (and never more than ``timeout_s``); with less than ``MIN_CALL_S`` left there is
        no call at all (``DEADLINE_TOO_SHORT``), since its answer could not reach the caller."""
        if deadline_s is not None and deadline_s < MIN_CALL_S:
            raise GenerationError("DEADLINE_TOO_SHORT")  # refused before any provider call
        rendered = render(question, history, pack)
        prompt_in = (
            estimate_tokens(prompts.SYSTEM_PROMPT) + estimate_tokens(rendered) + PROMPT_OVERHEAD
        )
        allowance = min(self.max_output_tokens, budget_tokens - prompt_in)
        if allowance < MIN_OUTPUT_TOKENS:
            raise GenerationError("BUDGET_TOO_SMALL")  # refused before any provider call
        request = LLMRequest(
            system=prompts.SYSTEM_PROMPT,
            prompt=rendered,
            max_output_tokens=allowance,
            temperature=0.2,
            timeout_s=self.timeout_s if deadline_s is None else min(self.timeout_s, deadline_s),
            json_schema=prompts.RESPONSE_SCHEMA,
        )
        sha = prompts.prompt_sha256(prompts.SYSTEM_PROMPT, rendered)
        try:
            response = self.llm.generate(request)
        except LLMTimeoutError:
            raise GenerationError("UPSTREAM_TIMEOUT") from None
        except LLMQuotaError:
            raise GenerationError("UPSTREAM_QUOTA_EXHAUSTED") from None
        except LLMProviderError:
            raise GenerationError("MODEL_PROVIDER_ERROR") from None
        served = {
            "provider": response.provider or self.llm.spec.provider,
            "model_id": response.model_id,
        }
        if response.fallback_reason:
            served["fallback_reason"] = response.fallback_reason
        if response.usage_incomplete:
            used_in, used_out, source = None, None, "unknown"  # the BFF charges in full
        elif response.input_tokens is not None and response.output_tokens is not None:
            used_in, used_out, source = response.input_tokens, response.output_tokens, "provider"
        elif self.llm.spec.backend == "TEST_DOUBLE":
            used_in, used_out, source = prompt_in, estimate_tokens(response.text), "estimate"
        else:
            used_in, used_out, source = None, None, "unknown"  # the BFF charges in full
        try:
            parsed = prompts.parse(response.text)
        except ContractError:
            raise GenerationError("OUTPUT_SCHEMA_INVALID") from None
        by_label = {e.label: e for e in pack.evidence}

        def done(answer: str | None, cited: list[Evidence], reason: str | None) -> Generated:
            return Generated(answer, cited, reason, used_in, used_out, source, sha, served)

        if parsed.insufficient:
            return done(None, [], "MODEL_REPORTED_INSUFFICIENT")
        used = list(
            dict.fromkeys([*parsed.citations, *prompts.INLINE_LABEL.findall(parsed.answer or "")])
        )
        if not parsed.answer or not used:
            return done(None, [], "UNCITED_ANSWER")
        if any(not prompts.LABEL.fullmatch(c) or c not in by_label for c in used):
            return done(None, [], "INVALID_CITATION")  # fabricated or foreign label
        cited = sorted((by_label[c] for c in used), key=lambda e: int(e.label[1:]))
        return done(parsed.answer, cited, None)


def configured_generator(env: Mapping[str, str] | None = None) -> GroundedGenerator | None:
    """``SARAG_GENERATION_PROVIDER``: ``test-double`` (no network), ``gemini`` or ``openai``
    (``sarag.adapters.llm``, each behind its own opt-in); unset means no generation endpoint.
    ``openai`` is paid: it needs both USD caps and the shared ledger, and may name ``gemini`` in
    ``SARAG_GENERATION_FALLBACK_PROVIDER``."""
    env = os.environ if env is None else env
    name = env.get("SARAG_GENERATION_PROVIDER", "")
    if not name:
        return None
    llm: LLMPort
    fallback: LLMPort | None = None
    if name == "test-double":
        llm = ExtractiveTestLLM()
    else:
        from sarag.adapters.llm import configured_generation_provider

        provider = configured_generation_provider(env)
        if provider is None:
            raise AssertionError()
        llm = provider
        if name == "openai":
            llm, fallback = _paid(env, provider)
    out = int(env.get("SARAG_GENERATION_MAX_OUTPUT_TOKENS", "400"))
    timeout = float(env.get("SARAG_GENERATION_TIMEOUT_S", "20"))
    if not 64 <= out <= 4000 or not 1 <= timeout <= 25:
        raise ValueError("generation limits out of range")
    generator = GroundedGenerator(llm, max_output_tokens=out, timeout_s=timeout, mode=name)
    if fallback is not None:
        generator.alternates["gemini"] = GroundedGenerator(
            fallback, max_output_tokens=out, timeout_s=timeout, mode="gemini"
        )
    return generator


def _paid(env: Mapping[str, str], primary: LLMPort) -> tuple[LLMPort, LLMPort | None]:
    from sarag.adapters.llm import OPENAI_PRICES, configured_generation_provider
    from sarag.app.llm_budget import FallbackLLM, PgSpendLedger, SpendCaps

    url = env.get("SARAG_REPLAY_DATABASE_URL")
    try:
        caps = SpendCaps.usd(float(env["OPENAI_DAILY_USD_CAP"]), float(env["OPENAI_TOTAL_USD_CAP"]))
    except (KeyError, ValueError):
        raise ValueError("a paid provider needs OPENAI_DAILY_USD_CAP and _TOTAL_USD_CAP") from None
    if not url:
        raise ValueError("a paid provider needs the shared spend ledger")
    other = env.get("SARAG_GENERATION_FALLBACK_PROVIDER", "")
    if other not in ("", "gemini"):
        raise ValueError("only the free provider can be a fallback")
    fallback = configured_generation_provider(env, name="gemini") if other else None
    price = OPENAI_PRICES[primary.spec.model_id]
    return FallbackLLM(primary, fallback, PgSpendLedger(url, caps), price), fallback


def public_usage(g: Generated) -> dict[str, Any]:
    return {
        "input_tokens": g.input_tokens,
        "output_tokens": g.output_tokens,
        "source": g.usage_source,
    }
