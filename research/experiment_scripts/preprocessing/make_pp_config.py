"""Build the immutable RP1-PP-<arm> configuration (preprocessing Phase 1, GCP_RESEARCH_RP1, owner approval 16/12/2026).
Same recipe as make_br5_config.py: every pin is read back from GCS metadata (generation, size) and checked against an
independently known SHA-256 (the local representation manifest, the B-R2 pins, the image constants); the uploaded chunk
set is downloaded back at its generation and re-hashed.
Usage: make_pp_config.py <harness dir> <out config.json> <representations dir>   (refuses to overwrite)
Env: RP_EXPERIMENT=RP1-PP-<arm>, RP_SOURCE_COMMIT, RP_SOURCE_IMAGE."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HARNESS, OUT, REPR = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(HARNESS))
import cloud_smoke as CS  # noqa: E402
import research_rp as RP  # noqa: E402

assert RP.EXPERIMENT.startswith("RP1-PP-") and RP.KIND == "chunking"
ARM = RP.EXPERIMENT[len("RP1-PP-"):]
PH = Path(__file__).resolve().parents[3]
COMMIT, IMAGE = os.environ["RP_SOURCE_COMMIT"], os.environ["RP_SOURCE_IMAGE"]
GCLOUD = "gcloud.cmd"


def meta(obj):
    r = subprocess.run([GCLOUD, "storage", "objects", "describe", f"gs://{RP.BUCKET}/{obj}", "--format=json"],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    return int(d["generation"]), int(d["size"])


def pin(obj, sha, generation=None):
    g, size = meta(obj)
    if generation is not None and g != generation:
        raise SystemExit(f"generation differs for {obj}: {g} != {generation}")
    return {"object": obj, "generation": g, "sha256": sha, "bytes": size}


man = json.loads((REPR / "REPRESENTATIONS_MANIFEST.json").read_bytes())
st = man["arms"][ARM]
assert man["spec"]["spec_id"] == "SL26-RP1-PP-REPR-V2" and st["truncated_gt_512"] == RP.TRUNCATED_INPUTS
chunks_local = (REPR / f"{ARM}.chunks.jsonl").read_bytes()
chunks_sha = hashlib.sha256(chunks_local).hexdigest()
assert chunks_sha == st["chunks_jsonl_sha256"]
d30 = json.loads((PH / "research_profile_20261215/config/E041R-RP1-D30.config.json").read_bytes())  # B-R2 pins (verified)
inputs = {"chunks.jsonl": pin(RP.CHUNKS_OBJECT, chunks_sha),
          "pipeline.json": pin(RP.PIPELINE_OBJECT, d30["inputs"]["pipeline.json"]["sha256"], d30["inputs"]["pipeline.json"]["generation"]),
          "queries.jsonl": pin(RP.QUERIES_OBJECT, d30["inputs"]["queries.jsonl"]["sha256"], d30["inputs"]["queries.jsonl"]["generation"])}
with tempfile.TemporaryDirectory() as t:
    dst = Path(t) / "chunks.jsonl"
    subprocess.run([GCLOUD, "storage", "cp", f"gs://{RP.BUCKET}/{RP.CHUNKS_OBJECT}#{inputs['chunks.jsonl']['generation']}",
                    str(dst), "--quiet"], check=True, capture_output=True)
    assert hashlib.sha256(dst.read_bytes()).hexdigest() == chunks_sha
models = {"BAAI/bge-m3": d30["models"]["BAAI/bge-m3"]}
for n, p in models["BAAI/bge-m3"]["files"].items():
    assert meta(p["object"]) == (p["generation"], p["bytes"]) and p["sha256"] == CS.BGE_M3["files"][n][1], n
mp = models["BAAI/bge-m3"]["manifest"]
assert meta(mp["object"]) == (mp["generation"], mp["bytes"])
cfg = {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
       "output_prefix": RP.OUTPUT_PREFIX,
       "lineage": {"scientific_design": "PP-PHASE1", "official": False,
                   "note": (f"Preprocessing Phase 1 arm {ARM}: derived representation SL26-RP1-PP-REPR-V2 (spec sha256 "
                            f"{man['spec_sha256'][:16]}) of the 438 E004M windows (FixedSizeChunker 1200/0, membership unchanged); "
                            "text = embedder input only, evidence = parent E004M text; embedded once with the E004M BGE-M3 "
                            f"configuration (FP32, batch 4, max_seq_length 512; exactly {RP.TRUNCATED_INPUTS} input(s) over 512 tokens, "
                            "counted offline); dense exact cosine top-50, top-10; control E004M@GCP vpzbb (not re-run); no BM25, "
                            "no reranker; GCP_RESEARCH_RP1, owner approval 16/12/2026 (cap 2.47 USD); Dev only")},
       "profile": dict(RP.PROFILE), "source": {"commit": COMMIT, "image": IMAGE}, "inputs": inputs, "models": models,
       "expect": {"chunks": st["chunks"], "chunks_jsonl_sha256": chunks_sha, "chunk_ids_sha256": st["chunk_ids_sha256"],
                  "chunking_hash": st["chunking_hash"], "documents": st["documents"],
                  "max_input_tokens": 512, "pipeline_config_hash": d30["expect"]["pipeline_config_hash"],
                  "queries": d30["expect"]["queries"], "queries_sha256": d30["expect"]["queries_sha256"],
                  "queries_qids_sha256": d30["expect"]["queries_qids_sha256"]}}
problems = RP.config_problems(cfg)
assert not problems, problems
if OUT.exists():
    raise SystemExit("refusing to overwrite")
OUT.write_bytes(json.dumps(cfg, indent=1, sort_keys=True).encode() + b"\n")
print(json.dumps({"config": OUT.name, "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest()}))
