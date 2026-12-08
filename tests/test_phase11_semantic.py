"""Gold semantic provider checks with synthetic documents and a local model double."""

import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import Mock

import pytest

from elt_allowlist import KEYS, signed
from sarag.adapters.blobstore import LocalBlobStore
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.jobs.admission import AdmissionDenied, verify_allowlist
from sarag.jobs.approve import approve_seal
from sarag.jobs.elt import run_elt
from sarag.jobs.gold_integration import integration_controls, manifest_bytes
from sarag.pipeline.config import EmbeddingConfig
from sarag.pipeline.embedding import EmbeddingError, GeminiEmbedder, LocalModelEmbedder
from sarag.storage.postgres import PgIndexSearch, RagRepository, connect
from test_gold_integration import fixture
from test_phase7_synthetic import synth_db  # noqa: F401 (fixture)
from test_phase9c_focused import _roles


def semantic_config() -> EmbeddingConfig:
    return EmbeddingConfig(
        provider="sentence_transformers",
        model_id="test/semantic",
        revision="a" * 40,
        dimension=2,
        max_seq_length=32,
        query_prefix="query: ",
        passage_prefix="passage: ",
    )


def test_local_semantic_loads_only_local_weights_and_applies_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inner = Mock()
    inner.embed.return_value = [[3, 4]]
    model = Mock(return_value=inner)
    monkeypatch.setattr("sarag.pipeline.embedding.SentenceTransformerEmbedder", model)
    config = semantic_config()
    embedder = LocalModelEmbedder(config)
    model.assert_not_called()
    assert embedder.embed_documents(["tin học bổng"]) == [[0.6, 0.8]]
    inner.embed.assert_called_once_with(["passage: tin học bổng"])
    assert embedder.embed_query("học ở đâu?") == [0.6, 0.8]
    inner.embed.assert_called_with(["query: học ở đâu?"])
    model.assert_called_once_with(
        config.spec(), local_files_only=True, batch_size=config.batch_size
    )
    inner.embed.return_value = [[1]]
    with pytest.raises(EmbeddingError, match="dimensions"):
        embedder.embed_query("wrong output shape")


@pytest.mark.skipif(not os.environ.get("SARAG_TEST_RAG_ADMIN_URL"), reason="needs isolated DB")
def test_semantic_models_seal_and_cache_separately(
    synth_db: dict[str, str],  # noqa: F811 (fixture)
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = _roles(synth_db)
    catalog, artifact = fixture("STRICT_VERIFIED")
    now = datetime.now(UTC)
    manifest, base, payload = integration_controls(
        catalog,
        issued_at=now - timedelta(seconds=10),
        expires_at=now + timedelta(minutes=5),
        epoch=2,
    )
    key = payload.binding.manifest_key
    data = manifest_bytes(manifest)
    root = tmp_path / "input"
    (root / key).parent.mkdir(parents=True)
    (root / key).write_bytes(data)
    (root / manifest.documents[0].raw_key).write_bytes(artifact)
    raw = GoldEltInputStore(root, catalog, key)
    store = LocalBlobStore(tmp_path / "derived")
    model = Mock()
    model.return_value.embed.return_value = [[3, 4]]
    monkeypatch.setattr("sarag.pipeline.embedding.SentenceTransformerEmbedder", model)
    for revision in ("a" * 40, "b" * 40):
        embedding = semantic_config().model_copy(update={"revision": revision})
        config = base.model_copy(update={"embedding": embedding})
        index = f"fixture-semantic-{revision[:1]}"
        binding = payload.binding.model_copy(
            update={
                "index_id": index,
                "pipeline_config_hash": config.config_hash,
            }
        )
        envelope = signed(
            payload.model_copy(
                update={
                    "binding": binding,
                }
            ).model_dump(mode="json", by_alias=True)
        )
        approved = verify_allowlist(envelope, KEYS, corpus_label=manifest.corpus_label)
        with connect(db["approver"]) as conn:
            assert approve_seal(
                conn,
                allowlist_bytes=envelope,
                keys=KEYS,
                manifest_bytes=data,
                manifest_key=key,
                config=config,
                index_id=index,
            ).recorded
        with connect(db["rag"]) as conn:
            result = run_elt(
                store=store,
                raw_store=raw,
                repo=RagRepository(conn),
                manifest_key=key,
                config=config,
                embedder=LocalModelEmbedder(embedding),
                index_id=index,
                allowlist=approved,
                parsers={"application/json": GoldJsonImporter(catalog)},
                log=lambda *a, **kw: None,
            )
            assert result.status == "SUCCEEDED" and result.index_state == "SEALED"
            assert result.counts["embed:DONE"] == 1
        with connect(db["reader"]) as conn:
            reader = PgIndexSearch(conn, index)
            assert reader.model_key == embedding.model_key
            assert reader.content_digest == reader.content_digest_now()
    assert model.call_count == 2
    with connect(db["reader"]) as conn:
        count = conn.execute(
            "SELECT count(DISTINCT model_key) FROM rag.chunk_embeddings"
        ).fetchone()
        assert count == (2,)


@pytest.mark.parametrize(
    "update",
    [{"revision": "main"}, {"max_seq_length": None}, {"query_task_type": "RETRIEVAL_QUERY"}],
)
def test_local_semantic_requires_effective_pins(update: dict[str, Any]) -> None:
    with pytest.raises(EmbeddingError, match="pinned revision"):
        LocalModelEmbedder(semantic_config().model_copy(update=update))


def test_model_keys_track_encoding_and_weights() -> None:
    config = semantic_config()
    changed = [
        {"model_id": "test/other"},
        {"revision": "b" * 40},
        {"dimension": 4},
        {"query_prefix": "instruction: "},
        {"passage_prefix": ""},
        {"max_seq_length": 64},
    ]
    assert all(config.model_copy(update=u).model_key != config.model_key for u in changed)
    assert config.model_key != EmbeddingConfig().model_key


@pytest.mark.parametrize("case", ["semantic", "old_hashing_approval", "remote_provider"])
def test_gold_semantic_respects_signed_pipeline_and_runtime_type(
    case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog, _ = fixture("STRICT_VERIFIED")
    now = datetime.now(UTC)
    manifest, base, payload = integration_controls(
        catalog,
        issued_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(minutes=2),
        epoch=2,
    )
    embedding = semantic_config()
    if case == "remote_provider":
        embedding = embedding.model_copy(update={"provider": "gemini"})
    config = base.model_copy(update={"embedding": embedding})
    binding = payload.binding
    if case != "old_hashing_approval":
        binding = binding.model_copy(update={"pipeline_config_hash": config.config_hash})
    allowlist = verify_allowlist(
        signed(
            payload.model_copy(update={"binding": binding}).model_dump(mode="json", by_alias=True)
        ),
        KEYS,
        corpus_label=payload.corpus_label,
    )
    path = tmp_path / binding.manifest_key
    path.parent.mkdir()
    path.write_bytes(manifest_bytes(manifest))
    model = Mock()
    monkeypatch.setattr("sarag.pipeline.embedding.SentenceTransformerEmbedder", model)
    embedder = (
        GeminiEmbedder(embedding, "synthetic-unused")
        if case == "remote_provider"
        else LocalModelEmbedder(embedding)
    )
    repo = Mock()
    repo.revocations.return_value = (0, frozenset())
    stopped = RuntimeError("reached approved registry")
    repo.register_model.side_effect = stopped
    if case == "semantic":
        with pytest.raises(RuntimeError, match="approved registry"):
            run_elt(
                store=LocalBlobStore(tmp_path / "derived"),
                raw_store=GoldEltInputStore(tmp_path, catalog, binding.manifest_key),
                repo=repo,
                manifest_key=binding.manifest_key,
                index_id=binding.index_id,
                config=config,
                embedder=embedder,
                allowlist=allowlist,
                parsers={"application/json": GoldJsonImporter(catalog)},
            )
        repo.register_model.assert_called_once_with(embedding)
    else:
        code = "DENY_REMOTE_EMBEDDING" if case == "remote_provider" else "DENY_APPROVAL_BINDING"
        with pytest.raises(AdmissionDenied, match=code):
            run_elt(
                store=LocalBlobStore(tmp_path / "derived"),
                raw_store=GoldEltInputStore(tmp_path, catalog, binding.manifest_key),
                repo=repo,
                manifest_key=binding.manifest_key,
                index_id=binding.index_id,
                config=config,
                embedder=embedder,
                allowlist=allowlist,
                parsers={"application/json": GoldJsonImporter(catalog)},
            )
        repo.register_model.assert_not_called()
    model.assert_not_called()
