"""Opt-in real LLM adapters: any OpenAI-compatible ``/chat/completions`` endpoint (Gemini) and the
OpenAI Responses API.

Provider-neutral within the egress allowlist (Gemini or OpenAI over https, or a loopback
server; C5). The base URL, model and key come from the environment via the composition root;
nothing here names or pays for a provider. Stdlib HTTP only. Not exercised against a real
provider in CI.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sarag.adapters.egress import destination_allowed, fetch
from sarag.domain.answer.llm import LLMPort, LLMProviderError, LLMQuotaError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec

Transport = Callable[[urllib.request.Request, float], bytes]


def _urlopen(request: urllib.request.Request, timeout: float) -> bytes:
    # SEC9C-09: no redirect is followed (the key would go along) and the body is size-capped.
    return fetch(request, timeout)


@dataclass(frozen=True)
class ProviderConfig:
    """One LLM provider (§5). Keys live in their own Secret Manager secret (``secret_ref``),
    injected as ``key_env``; the retrieval engine and the frontend never see provider details.
    Limits per request are enforced by the generator (timeout, output tokens), per day and per user
    by the BFF
    (CHAT_* and CHAT_DAILY_TOKEN_BUDGET). No retry. ``fallback`` names the free provider that may
    answer when a paid one is not available (``sarag.app.llm_budget``); a free provider never falls
    back to a paid one. A paid provider needs USD caps, enforced before each call."""

    provider_id: str
    endpoint: str
    model_env: str
    key_env: str
    secret_ref: str
    opt_in_env: str
    opt_in_value: str
    enabled: bool
    default: bool = False
    retries: int = 0
    fallback: str | None = None
    spending_limit_usd: float = 0.0
    usage_tracking: str = "provider-reported tokens, settled by the BFF ledger"


PROVIDERS: Mapping[str, ProviderConfig] = {
    # Gemini API Free Tier only (owner's key); GEMINI_FREE_TIER_VERIFIED=1 once the project's
    # tier, model and data policy are verified. Budget 0 USD: no billing, no paid tier, no Vertex.
    "gemini": ProviderConfig(
        provider_id="gemini",
        endpoint="https://generativelanguage.googleapis.com/v1beta/openai",
        model_env="GEMINI_MODEL",
        key_env="GEMINI_API_KEY",
        secret_ref="gemini-api-key",
        opt_in_env="GEMINI_FREE_TIER_VERIFIED",
        opt_in_value="1",
        enabled=True,
    ),
    # Product default since v1.0.0-beta.3: paid, Standard tier, prepaid credit, USD caps in
    # OPENAI_DAILY_USD_CAP and OPENAI_TOTAL_USD_CAP (replay.llm_spend).
    "openai": ProviderConfig(
        provider_id="openai",
        endpoint="https://api.openai.com/v1",
        model_env="OPENAI_MODEL",
        key_env="OPENAI_API_KEY",
        secret_ref="openai-api-key",
        opt_in_env="OPENAI_ENABLED",
        opt_in_value="true",
        enabled=True,
        default=True,
        fallback="gemini",
        spending_limit_usd=1.50,
        usage_tracking="provider-reported tokens: BFF token ledger and the API USD ledger",
    ),
}


@dataclass(frozen=True)
class ModelPrice:
    """Standard-tier price in nano-USD per token (0.10 USD per 1M tokens = 100)."""

    input: int
    cached_input: int
    cache_write: int
    output: int

    def worst_case_nanousd(self, request: LLMRequest) -> int:
        """An upper bound: a token is at least one UTF-8 byte, every input token at the dearest
        input rate, and the whole output allowance (it includes reasoning tokens)."""
        schema = json.dumps(request.json_schema)
        size = sum(len(t.encode("utf-8")) for t in (request.system, request.prompt, schema)) + 256
        return size * max(self.input, self.cache_write) + request.max_output_tokens * self.output

    def nanousd(self, r: LLMResponse) -> int | None:
        """The cost of the reported usage; None when the provider reported none."""
        if r.input_tokens is None or r.output_tokens is None:
            return None
        cached, written = r.cached_input_tokens or 0, r.cache_write_tokens or 0
        plain = max(0, r.input_tokens - cached - written)
        return (
            plain * self.input
            + cached * self.cached_input
            + written * self.cache_write
            + r.output_tokens * self.output
        )


# https://developers.openai.com/api/docs/pricing, read 24/12/2026. Only a model listed here can be
# configured: a dearer model is a code change, not a setting.
OPENAI_PRICES: Mapping[str, ModelPrice] = {
    "gpt-6-luna": ModelPrice(input=100, cached_input=10, cache_write=125, output=500),
}
OPENAI_EFFORTS = frozenset({"none", "low"})


def configured_generation_provider(
    env: Mapping[str, str], *, name: str | None = None, transport: Transport = _urlopen
) -> LLMPort | None:
    """Provider composition for ``SARAG_GENERATION_PROVIDER=gemini|openai``, used by
    ``sarag.app.generation.configured_generator`` (the ``/api/v1/answer`` path). Each provider
    keeps its own opt-in; nothing here is enabled by default. ``name``: that provider instead of
    the configured one (the fallback)."""
    provider = name or env.get("SARAG_GENERATION_PROVIDER")
    if not provider:
        return None
    cfg = PROVIDERS.get(provider)
    if cfg is None:
        raise ValueError("unknown generation provider")
    if not cfg.enabled or env.get(cfg.opt_in_env) != cfg.opt_in_value:
        raise ValueError(
            "Gemini Free Tier verification required"
            if provider == "gemini"
            else f"{provider} generation is disabled"
        )
    model, key = env.get(cfg.model_env, ""), env.get(cfg.key_env, "")
    if not model.strip() or not key.strip():
        raise ValueError("generation model and provider credential are required")
    if provider == "openai":
        return OpenAIResponsesLLM(
            model_id=model,
            api_key=key,
            effort=env.get("OPENAI_REASONING_EFFORT", "none"),
            transport=transport,
        )
    return OpenAICompatibleLLM(
        base_url=cfg.endpoint,
        model_id=model,
        model_version=model,
        api_key=key,
        provider=provider,
        transport=transport,
    )


def _send(transport: Transport, request: urllib.request.Request, timeout_s: float) -> bytes:
    try:
        return transport(request, timeout_s)
    except TimeoutError:
        raise LLMTimeoutError("provider timeout") from None
    except urllib.error.HTTPError as exc:
        if exc.code == 429:  # rate limit, quota or credit: reported as such, never retried
            raise LLMQuotaError("provider quota exhausted", maybe_billed=False) from None
        raise LLMProviderError(
            f"provider HTTP failure: {type(exc).__name__} {exc.code}",
            maybe_billed=not 400 <= exc.code < 500,
        ) from None
    except urllib.error.URLError as exc:
        if isinstance(getattr(exc, "reason", None), TimeoutError):
            raise LLMTimeoutError("provider timeout") from None
        raise LLMProviderError(f"provider HTTP failure: {type(exc).__name__}") from None
    except OSError as exc:  # connection reset/aborted: a provider failure, not a crash
        raise LLMProviderError(f"provider connection failure: {type(exc).__name__}") from None


class OpenAIResponsesLLM:
    """OpenAI ``POST /v1/responses``: one stateless request (``store=false``), Standard processing,
    no tools, strict JSON schema output. No account or user identifier is sent."""

    URL = "https://api.openai.com/v1/responses"

    def __init__(
        self,
        *,
        model_id: str,
        api_key: str,
        effort: str = "none",
        transport: Transport = _urlopen,
    ) -> None:
        if model_id not in OPENAI_PRICES:
            raise ValueError("no price is recorded for this OpenAI model")
        if effort not in OPENAI_EFFORTS:
            raise ValueError("OPENAI_REASONING_EFFORT must be none or low")
        self._key, self._effort, self._transport = api_key, effort, transport
        self._spec = LLMSpec(
            provider="openai", model_id=model_id, model_version=model_id, backend="REMOTE_PROVIDER"
        )

    @property
    def spec(self) -> LLMSpec:
        return self._spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": self._spec.model_id,
            "instructions": request.system,
            "input": request.prompt,
            "reasoning": {"effort": self._effort},
            "max_output_tokens": request.max_output_tokens,
            "service_tier": "default",
            "store": False,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "grounded_answer",
                    "schema": request.json_schema,
                    "strict": True,
                }
            },
        }
        raw = _send(
            self._transport,
            urllib.request.Request(
                self.URL,
                data=json.dumps(body).encode("utf-8"),
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._key}",
                },
                method="POST",
            ),
            request.timeout_s,
        )
        try:
            data: Any = json.loads(raw)
            status = data["status"]
            parts = [
                c
                for item in data["output"]
                if item.get("type") == "message"
                for c in item.get("content") or []
            ]
            usage = data.get("usage") or {}
            tin, tout = (
                usage.get("input_tokens_details") or {},
                usage.get("output_tokens_details") or {},
            )
            text = "".join(c["text"] for c in parts if c.get("type") == "output_text")
            if any(c.get("type") == "refusal" for c in parts):
                # The model declined: an abstention, not a service failure (no second provider).
                text = json.dumps({"answer": None, "citations": [], "insufficient": True})
            elif status == "failed":
                raise LLMProviderError("provider reported a failed response")
            elif status != "completed":
                text = ""  # cut off: an incomplete answer is never shown (OUTPUT_SCHEMA_INVALID)
            return LLMResponse(
                text=text,
                model_id=str(data.get("model") or self._spec.model_id),
                finish_reason=str((data.get("incomplete_details") or {}).get("reason") or status),
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                provider="openai",
                cached_input_tokens=tin.get("cached_tokens"),
                cache_write_tokens=tin.get("cache_write_tokens"),
                reasoning_tokens=tout.get("reasoning_tokens"),
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            raise LLMProviderError("provider returned an unexpected payload") from None


class OpenAICompatibleLLM:
    def __init__(
        self,
        *,
        base_url: str,
        model_id: str,
        model_version: str,
        api_key: str | None,
        provider: str = "openai-compatible",
        transport: Transport = _urlopen,
    ) -> None:
        if not destination_allowed(base_url.rstrip("/") + "/chat/completions"):
            raise ValueError("LLM endpoint not on the egress allowlist (C5)")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._key = api_key
        self._transport = transport
        self._spec = LLMSpec(
            provider=provider,
            model_id=model_id,
            model_version=model_version,
            backend="REMOTE_PROVIDER",
        )

    @property
    def spec(self) -> LLMSpec:
        return self._spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        body = {
            "model": self._spec.model_id,
            "messages": [
                {"role": "system", "content": request.system},
                {"role": "user", "content": request.prompt},
            ],
            "max_tokens": request.max_output_tokens,
            "temperature": request.temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "grounded_answer", "schema": request.json_schema},
            },
        }
        if self._spec.provider == "openai":
            body["max_completion_tokens"] = body.pop("max_tokens")
            body.pop("temperature")
            body["store"] = False
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        http_request = urllib.request.Request(
            self._url, data=json.dumps(body).encode("utf-8"), headers=headers, method="POST"
        )
        raw = _send(self._transport, http_request, request.timeout_s)
        try:
            data: Any = json.loads(raw)
            choice = data["choices"][0]
            usage = data.get("usage") or {}
            return LLMResponse(
                text=choice["message"]["content"] or "",
                model_id=str(data.get("model") or self._spec.model_id),
                finish_reason=choice.get("finish_reason"),
                input_tokens=usage.get("prompt_tokens"),
                output_tokens=usage.get("completion_tokens"),
                provider=self._spec.provider,
            )
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMProviderError("provider returned an unexpected payload") from None
