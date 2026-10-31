"""Opt-in real LLM adapter: any OpenAI-compatible ``/chat/completions`` endpoint.

Provider-neutral (a hosted free tier, a local Ollama/LM Studio server, ...). The base URL,
model and key come from the environment via the composition root; nothing here names or
pays for a provider. Stdlib HTTP only. Not exercised against a real provider in CI.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from sarag.domain.answer.llm import LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec

Transport = Callable[[urllib.request.Request, float], bytes]


def _urlopen(request: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body: bytes = response.read()
        return body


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
        if not base_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise ValueError("a remote LLM endpoint must use https")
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
