"""Prepare exact unsigned E000 controls. No model loading, signing, ingestion or evaluation."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
import json

from sarag.adapters.gold_release import HISTORICAL_V1, load_gold_catalogs, reconstruct_local_gold_marker
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload
from sarag.jobs.gold_integration import integration_controls, manifest_bytes
from sarag.pipeline.config import ChunkingConfig, EmbeddingConfig, RetrievalSettings
from sarag.pipeline.research_runs import ResearchSpec

ROOT = Path(__file__).resolve().parent
CHECKPOINT = ROOT.parent
SNAPSHOT = CHECKPOINT / "dataset_final_acceptance/frozen_evaluation" / HISTORICAL_V1.version
INVENTORY = "e5daef576fdf6946c509f9dd377004bd4e5a461a12e1272a26b0ba1df951e9c4"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def write(path, value):
    path.write_bytes(canonical_json(value))


def main():
    assert __debug__
    issued = datetime(2026, 12, 8, 14, 0, tzinfo=UTC)
    expiry = issued + timedelta(days=7)
    assert issued <= datetime.now(UTC) < expiry
    assert sha256_hex((SNAPSHOT / "SHA256SUMS.txt").read_bytes()) == INVENTORY
    marker = reconstruct_local_gold_marker(
        (CHECKPOINT / "medallion_remediation/GOLD_SYNC_RECEIPTS.json").read_bytes())
    catalogs = load_gold_catalogs(SNAPSHOT, marker, HISTORICAL_V1.marker_generation)
    root = ROOT / "E000_UNSIGNED_RUNTIME"
    root.mkdir()
    results = {}
    for name, label, count in (("extended", "EXTENDED_INTERNAL", 105), ("strict", "STRICT_VERIFIED", 90)):
        catalog = catalogs[label]
        manifest, base, original = integration_controls(catalog, issued_at=issued, expires_at=expiry, epoch=3)
        assert len(manifest.documents) == count
        config = base.model_copy(update={
            "pipeline_id": f"e000-fixed-dense-multilingual-e5-small-{name}",
            "chunking": ChunkingConfig(strategy="fixed_size", size_chars=1200, overlap_chars=0),
            "embedding": EmbeddingConfig(
                provider="sentence_transformers", model_id="intfloat/multilingual-e5-small", revision=REVISION,
                dimension=384, max_seq_length=512, query_prefix="query: ", passage_prefix="passage: ", batch_size=4,
            ),
            "retrieval": RetrievalSettings(mode="dense", dense_k=50, top_k=10),
        })
        index = f"sl26-e000-fixed-e5s-{name}-v1"
        body = manifest_bytes(manifest)
        binding = original.binding.model_dump(mode="json") | {
            "index_id": index, "pipeline_config_hash": config.config_hash, "manifest_sha256": sha256_hex(body),
        }
        payload = AllowlistPayload.model_validate(original.model_dump(mode="json", by_alias=True) | {
            "allowlist_id": f"e000-local-semantic-{name}-v1", "binding": binding,
        })
        unsigned = canonical_json(payload.model_dump(mode="json", by_alias=True))
        assert payload.remote_embedding is None and payload.corpus_class == "research"
        assert payload.binding.pipeline_config_hash == config.config_hash != base.config_hash
        dest = root / name
        dest.mkdir()
        (dest / "manifest.json").write_bytes(body)
        (dest / "allowlist-v2.unsigned.json").write_bytes(unsigned)
        write(dest / "pipeline.json", config.model_dump(mode="json"))
        spec = ResearchSpec(
            experiment_id="E000" if name == "extended" else "E000-STRICT-CONTROL",
            parent_experiment_id=None, stage="retrieval_baseline", changed_component="initial baseline",
            hypothesis="Fixed-size semantic dense retrieval establishes the comparator for controlled ablations.",
            controlled_variables=["sanitized snapshot", "Gold parser v2", "development projection",
                                  "cosine over L2-normalized vectors", "local CPU reference"],
            snapshot_id=HISTORICAL_V1.version, snapshot_inventory_sha256=INVENTORY,
            projection=name, split="dev", metric_protocol="PROPOSED_SL26_DOC_E000_V1_PENDING_OWNER",
            pipeline=config, expected_index_id=index,
        )
        write(dest / "experiment.json", spec.model_dump(mode="json"))
        results[name] = {
            "documents": count, "payload_sha256": sha256_hex(unsigned), "binding": binding,
            "model_key": config.embedding.model_key, "parser_key": payload.parsers["application/json"],
            "epoch": payload.approval_epoch, "issued_at": payload.issued_at.isoformat(),
            "expires_at": payload.expires_at.isoformat(), "status": "UNSIGNED_PENDING_OWNER",
        }
    write(root / "bindings.json", results)
    paths = sorted(p for p in root.rglob("*") if p.is_file())
    (root / "SHA256SUMS.txt").write_text("".join(
        f"{sha256_hex(p.read_bytes())}  {p.relative_to(root).as_posix()}\n" for p in paths
    ), encoding="ascii")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
