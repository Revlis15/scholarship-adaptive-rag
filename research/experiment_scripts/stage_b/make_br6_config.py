"""Build the immutable E041R-RP1-TOK512-D30 configuration (B-R6 cell C11, owner-approved protocol amendment 16/12/2026).
Pins are read back from GCS (generation, size) and checked against independently verified digests: the B-R5 config (chunk
set, queries), the B-R5 UPLOAD_RECEIPT (dense rankings, generation + sha256) and the B-R1 config (reranker pins).
Usage: make_br6_config.py <harness dir> <out config.json>   (refuses to overwrite)
Env: RP_EXPERIMENT=E041R-RP1-TOK512-D30, RP_SOURCE_COMMIT, RP_SOURCE_IMAGE."""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

HARNESS, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(HARNESS))
import reranker as RR  # noqa: E402
import research_rp as RP  # noqa: E402

assert RP.EXPERIMENT == "E041R-RP1-TOK512-D30" and RP.KIND == "chunk_rerank"
RPD = Path(__file__).resolve().parents[1]
COMMIT, IMAGE = os.environ["RP_SOURCE_COMMIT"], os.environ["RP_SOURCE_IMAGE"]


def meta(obj):
    r = subprocess.run(["gcloud.cmd", "storage", "objects", "describe", f"gs://{RP.BUCKET}/{obj}", "--format=json"],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    return int(d["generation"]), int(d["size"])


def pin(obj, sha, generation, size=None):
    g, s = meta(obj)
    if g != generation or (size is not None and s != size):
        raise SystemExit(f"pin differs for {obj}")
    return {"object": obj, "generation": g, "sha256": sha, "bytes": s}


tok = json.loads((RPD / "config/E041R-RP1-TOK512.config.json").read_bytes())
b1 = json.loads((RPD / "config/E041R-RP1.config.json").read_bytes())
up = json.loads((RPD / "br5/evidence/tok512_main/UPLOAD_RECEIPT.json").read_bytes())["rankings.jsonl"]
local_rank = (RPD / "br5/evidence/tok512_main/rankings.jsonl").read_bytes()
assert hashlib.sha256(local_rank).hexdigest() == up["sha256"]
summ = json.loads((RPD / "br5/evidence/tok512_main/summary.json").read_bytes())
assert summ["status"] == "PASS" and summ["execution"] == "sl-research-rp-vq2qv"
inputs = {"chunks.jsonl": pin(RP.CHUNKS_OBJECT, tok["inputs"]["chunks.jsonl"]["sha256"], tok["inputs"]["chunks.jsonl"]["generation"],
                              tok["inputs"]["chunks.jsonl"]["bytes"]),
          "dense_rankings.jsonl": pin(RP.DENSE_OBJECT, up["sha256"], int(up["generation"]), up["bytes"]),
          "queries.jsonl": pin(RP.QUERIES_OBJECT, tok["inputs"]["queries.jsonl"]["sha256"], tok["inputs"]["queries.jsonl"]["generation"],
                               tok["inputs"]["queries.jsonl"]["bytes"])}
m = b1["models"][RR.MODEL_ID]
for n, p in m["files"].items():
    assert meta(p["object"]) == (p["generation"], p["bytes"]) and p["sha256"] == RR.FILES[n], n
assert meta(m["manifest"]["object"]) == (m["manifest"]["generation"], m["manifest"]["bytes"])
te = tok["expect"]
cfg = {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
       "output_prefix": RP.OUTPUT_PREFIX,
       "lineage": {"scientific_design": "B-R6", "official": False,
                   "note": ("B-R6 exploratory interaction cell C11 (owner-approved protocol amendment after B-R5, 16/12/2026, "
                            "before any B-R6 result): R30 with the unchanged reranker SPEC (BAAI/bge-reranker-v2-m3 @953dc6f6, "
                            "FP32, batch 4, max pair length 512, only_second) on the verified B-R5 TOK512 dense top-50 "
                            "(sl-research-rp-vq2qv); candidates 31-50 keep dense order; top-10; Dev only; 2x2 factorial with "
                            "C00 E004M, C01 B-R2 R30, C10 B-R5 TOK512")},
       "profile": dict(RP.PROFILE), "source": {"commit": COMMIT, "image": IMAGE}, "inputs": inputs,
       "models": {RR.MODEL_ID: m},
       "expect": {"chunks": te["chunks"], "chunks_jsonl_sha256": te["chunks_jsonl_sha256"], "chunk_ids_sha256": te["chunk_ids_sha256"],
                  "chunking_hash": te["chunking_hash"], "documents": te["documents"], "dense_rankings_sha256": up["sha256"],
                  "dense_execution": "sl-research-rp-vq2qv", "queries": te["queries"], "queries_sha256": te["queries_sha256"],
                  "queries_qids_sha256": te["queries_qids_sha256"], "spec_sha256": RR.SPEC_SHA256}}
problems = RP.config_problems(cfg)
assert not problems, problems
if OUT.exists():
    raise SystemExit("refusing to overwrite")
OUT.write_bytes(json.dumps(cfg, indent=1, sort_keys=True).encode() + b"\n")
print(json.dumps({"sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(), "objects": len(inputs) + len(m["files"]) + 1}))
