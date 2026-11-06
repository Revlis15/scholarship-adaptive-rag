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
from typing import Any, Literal

from sarag.domain.answer.llm import LLMProviderError, LLMTimeoutError
from sarag.domain.answer.models import LLMRequest, LLMResponse, LLMSpec
from sarag.domain.knowledge.contacts import mask_person_contacts

Transport = Callable[[urllib.request.Request, float], bytes]

# Contract of this adapter (IR-07, RIR-04). Every text it sends is covered: ``system`` and
# ``prompt`` are masked. A JSON schema is walked by keyword position, because the same word means
# different things in different places. An annotation does not affect validation, so it is masked.
# A property name, an enum, a const, a default or an example is part of what the schema means: a
# person-named address there refuses the request and nothing is rewritten, so the set of valid
# answers cannot change silently. A dictionary inside ``const`` is a value, not a schema.
_SCHEMA_ANNOTATIONS = frozenset({"description", "title", "$comment"})
_ONE_SCHEMA = frozenset(
    {
        "additionalItems",
        "additionalProperties",
        "contains",
        "contentSchema",
        "else",
        "if",
        "items",
        "not",
        "propertyNames",
        "then",
        "unevaluatedItems",
        "unevaluatedProperties",
    }
)
_LIST_OF_SCHEMAS = frozenset({"allOf", "anyOf", "items", "oneOf", "prefixItems"})
_MAP_OF_SCHEMAS = frozenset(
    {"$defs", "definitions", "dependentSchemas", "patternProperties", "properties"}
)
_REFUSED = "the request schema holds a personal contact"


def _refuse_contacts(value: Any) -> None:
    """Semantic data: leave it exactly as it is, or do not send it."""
    if isinstance(value, str):
        if mask_person_contacts(value) != value:
            raise LLMProviderError(_REFUSED)
    elif isinstance(value, dict):
        for key, item in value.items():
            _refuse_contacts(key)
            _refuse_contacts(item)
    elif isinstance(value, list):
        for item in value:
            _refuse_contacts(item)


def _schema_outbound(node: Any) -> Any:
    """``node`` is a schema: a dictionary, or a boolean schema."""
    if not isinstance(node, dict):
        _refuse_contacts(node)
        return node
    out: dict[str, Any] = {}
    for key, value in node.items():
        _refuse_contacts(key)
        if key in _SCHEMA_ANNOTATIONS and isinstance(value, str):
            out[key] = mask_person_contacts(value)
        elif key in _MAP_OF_SCHEMAS and isinstance(value, dict):
            for name in value:
                _refuse_contacts(name)
            out[key] = {name: _schema_outbound(item) for name, item in value.items()}
        elif key in _LIST_OF_SCHEMAS and isinstance(value, list):
            out[key] = [_schema_outbound(item) for item in value]
        elif key in _ONE_SCHEMA:
            out[key] = _schema_outbound(value)
        else:  # const, enum, default, examples, pattern, required, an unknown keyword: values
            _refuse_contacts(value)
            out[key] = value
    return out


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
        backend: Literal["REMOTE_PROVIDER", "LOCAL_MODEL"] = "REMOTE_PROVIDER",
        token_limit_field: Literal["max_tokens", "max_completion_tokens"] = "max_tokens",
    ) -> None:
        if not base_url.startswith(("https://", "http://127.0.0.1", "http://localhost")):
            raise ValueError("a remote LLM endpoint must use https")
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._key = api_key
        self._transport = transport
        self._token_limit_field = token_limit_field
        self._spec = LLMSpec(
            provider=provider,
            model_id=model_id,
            model_version=model_version,
            backend=backend,
        )

    @property
    def spec(self) -> LLMSpec:
        return self._spec

    def generate(self, request: LLMRequest) -> LLMResponse:
        schema = _schema_outbound(request.json_schema)
        disclosed = request.disclosed_contacts
        body = {
            "model": self._spec.model_id,
            "messages": [
                # The last point before an external provider, for any caller of this adapter.
                {"role": "system", "content": mask_person_contacts(request.system)},
                {
                    "role": "user",
                    "content": mask_person_contacts(request.prompt, disclosed=disclosed),
                },
            ],
            self._token_limit_field: request.max_output_tokens,
            "temperature": request.temperature,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "grounded_answer", "schema": schema},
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
