"""Which generation models a research run can use, read from the environment. Keys are never logged.

OpenAI, Gemini and Ollama all go through ``OpenAICompatibleLLM``: the same request, masking and
parsing, only another endpoint. Gemini's and Ollama's OpenAI-compatible endpoints have been
exercised with a recording transport only, unless a run's manifest says otherwise.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from sarag.adapters.llm import OpenAICompatibleLLM, Transport, _urlopen

_RETRIABLE = frozenset({408, 429, 500, 502, 503, 504})


def retrying(
    transport: Transport,
    *,
    attempts: int = 3,
    base_delay_s: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Transport:
    """A rate limit or a provider fault is retried with backoff; a client error is not."""

    def send(request: urllib.request.Request, timeout: float) -> bytes:
        for attempt in range(attempts):
            try:
                return transport(request, timeout)
            except urllib.error.HTTPError as exc:
                if exc.code not in _RETRIABLE or attempt == attempts - 1:
                    raise
                sleep(base_delay_s * 2**attempt)
        raise AssertionError("unreachable")  # pragma: no cover

    return send


@dataclass(frozen=True)
class ProviderProfile:
    name: Literal["openai", "gemini", "ollama"]
    base_url: str
    key_names: tuple[str, ...]
    backend: Literal["REMOTE_PROVIDER", "LOCAL_MODEL"]


PROFILES = {
    "openai": ProviderProfile(
        "openai", "https://api.openai.com/v1", ("OPENAI_API_KEY",), "REMOTE_PROVIDER"
    ),
    "gemini": ProviderProfile(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "REMOTE_PROVIDER",
    ),
    "ollama": ProviderProfile("ollama", "http://127.0.0.1:11434/v1", (), "LOCAL_MODEL"),
}


def credential_status(name: str, environ: Mapping[str, str] | None = None) -> str:
    """CONFIGURED or NOT_CONFIGURED: says which state, never a value."""
    env = os.environ if environ is None else environ
    profile = PROFILES[name]
    if not profile.key_names:
        return "NO_KEY_NEEDED"
    return "CONFIGURED" if any(env.get(k) for k in profile.key_names) else "NOT_CONFIGURED"


def build_llm(
    name: str,
    model_id: str,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport = _urlopen,
    token_limit_field: Literal["max_tokens", "max_completion_tokens"] = "max_tokens",
    attempts: int = 3,
) -> OpenAICompatibleLLM:
    """``attempts=1`` under a request budget: a hidden retry would be a request nobody counted."""
    env = os.environ if environ is None else environ
    profile = PROFILES[name]
    key = next((env[k] for k in profile.key_names if env.get(k)), None)
    if profile.key_names and key is None:
        raise ValueError(f"{name}: no credential in the environment")
    return OpenAICompatibleLLM(
        base_url=profile.base_url,
        model_id=model_id,
        model_version=model_id,
        api_key=key,
        provider=name,
        transport=retrying(transport, attempts=attempts),
        backend=profile.backend,
        token_limit_field=token_limit_field,
    )
