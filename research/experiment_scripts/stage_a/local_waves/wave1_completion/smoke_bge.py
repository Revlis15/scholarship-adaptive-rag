"""Load exact-revision verified local BGE bytes. Synthetic content only."""

from hashlib import file_digest, sha1
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT.parent))
os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", CUDA_VISIBLE_DEVICES="")

from huggingface_hub import scan_cache_dir
from e000_model_preflight import memory, pin_cpu
from sarag.pipeline.config import PipelineConfig
from sarag.pipeline.embedding import LocalModelEmbedder


def main():
    path = OUT / "wave2_unsigned"
    info = json.loads((path/"model_preflight.json").read_bytes())["bge-m3"]
    config = PipelineConfig.load(path/"E004M/pipeline.json").embedding
    assert info["model_id"] == config.model_id and info["revision"] == config.revision
    assert not info["missing_verified_files"]
    assert config.query_prefix == config.passage_prefix == "" and config.dimension == 1024
    assert config.max_seq_length == 512 and config.batch_size == 4
    before = memory()
    assert before["system_available_bytes"] > 768*2**20 and before["swap_free_bytes"] > 5*2**30
    src, = (r for r in scan_cache_dir().repos if r.repo_id == config.model_id)
    revisions = {r.commit_hash: r.snapshot_path for r in src.revisions}
    tree = {row["path"]: row for row in json.loads((OUT/"bge-m3-public-tree.json").read_bytes())}
    local = Path(tempfile.mkdtemp(prefix="scholarlens-bge-wave2-"))
    dest = local/"models--BAAI--bge-m3"/"snapshots"/config.revision
    for name, rev in info["matched_cached_file_revisions"].items():
        source = revisions[rev]/name
        target = dest/name
        target.parent.mkdir(parents=True, exist_ok=True)
        os.link(source.resolve(strict=True), target)
        assert target.stat().st_size == tree[name]["size"]
        if "lfs" in tree[name]:
            with target.open("rb") as file:
                assert file_digest(file,"sha256").hexdigest() == tree[name]["lfs"]["oid"]
        else:
            body = target.read_bytes()
            assert sha1(f"blob {len(body)}\0".encode()+body).hexdigest() == tree[name]["oid"]
    # Environment variables imported by Hugging Face are read at module load, so set the
    # explicit runtime cache constant in this process only. No global refs or source files change.
    import huggingface_hub.constants
    huggingface_hub.constants.HF_HUB_CACHE = str(local)
    os.environ["HF_HUB_CACHE"] = str(local)
    pin_cpu()
    started = perf_counter()
    embedder = LocalModelEmbedder(config)
    query = "Hồ sơ học bổng cần bảng điểm nào?"
    docs = ["Hồ sơ học bổng yêu cầu bảng điểm.", "Today is a sunny day.", "synthetic sentence "*650]
    v = embedder.embed_query(query)
    vectors = embedder.embed_documents(docs)
    assert v == embedder.embed_query(query)
    assert len(v) == 1024 and len(vectors) == 3 and all(len(row)==1024 for row in vectors)
    for row in (v, *vectors):
        assert all(math.isfinite(number) for number in row)
        assert abs(math.sqrt(math.fsum(number**2 for number in row))-1) < 1e-6
    assert math.fsum(a*b for a,b in zip(v,vectors[0])) > math.fsum(a*b for a,b in zip(v,vectors[1]))
    assert embedder._inner is not None and embedder._inner.truncated_inputs == 1
    receipt = {"status":"PASS_CPU_SYNTHETIC_ONLY", "model_id": config.model_id, "revision": config.revision,
               "model_key": config.model_key, "bytes_digest_verified_at_exact_revision": True,
               "token_limit": 512, "dimension": 1024, "query_and_passage_prefixes": "",
               "normalized": True, "truncated_synthetic_inputs": 1, "duplicate_query_vector_exact": True,
               "memory_before":before, "memory_after":memory(), "elapsed_s":perf_counter()-started,
               "synthetic_only":True, "local_cache_view":str(local)}
    with (path/"bge_cpu_smoke_receipt.json").open("x",encoding="utf-8") as f:
        json.dump(receipt,f,indent=2)
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
