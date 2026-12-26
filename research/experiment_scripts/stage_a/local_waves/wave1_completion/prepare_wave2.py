"""Prepare exact unsigned research controls and preflight local bytes without indexing."""

from collections import Counter
from datetime import UTC, datetime
from hashlib import file_digest, sha1
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import sys

import psutil
from huggingface_hub import scan_cache_dir

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent
sys.path.insert(0, str(ROOT))
from e000_execution import APPROVED, CANDIDATE, PROTOCOL, SNAPSHOT_SHA, check, controls, save
from sarag.adapters.parsers.gold_json import GoldEltInputStore, GoldJsonImporter
from sarag.contracts.ids import canonical_json, sha256_hex
from sarag.jobs.admission import AllowlistPayload
from sarag.pipeline.chunkers import Segment, make_chunker
from sarag.pipeline.embedding import LocalModelEmbedder

BGE = ("BAAI/bge-m3", "57aacf8560157b7c1d4f771ce1a199877aeeec74")
QWEN = ("Qwen/Qwen3-Embedding-0.6B", "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3")
QWEN_PREFIX = ("Instruct: Given a question about scholarships or university exchanges, retrieve relevant passages "
               "that answer the question\nQuery: ")
MODEL_FILES = {
    "bge-m3": {"config.json", "model.safetensors", "modules.json", "tokenizer.json", "tokenizer_config.json",
               "1_Pooling/config.json", "sentencepiece.bpe.model", "sentence_bert_config.json",
               "config_sentence_transformers.json", "special_tokens_map.json"},
    "qwen3": {"config.json", "model.safetensors", "modules.json", "tokenizer.json", "tokenizer_config.json",
              "1_Pooling/config.json", "merges.txt", "vocab.json", "config_sentence_transformers.json"},
}


def cache_preflight(path):
    cache = scan_cache_dir()
    result = {}
    for short, (repo_id, revision) in (("bge-m3", BGE), ("qwen3", QWEN)):
        tree = json.loads((OUT / f"{short}-public-tree.json").read_bytes())
        refs = {item["path"]: item for item in tree if item["type"] == "file"}
        assert MODEL_FILES[short] <= refs.keys()
        repos = [repo for repo in cache.repos if repo.repo_id == repo_id]
        revisions = [cached for repo in repos for cached in repo.revisions]
        found = {}
        for name in sorted(MODEL_FILES[short]):
            target = refs[name]
            for cached in sorted(revisions, key=lambda item: item.commit_hash != revision):
                file = cached.snapshot_path / name
                if not file.is_file() or file.stat().st_size != target["size"]:
                    continue
                if "lfs" in target:
                    with file.open("rb") as handle:
                        same = file_digest(handle, "sha256").hexdigest() == target["lfs"]["oid"]
                else:
                    body = file.read_bytes()
                    same = sha1(f"blob {len(body)}\0".encode()+body).hexdigest() == target["oid"]
                if same:
                    found[name] = cached.commit_hash
                    break
        expected_bytes = sum(refs[name]["size"] for name in MODEL_FILES[short])
        missing = sorted(MODEL_FILES[short] - found.keys())
        result[short] = {
            "model_id": repo_id, "revision": revision, "exact_revision_cache_present": any(
                c.commit_hash == revision for c in revisions), "local_cache_inventory_bytes": sum(r.size_on_disk for r in repos),
            "required_total_bytes": expected_bytes, "missing_bytes": sum(refs[name]["size"] for name in missing),
            "weight_bytes": refs["model.safetensors"]["size"], "weight_sha256": refs["model.safetensors"]["lfs"]["oid"],
            "matched_cached_file_revisions": found, "missing_verified_files": missing,
            "model_loaded": False, "license": "MIT" if short == "bge-m3" else "Apache-2.0",
        }
    save(path / "model_preflight.json", result | {
        "runtime_versions": {k: importlib.metadata.version(k) for k in
                             ("torch", "transformers", "sentence-transformers", "huggingface-hub", "safetensors")},
        "ram_total": psutil.virtual_memory().total, "ram_available": psutil.virtual_memory().available,
        "pagefile_free": psutil.swap_memory().free, "disk_free": shutil.disk_usage(OUT).free,
        "qwen_query_prefix_candidate": QWEN_PREFIX, "qwen_passage_prefix": "",
    })
    return result


def check_structure(path, catalog, manifest, p):
    private = json.loads((ROOT / "e000-owner-approved-local-storage.json").read_bytes())["owner_local_runtime"]
    raw = GoldEltInputStore(Path(private) / "extended/input", catalog, p.binding.manifest_key)
    importer = GoldJsonImporter(catalog)
    counts = Counter()
    for doc in manifest.documents:
        data = raw.read(doc.raw_key)
        assert sha256_hex(data) == doc.sha256
        mapped = importer.import_segments(data, doc.document_id)
        blocks = json.loads(data)["blocks"]
        assert len(mapped) == len(blocks)
        for segment, block in zip(mapped, blocks, strict=True):
            assert segment["locator"]["locator"] == block["locator"]
            counts["segments"] += 1
            counts["segments_with_section_path"] += bool(segment["section_path"])
            counts["table_cells"] += len(block.get("cells") or [])
            counts[f'kind:{segment["kind"]}'] += 1
    assert counts["segments"] == 4811 and counts["table_cells"] == 1661
    save(path / "gold_structure_preflight.json", {
        "scope": "Read-only import-schema inspection of 105 existing approved files. No real chunking or index.",
        "docs": len(manifest.documents), "counts": dict(counts),
        "section_awareness": "HOLD_NO_SECTION_PATHS" if not counts["segments_with_section_path"] else "AVAILABLE",
        "original_locator_preserved_in_preview": "PASS",
    })
    return counts


def synthetic_chunks(configs):
    pg1, pg2 = {"page": 1}, {"page": 2}
    doc = [Segment("A"*1100, pg1, "paragraph", ("S1",)),
           Segment("B"*400, pg2, "table", ("S2",))]
    results = {}
    for eid, config in configs.items():
        chunker = make_chunker(config.chunking)
        chunks = chunker.chunk("synth", "fixture-v1", doc)
        assert chunks == chunker.chunk("synth", "fixture-v1", doc)
        assert all(chunk.locators and set(tuple(d.items()) for d in chunk.locators)
                   <= {tuple(pg1.items()), tuple(pg2.items())} for chunk in chunks)
        if eid == "E001":
            assert [chunk.section_path for chunk in chunks] == [("S1",), ("S2",)]
            assert chunks[1].text == doc[1].text and chunks[1].locators == [pg2]
        elif eid == "E011O":
            assert chunks[0].text[-150:] == chunks[1].text[:150]
        assert max(len(c.text) for c in chunks) <= config.chunking.size_chars
        results[eid] = {
            "chunks": len(chunks), "lengths": [len(c.text) for c in chunks], "locators": "PASS",
            "model_cache_key": config.embedding.model_key, "chunking_hash": config.chunking.config_hash,
        }
    return results


def main():
    assert __debug__
    path = OUT / "wave2_unsigned"
    path.mkdir()
    catalog, manifest, body, base, original, _ = dict(controls())["extended"]
    assert sha256_hex(body) == original.binding.manifest_sha256
    check(ROOT / "E000_UNSIGNED_RUNTIME/extended/allowlist-v2.unsigned.json", APPROVED["extended"][2])
    model = cache_preflight(path)
    counts = check_structure(path, catalog, manifest, original)
    profiles = {
        "E001": ("Section-aware chunking may preserve table and section evidence.",
                 {"strategy": "section_aware"}, {}),
        "E011S": ("Shorter chunks may improve evidence granularity at fixed final chunk budget.",
                  {"size_chars": 900}, {}),
        "E011O": ("Overlap may recover evidence at boundaries at a duplicate-cost trade-off.",
                  {"overlap_chars": 150}, {}),
        "E004M": ("A different pinned multilingual embedding may retrieve different positive sources.",
                  {}, {"model_id": BGE[0], "revision": BGE[1], "dimension": 1024,
                       "query_prefix": "", "passage_prefix": "", "max_seq_length": 512}),
    }
    configs = {}
    packages = {}
    for eid, (hypothesis, chunk_changes, model_changes) in profiles.items():
        config = base.model_copy(update={
            "pipeline_id": f"wave2-{eid.lower()}-extended",
            "embedding": base.embedding.model_copy(update=model_changes),
            "chunking": base.chunking.model_copy(update=chunk_changes),
        })
        assert config.retrieval == base.retrieval
        assert isinstance(LocalModelEmbedder(config.embedding), LocalModelEmbedder)
        configs[eid] = config
        index_id = f"sl26-wave2-{eid.lower()}-extended-v1"
        binding = original.binding.model_copy(update={"pipeline_config_hash": config.config_hash, "index_id": index_id})
        payload = original.model_copy(update={
            "binding": binding, "allowlist_id": f"wave2-{eid.lower()}-extended-v1", "approval_epoch": 5,
            "expires_at": datetime(2026, 12, 22, 14, tzinfo=UTC),
            "issued_at": datetime(2026, 12, 8, 19, tzinfo=UTC),
        })
        unsigned = canonical_json(payload.model_dump(mode="json", by_alias=True))
        assert AllowlistPayload.model_validate_json(unsigned) == payload
        assert set(catalog.bindings) == {entry.document_id for entry in payload.entries}
        folder = path / eid
        folder.mkdir()
        (folder / "manifest.json").write_bytes(body)
        (folder / "allowlist-v2.unsigned.json").write_bytes(unsigned)
        save(folder / "pipeline.json", config.model_dump(mode="json"))
        status = {
            "E001": "HOLD_NO_SECTION_PATHS" if not counts["segments_with_section_path"] else "UNSIGNED_PENDING_OWNER",
            "E004M": "HOLD_MODEL_RUNTIME_PREFLIGHT",
        }.get(eid, "UNSIGNED_PENDING_OWNER")
        details = {
            "id": eid, "parent": "E000", "hypothesis": hypothesis,
            "exact_changed_variable": chunk_changes or model_changes,
            "controls": {"dataset": "SL26-HISTORICAL-EVAL-FROZEN-V1", "snapshot_tape_sha256": SNAPSHOT_SHA,
                         "projection": "Extended Development", "qids": 73, "protocol": PROTOCOL,
                         "manifest_documents": 105, "retrieval": config.retrieval.model_dump(), "execution": "CPU local"},
            "resource_requirements": (
                f"BGE-M3 required file bytes {model['bge-m3']['required_total_bytes']}; CPU peak unverified"
                if eid == "E004M" else "Reuse pinned E5 model and CPU environment. Index storage and build peak TBD."),
            "approved_research_design_only": True, "binding": binding.model_dump(mode="json"),
            "unsigned_sha256": sha256_hex(unsigned), "model_revision": config.embedding.revision,
            "model_key": config.embedding.model_key, "issued_at": payload.issued_at.isoformat(),
            "expires_at": payload.expires_at.isoformat(), "epoch": payload.approval_epoch,
            "source_commit": CANDIDATE, "preflight_status": status,
        }
        save(folder / "experiment.json", details)
        packages[eid] = details
    assert configs["E004M"].embedding.model_key != base.embedding.model_key
    assert configs["E004M"].chunking == base.chunking
    assert all(configs[eid].embedding.model_key == base.embedding.model_key for eid in ("E001","E011S","E011O"))
    assert len({config.chunking.config_hash for config in configs.values()}) == 4
    save(path / "synthetic_chunk_preflight.json", synthetic_chunks(configs))
    save(path / "packages.json", packages)
    print(json.dumps({
        "structure": dict(counts), "model_missing_bytes": {k: v["missing_bytes"] for k, v in model.items()},
        "packages": {k: (v["unsigned_sha256"], v["preflight_status"]) for k, v in packages.items()},
    }))


if __name__ == "__main__":
    main()
