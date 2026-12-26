"""Build the immutable E041R-RP1-TOK512 configuration (B-R5, GCP_RESEARCH_RP1, owner approval 16/12/2026).
Every pin is read back from GCS object metadata (generation, size) and checked against an independently known SHA-256
(the offline profile, the B-R1/B-R2 pins, the image constants). The uploaded chunk set is downloaded back and re-hashed.
Usage: make_br5_config.py <harness dir> <out config.json> <profile dir>   (refuses to overwrite)
Env: RP_EXPERIMENT=E041R-RP1-TOK512, RP_SOURCE_COMMIT, RP_SOURCE_IMAGE."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HARNESS, OUT, PROFILE = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
sys.path.insert(0, str(HARNESS))
import cloud_smoke as CS  # noqa: E402
import research_rp as RP  # noqa: E402
import token_chunker as TC  # noqa: E402

assert RP.EXPERIMENT == "E041R-RP1-TOK512" and RP.KIND == "chunking"
PH = Path(__file__).resolve().parents[2]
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


prof = json.loads((PROFILE / "profile.json").read_bytes())
assert prof["status"] == "PASS" and prof["control_E004M"]["reproduced_sealed_chunk_set"]
chunks_local = (PROFILE / "chunks.jsonl").read_bytes()
chunks_sha = hashlib.sha256(chunks_local).hexdigest()
assert chunks_sha == prof["chunks_jsonl_sha256"]
d30 = json.loads((PH / "research_profile_20261215/config/E041R-RP1-D30.config.json").read_bytes())  # B-R2 pins (verified)
inputs = {"chunks.jsonl": pin(RP.CHUNKS_OBJECT, chunks_sha),
          "pipeline.json": pin(RP.PIPELINE_OBJECT, d30["inputs"]["pipeline.json"]["sha256"], d30["inputs"]["pipeline.json"]["generation"]),
          "queries.jsonl": pin(RP.QUERIES_OBJECT, d30["inputs"]["queries.jsonl"]["sha256"], d30["inputs"]["queries.jsonl"]["generation"])}
with tempfile.TemporaryDirectory() as t:  # read the uploaded chunk set back at its generation and re-hash
    dst = Path(t) / "chunks.jsonl"
    subprocess.run([GCLOUD, "storage", "cp", f"gs://{RP.BUCKET}/{RP.CHUNKS_OBJECT}#{inputs['chunks.jsonl']['generation']}",
                    str(dst), "--quiet"], check=True, capture_output=True)
    assert hashlib.sha256(dst.read_bytes()).hexdigest() == chunks_sha
models = {"BAAI/bge-m3": d30["models"]["BAAI/bge-m3"]}
for n, p in models["BAAI/bge-m3"]["files"].items():  # still the same generation/bytes in GCS
    assert meta(p["object"]) == (p["generation"], p["bytes"]) and p["sha256"] == CS.BGE_M3["files"][n][1], n
mp = models["BAAI/bge-m3"]["manifest"]
assert meta(mp["object"]) == (mp["generation"], mp["bytes"])
tr = prof["treatment_TOK512"]
cfg = {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
       "output_prefix": RP.OUTPUT_PREFIX,
       "lineage": {"scientific_design": "B-R5", "official": False,
                   "note": ("B-R5 token-aware chunking: TokenWindowChunker (BGE-M3 57aacf85 tokenizer, at most 512 input tokens "
                            "including 2 special tokens, overlap 64 content tokens, offset-mapping boundaries) over the frozen "
                            "Extended corpus parsed as E004M; embedded once with the E004M BGE-M3 configuration (FP32, batch 4, "
                            "max_seq_length 512); dense top-50, top-10; control E004M@GCP vpzbb (not re-run); no BM25, no "
                            "reranker; GCP_RESEARCH_RP1, owner approval B-R5 (16/12/2026); Dev only")},
       "profile": dict(RP.PROFILE), "source": {"commit": COMMIT, "image": IMAGE}, "inputs": inputs, "models": models,
       "expect": {"chunks": tr["chunks"], "chunks_jsonl_sha256": chunks_sha, "chunk_ids_sha256": tr["chunk_ids_sha256"],
                  "chunking_hash": TC.TokenWindowConfig().config_hash, "documents": prof["corpus"]["documents"],
                  "max_input_tokens": 512, "pipeline_config_hash": d30["expect"]["pipeline_config_hash"],
                  "queries": d30["expect"]["queries"], "queries_sha256": d30["expect"]["queries_sha256"],
                  "queries_qids_sha256": d30["expect"]["queries_qids_sha256"]}}
assert cfg["expect"]["chunking_hash"] == prof["config"]["chunking_hash"]
problems = RP.config_problems(cfg)
assert not problems, problems
if OUT.exists():
    raise SystemExit("refusing to overwrite")
OUT.write_bytes(json.dumps(cfg, indent=1, sort_keys=True).encode() + b"\n")
print(json.dumps({"config": str(OUT), "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(),
                  "objects": len(inputs) + len(models["BAAI/bge-m3"]["files"]) + 1}))
