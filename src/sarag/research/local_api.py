"""A loopback-only API for trying the app locally. Off by default and not deployable.

Run: SARAG_RESEARCH_LOCAL=true python -m sarag.research.local_api

It is the same FastAPI app and the same assertion check as staging. It differs only in what it
serves, and its labels say so. SYNTHETIC_DEMO: the synthetic fixtures through the real sandbox
build. HUST_EXPLORATORY: the exploratory index of QA-indexable sources. That is not candidate
serving: it has no build, admission or release, and official serving of HUST stays blocked
(SERVING_BLOCKED_N10). It refuses to start outside a developer's machine and has no entry in
pyproject, Dockerfile or render.yaml.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import FastAPI

from sarag.app.bootstrap import build_container, build_sandbox_rag
from sarag.app.http import ApiSettings, create_app
from sarag.domain.answer.llm import ExtractiveTestLLM, LLMPort
from sarag.domain.answer.service import BaselineAnswerService
from sarag.domain.retrieval.dense import EmbeddingPort, HashingTestEmbedder
from sarag.research.outbound import GuardedLLM, redact
from sarag.research.providers import build_llm

LOOPBACK = "127.0.0.1"
_HOSTED = ("RENDER", "RENDER_SERVICE_ID", "NETLIFY", "VERCEL", "KUBERNETES_SERVICE_HOST", "CI")
MODES = ("SYNTHETIC_DEMO", "HUST_EXPLORATORY")


class ResearchApiRefused(RuntimeError):
    pass


def check_allowed(env: Mapping[str, str]) -> None:
    if env.get("SARAG_RESEARCH_LOCAL", "").lower() != "true":
        raise ResearchApiRefused("set SARAG_RESEARCH_LOCAL=true to start this research API")
    if env.get("SARAG_ENV", "local") != "local":
        raise ResearchApiRefused("this research API runs only with SARAG_ENV=local")
    hosted = [name for name in _HOSTED if env.get(name)]
    if hosted:
        raise ResearchApiRefused(f"this research API does not run on a host ({hosted[0]})")


def labels_for(mode: str, llm: LLMPort) -> tuple[str, ...]:
    spec = llm.spec
    model = (
        "TEST_DOUBLE" if spec.backend == "TEST_DOUBLE" else f"LLM:{spec.provider}/{spec.model_id}"
    )
    if mode == "SYNTHETIC_DEMO":
        return ("LOCAL_RESEARCH", "SYNTHETIC_ONLY", model, "NON_BENCHMARK")
    return ("LOCAL_RESEARCH", "HUST_EXPLORATORY", "NOT_ADMITTED", model, "NON_BENCHMARK")


def public_filter(data: dict[str, Any]) -> dict[str, Any]:
    """What a research mode may show: nothing that no decision allows out."""
    if isinstance(data.get("answer"), str):
        data["answer"] = redact(data["answer"])[0]
    for citation in data.get("citations", ()):
        citation["excerpt"] = redact(citation["excerpt"])[0]
    return data


@dataclass(frozen=True)
class _ExploratoryRag:
    service: BaselineAnswerService
    build_id: str
    fixture_names: dict[str, str]
    retrieval: Any


def _hust_rag(
    dataset: Path, embedder: EmbeddingPort, llm: LLMPort, principals: list[str], backend: str
) -> _ExploratoryRag:
    from sarag.app.corpus import CHUNK_CONFIG, load_corpus
    from sarag.domain.knowledge.contacts import publisher_domain
    from sarag.research.exploratory import (
        ExploratoryIndex,
        ExploratoryRetriever,
        RetrievalMode,
        structure_chunks,
    )

    corpus = load_corpus(dataset)
    metadata = (dataset / "derived" / "source_metadata.json").read_text("utf-8")
    import json

    urls = json.loads(metadata)
    chunks = []
    names: dict[str, str] = {}
    for entry in corpus.entries:
        result = corpus.ingest(entry)
        if not result.indexable:  # HOLD and WARN sources stay out, as in a corpus build
            continue
        names[str(entry.variant_id)] = entry.source_id
        chunks += structure_chunks(
            result.document,
            entry.source_id,
            entry.variant_id,
            corpus.registry.scopes_for(entry.variant_id)[0].scope_id,
            CHUNK_CONFIG.max_chars,
            publisher=publisher_domain(urls[entry.source_id].get("original_url") or ""),
        )
    index = ExploratoryIndex(chunks, embedder, dense_backend=backend)  # type: ignore[arg-type]
    retriever = ExploratoryRetriever(index, RetrievalMode.HYBRID_RRF, principals, experiment="E2")
    build_id = retriever.build_id
    service = BaselineAnswerService(retriever, lambda: build_id, llm, disclosed=retriever.disclosed)
    config = SimpleNamespace(profile_id=retriever.profile_id, model=retriever.model)
    return _ExploratoryRag(
        service, build_id, names, SimpleNamespace(retriever=SimpleNamespace(config=config))
    )


def build_app(env: Mapping[str, str] | None = None, *, llm: LLMPort | None = None) -> FastAPI:
    env = os.environ if env is None else env
    check_allowed(env)
    mode = env.get("SARAG_RESEARCH_MODE", "SYNTHETIC_DEMO")
    if mode not in MODES:
        raise ResearchApiRefused(f"unknown mode: choose one of {MODES}")
    api = ApiSettings.from_env({**env, "SARAG_DEMO_ENABLED": "true"})
    principals = [t.strip().lower() for t in api.testers]
    if llm is None:
        provider = env.get("SARAG_RESEARCH_LLM", "test-double")
        if provider == "test-double":
            llm = ExtractiveTestLLM()
        else:
            llm = GuardedLLM(
                build_llm(provider, env["SARAG_RESEARCH_MODEL"]),
                max_calls=int(env.get("SARAG_RESEARCH_MAX_CALLS", "100")),
                max_tokens=int(env.get("SARAG_RESEARCH_MAX_TOKENS", "100000")),
            )
    embedder: EmbeddingPort
    backend = "TEST_DOUBLE"
    if env.get("SARAG_RESEARCH_EMBEDDER", "test-hashing") == "local-model":
        from sarag.adapters.embeddings import SentenceTransformerEmbedder
        from sarag.domain.index.builds import VersionedModelSpec

        embedder = SentenceTransformerEmbedder(
            VersionedModelSpec(
                model_id="intfloat/multilingual-e5-small",
                revision="614241f622f53c4eeff9890bdc4f31cfecc418b3",
                dimension=384,
                query_prefix="query: ",
                passage_prefix="passage: ",
                max_seq_length=512,
            ),
            batch_size=16,
        )
        backend = "LOCAL_MODEL"
    else:
        embedder = HashingTestEmbedder()
    rag: Any
    if mode == "SYNTHETIC_DEMO":
        rag = build_sandbox_rag(build_container(), embedder, llm, principals)
    else:
        rag = _hust_rag(
            Path(env.get("SARAG_DATASET", "dataset")), embedder, llm, principals, backend
        )
    return create_app(api, rag=rag, labels=labels_for(mode, llm), public_filter=public_filter)


def main() -> None:  # pragma: no cover - process entry point for a developer's machine
    import uvicorn

    app = build_app()
    uvicorn.run(app, host=LOOPBACK, port=int(os.environ.get("PORT", "8765")))


if __name__ == "__main__":  # pragma: no cover
    main()
