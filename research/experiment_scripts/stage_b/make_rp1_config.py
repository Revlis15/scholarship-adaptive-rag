"""Build the immutable E041R-RP1 configuration (GCP_RESEARCH_RP1). Every pin is read back from GCS object metadata
(generation, size) and checked against an independently known SHA-256 (receipts, checkpoint record, image constants).
Usage: make_rp1_config.py <harness dir> <out config.json> <local pinned inputs dir>   (refuses to overwrite)
Experiment from env RP_EXPERIMENT (default E041R-RP1); source commit/image from env RP_SOURCE_COMMIT / RP_SOURCE_IMAGE
(defaults: the B-R1 values)."""
import os
import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HARNESS, OUT = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(HARNESS))
import cloud_smoke as CS  # noqa: E402
import reranker as RR  # noqa: E402
import research_rp as RP  # noqa: E402

PH = Path(__file__).resolve().parents[2]
COMMIT = os.environ.get("RP_SOURCE_COMMIT", "eaae39b8973a9c34a8d1d49bb5a7a40a258893ad")
IMAGE = os.environ.get("RP_SOURCE_IMAGE", "asia-southeast1-docker.pkg.dev/scholarlens-dev/research/research-cpu-v1"
                       "@sha256:99dcc42e4b6d75e3abf8276d583f51388faa73596ded8e16042d7c6e2ab2d595")
GCLOUD = "gcloud.cmd"


def meta(obj):
    r = subprocess.run([GCLOUD, "storage", "objects", "describe", f"gs://{RP.BUCKET}/{obj}", "--format=json"],
                       capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    return int(d["generation"]), int(d["size"]), d.get("crc32c_hash") or d.get("crc32c")


def pin(obj, sha, generation=None):
    g, size, _ = meta(obj)
    if generation is not None and g != generation:
        raise SystemExit(f"generation differs for {obj}: {g} != {generation}")
    return {"object": obj, "generation": g, "sha256": sha, "bytes": size}


ck_upload = json.loads((PH / "gcp_stage_a_20261209/evidence/b2_official/runs/E004M/exp_checkpoint_upload.json").read_text())
local = Path(sys.argv[3]) if len(sys.argv) > 3 else None  # directory with the locally verified pinned copies
rec = json.loads((local / "parent/checkpoint.json").read_bytes())
ck_sha = hashlib.sha256((local / "parent/checkpoint.json").read_bytes()).hexdigest()
assert ck_sha == ck_upload["checkpoint_json_sha256"]
pins_e004m = json.loads((PH / "gcp_stage_a_20261209/evidence/b2_official/inputs/pins_E004M.json").read_text())["objects"]
proj = PH / "stage_b_r1_gate_closure_20261212/evidence/ra03/dev73_labelfree_v1.jsonl"
proj_sha = hashlib.sha256(proj.read_bytes()).hexdigest()
inputs = {
    "parent/checkpoint.json": pin(RP.INPUTS["parent/checkpoint.json"], ck_sha, ck_upload["checkpoint_json_generation"]),
    **{f"parent/{n}": pin(RP.INPUTS[f"parent/{n}"], rec["files"][n], ck_upload["generations"][n])
       for n in ("db.dump", "roles.sql", "manifest.json")},
    "pipeline.json": pin(RP.PIPELINE_OBJECT, pins_e004m["pipeline.json"]["sha256"], int(pins_e004m["pipeline.json"]["generation"])),
    "queries.jsonl": pin(RP.QUERIES_OBJECT, proj_sha),
}
for name, p in inputs.items():  # the local copies were downloaded at these generations and hashed
    assert hashlib.sha256((local / name).read_bytes()).hexdigest() == p["sha256"] == \
        hashlib.sha256((local / name).read_bytes()).hexdigest(), name
fetch = json.loads((PH / "research_profile_20261215/evidence/modelfetch/model_fetch_receipt.json").read_text())
gens = json.loads((PH / "research_profile_20261215/evidence/modelfetch/model_upload_generations.json").read_text())
rr_m = fetch["models"][RR.MODEL_ID]
assert fetch["status"] == "PASS" and all(f["hub_match"] and f["local_receipt_match"] for f in rr_m["files"].values())
prefix_rr = f"models/{RR.MODEL_ID}/{RR.REVISION}/"
models = {
    "BAAI/bge-m3": {"revision": RP.BGE_M3[1],
                    "manifest": pin(f"models/BAAI/bge-m3/{RP.BGE_M3[1]}/MANIFEST.json", CS.BGE_M3["manifest"]["sha256"],
                                    CS.BGE_M3["manifest"]["generation"]),
                    "files": {n: pin(f"models/BAAI/bge-m3/{RP.BGE_M3[1]}/{n}", v[1], v[0]) for n, v in CS.BGE_M3["files"].items()}},
    RR.MODEL_ID: {"revision": RR.REVISION,
                  "manifest": pin(prefix_rr + "MANIFEST.json", rr_m["manifest_sha256"], gens[f"{RR.MODEL_ID}/{RR.REVISION}/MANIFEST.json"]),
                  "files": {n: pin(prefix_rr + n, RR.FILES[n], gens[f"{RR.MODEL_ID}/{RR.REVISION}/{n}"]) for n in RR.FILES}},
}
for mid, m in models.items():
    for n, p in m["files"].items():
        want = CS.BGE_M3["files"][n][2] if mid == "BAAI/bge-m3" else RR.FILE_BYTES[n]
        assert p["bytes"] == want, (mid, n)
qids = [json.loads(x)["qid"] for x in proj.read_text(encoding="utf-8").splitlines() if x.strip()]
cfg = {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
       "output_prefix": RP.OUTPUT_PREFIX,
       "lineage": {"scientific_design": "E041R", "official": False,
                   "note": ("E041R scientific design (E004M vpzbb dense top-50 control; same 50 candidates reranked by "
                            "BAAI/bge-reranker-v2-m3 @953dc6f6, FP32, batch 4, max pair length 512, top-10) under the "
                            "owner-approved research profile GCP_RESEARCH_RP1 (15/12/2026); not official E041R")
                   if RP.RERANK_DEPTH == 50 else
                           (f"B-R2 candidate depth R{RP.RERANK_DEPTH} of the E041R design (E004M vpzbb dense top-50 control; "
                            f"the first {RP.RERANK_DEPTH} dense candidates reranked by BAAI/bge-reranker-v2-m3 @953dc6f6, FP32, "
                            f"batch 4, max pair length 512; candidates {RP.RERANK_DEPTH + 1}-50 keep dense order without score; "
                            "top-10) under GCP_RESEARCH_RP1, owner approval B-R2/R30 (15/12/2026); not official E041R")},
       "profile": dict(RP.PROFILE), "source": {"commit": COMMIT, "image": IMAGE},
       "inputs": inputs, "models": models,
       "expect": {**{k: rec["index"][k] for k in ("index_id", "index_identity", "binding_sha256", "member_digest",
                                                  "content_digest", "chunks")},
                  "pipeline_config_hash": rec["pipeline_config_hash"], "manifest_sha256": rec["files"]["manifest.json"],
                  "checkpoint_json_sha256": ck_sha, "queries": len(qids), "queries_sha256": proj_sha,
                  "queries_qids_sha256": hashlib.sha256("\n".join(sorted(qids)).encode()).hexdigest(),
                  "spec_sha256": RR.SPEC_SHA256}}
problems = RP.config_problems(cfg)
assert not problems, problems
if OUT.exists():
    raise SystemExit("refusing to overwrite")
OUT.write_bytes(json.dumps(cfg, indent=1, sort_keys=True).encode() + b"\n")
print(json.dumps({"config": str(OUT), "sha256": hashlib.sha256(OUT.read_bytes()).hexdigest(), "objects":
                  len(inputs) + sum(len(m["files"]) + 1 for m in models.values())}))
