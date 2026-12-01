"""Opt-in real LLM adapter: any OpenAI-compatible ``/chat/completions`` endpoint.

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
from typing import Any

from sarag.adapters.egress import destination_allowed, fetch
from sarag.domain.answer.llm import LLMPort, LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec

Transport = Callable[[urllib.request.Request, float], bytes]


def _urlopen(request: urllib.request.Request, timeout: float) -> bytes:
    # SEC9C-09: no redirect is followed (the key would go along) and the body is size-capped.
    return fetch(request, timeout)


def configured_generation_provider(
    env: Mapping[str, str], *, transport: Transport = _urlopen
) -> LLMPort | None:
    """Provider composition for ``SARAG_GENERATION_PROVIDER=gemini|openai``, used by
    ``sarag.app.generation.configured_generator`` (the ``/api/v1/answer`` path). Each provider
    keeps its own opt-in; nothing here is enabled by default."""
    provider = env.get("SARAG_GENERATION_PROVIDER")
    if not provider:
        return None
    if provider == "gemini":
        if env.get("GEMINI_FREE_TIER_VERIFIED") != "1":
            raise ValueError("Gemini Free Tier verification required")
        base_url = "https://generativelanguage.googleapis.com/v1beta/openai"
        model = env.get("GEMINI_MODEL", "")
        key = env.get("GEMINI_API_KEY", "")
    elif provider == "openai":
        if env.get("OPENAI_ENABLED") != "true":
            raise ValueError("OpenAI generation is disabled")
        base_url = "https://api.openai.com/v1"
        model = env.get("OPENAI_MODEL", "")
        key = env.get("OPENAI_API_KEY", "")
    else:
        raise ValueError("unknown generation provider")
    if not model.strip() or not key.strip():
        raise ValueError("generation model and provider credential are required")
    return OpenAICompatibleLLM(
        base_url=base_url,
        model_id=model,
        model_version=model,
        api_key=key,
        provider=provider,
        transport=transport,
    )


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
        try:
            raw = self._transport(http_request, request.timeout_s)
        except TimeoutError:
            raise LLMTimeoutError("provider timeout") from None
        except urllib.error.URLError as exc:
            if isinstance(getattr(exc, "reason", None), TimeoutError):
                raise LLMTimeoutError("provider timeout") from None
            raise LLMProviderError(f"provider HTTP failure: {type(exc).__name__}") from None
        except OSError as exc:  # connection reset/aborted: a provider failure, not a crash
            raise LLMProviderError(f"provider connection failure: {type(exc).__name__}") from None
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
            )
        except (ValueError, KeyError, IndexError, TypeError):
            raise LLMProviderError("provider returned an unexpected payload") from None
