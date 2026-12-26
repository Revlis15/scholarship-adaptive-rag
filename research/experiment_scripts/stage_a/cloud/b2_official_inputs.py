"""Official Batch B2 inputs for one experiment (operator side, local; E000 venv, PYTHONPATH=<source 45816586>/src).

  check  <EXP>   verify the owner-signed envelope (trusted key, payload digest == exp_config, validity window contains now),
                 pipeline.json bytes (unsigned package == the bytes the r2 synthetic run verified against the signed hash),
                 the parent checkpoint (E001L/E002R: official E000@GCP nhm6k, every byte == exp_config PARENTS pin)
  upload <EXP>   check, then upload create-only approvals/<exp>-gcp-epoch8/{<exp>-gcp.epoch8.signed.json, pipeline.json}
                 and write + upload the input pin list approvals/b2-official/pins/<exp>.json (sl26-exp-input-pins-v1, real)

Corpus, release controls and the 73 Dev questions are the objects already uploaded for E000 (pinned by generation +
SHA-256 in approvals/e000-gcp-epoch8/input-pins.json); they are re-used, never re-uploaded. The owner private key is never
read: only *.signed.json and the public trust file."""

import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PH = HERE.parent
sys.path.insert(0, str(HERE / "image" / "harness"))
from exp_config import EXPERIMENTS, PARENTS  # noqa: E402

BUCKET = "scholarlens-dev-research-sl26"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
OWNER = Path(os.environ["LOCALAPPDATA"]) / "ScholarLens" / "phase9c-owner"
UNSIGNED = PH / "claude_gcp_standardization_20261209/14_GCP_UNSIGNED_PACKAGES"
E000_PINS = ("approvals/e000-gcp-epoch8/input-pins.json", 1796885770966375, "88a35692")
PARENT_PREFIX = "db-state/e000/20261210T065831Z-sl-research-e000-nhm6k/"
PARENT_FILES = ("checkpoint.json", "db.dump", "roles.sql", "allowlist.signed.json", "manifest.json")
OUT = HERE / "evidence" / "b2_official" / "inputs"
# B4 (added 11/12 before any B4 execution): E021H reuses the official E004M@GCP checkpoint (sl-research-b2-vpzbb), pinned by
# the generation recorded at upload (evidence/b2_official/runs/E004M/exp_checkpoint_upload.json) and its SHA-256 values.
PARENTS_GCS = {
    "E000": {"prefix": PARENT_PREFIX, "run": "sl-research-e000-nhm6k (E000@GCP official)"},
    "E004M": {"prefix": "db-state/exp/e004m/20261211T034106Z-sl-research-b2-vpzbb/", "run": "sl-research-b2-vpzbb (E004M@GCP official)",
              "checkpoint_json_generation": 1796960805140783,
              "checkpoint_json_sha256": "b0f58527d61c38d373089423eb136d8fc9a74636f13a4e15d71ad075fdde5ba3",
              "db_dump_sha256": "a754064a8945bdef040e22426aea7e5c25c5c149868a47dd5be941611e3bb110",
              "member_digest": "44fcd0521829118695cf5a7f1acc4815d2393bbd903e1a228a7ba15d50ab62ef"},
}
B4 = ("E021H", "E021O", "E021T")


def out_dir(eid):
    return HERE / "evidence" / ("b4_official" if eid in B4 else "b2_official") / "inputs"


def gcloud(*a, data=None):
    return subprocess.run([GCLOUD, *a], check=True, capture_output=True, input=data).stdout


def generation(obj):
    return int(json.loads(gcloud("storage", "objects", "describe", f"gs://{BUCKET}/{obj}", "--format=json"))["generation"])


def cat(obj, gen):
    return gcloud("storage", "cat", f"gs://{BUCKET}/{obj}#{gen}")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check(eid):
    from sarag.jobs.admission import AllowlistPayload, trusted_keys, verify_allowlist
    spec = EXPERIMENTS[eid]
    env = (OWNER / f"{eid.lower()}-gcp.epoch8.signed.json").read_bytes()
    trust = json.loads((HERE / "evidence/e000_real/trust/trusted_keys.json").read_bytes())
    v = verify_allowlist(env, trusted_keys(",".join(trust["keys"])), corpus_label="gold-sl26-historical-eval-frozen-v1-sanitized-extended",
                         min_epoch=8)
    p = v.payload
    now = dt.datetime.now(dt.timezone.utc)
    rec = {"experiment": eid, "envelope_sha256": sha(env), "payload_sha256": v.digest, "key_id": v.key_id,
           "issued_at": p.issued_at.isoformat(), "expires_at": p.expires_at.isoformat(), "checked_at": now.isoformat(),
           "index_id": p.binding.index_id, "pipeline_config_hash": p.binding.pipeline_config_hash}
    assert v.key_id == "owner-research-v1" and v.digest == spec["payload_sha256"], "payload digest differs from exp_config"
    assert p.issued_at <= now < p.expires_at, "envelope outside its validity window"
    assert p.binding.index_id == spec["index_id"] and p.binding.pipeline_config_hash == spec["pipeline_config_hash"]
    unsigned = (UNSIGNED / eid / "allowlist-v2.unsigned.json").read_bytes()
    assert sha(unsigned) == v.digest and AllowlistPayload.model_validate_json(unsigned) == p, "signed payload != unsigned package"
    pipe = (UNSIGNED / eid / "pipeline.json").read_bytes()
    assert pipe == (HERE / "evidence/b2/synthetic/sets" / eid / "pipeline.json").read_bytes(), "pipeline bytes differ from r2 E2E"
    rec["pipeline_sha256"] = sha(pipe)
    rec["valid_hours_left"] = round((p.expires_at - now).total_seconds() / 3600, 2)
    parent = {}
    if spec["parent"]:
        gp = PARENTS_GCS[spec["parent"]]
        pin = {**PARENTS[spec["parent"]], **{k: v for k, v in gp.items() if k not in ("prefix", "run")}}
        for f in PARENT_FILES:
            obj = gp["prefix"] + f
            gen = generation(obj)
            data = cat(obj, gen)
            parent[f] = {"object": obj, "generation": gen, "sha256": sha(data)}
        assert parent["checkpoint.json"]["sha256"] == pin["checkpoint_json_sha256"]
        assert parent["db.dump"]["sha256"] == pin["db_dump_sha256"]
        if "checkpoint_json_generation" in pin:
            assert parent["checkpoint.json"]["generation"] == pin["checkpoint_json_generation"], "parent checkpoint generation"
        ck = json.loads(cat(gp["prefix"] + "checkpoint.json", parent["checkpoint.json"]["generation"]))
        assert ck["approval_digest"] == pin["payload_sha256"] and ck["index"]["member_digest"] == pin["member_digest"]
        for f, g in ck.get("object_generations", {}).items():
            assert parent[f]["generation"] == g and ck["files"][f] == parent[f]["sha256"], f"parent object {f}"
        rec["parent"] = {"run": gp["run"], "objects": parent}
    return rec, env, pipe, parent


def upload(eid):
    rec, env, pipe, parent = check(eid)
    raw = cat(E000_PINS[0], E000_PINS[1])
    assert sha(raw).startswith(E000_PINS[2]), "E000 input pin list differs"
    base = json.loads(raw)
    assert base["schema"] == "sl26-e000-input-pins-v1" and base["mode"] == "real"
    objects = {k: v for k, v in base["objects"].items() if k not in ("approval.signed.json", "pipeline.json")}
    assert len(objects) == 116
    d = f"approvals/{eid.lower()}-gcp-epoch8/"
    up = {"approval.signed.json": (d + f"{eid.lower()}-gcp.epoch8.signed.json", env), "pipeline.json": (d + "pipeline.json", pipe)}
    with tempfile.TemporaryDirectory() as t:
        for name, (obj, data) in up.items():
            f = Path(t) / "f"
            f.write_bytes(data)
            try:
                gcloud("storage", "cp", "--no-clobber", str(f), f"gs://{BUCKET}/{obj}")
            except subprocess.CalledProcessError:
                pass  # create-only: an existing object is accepted only if its bytes are identical (checked below)
            gen = generation(obj)
            assert sha(cat(obj, gen)) == sha(data), f"existing object differs: {obj}"
            objects[name] = {"object": obj, "generation": gen, "sha256": sha(data)}
        for f_, v in parent.items():
            objects[f"parent/{f_}"] = v
        doc = {"schema": "sl26-exp-input-pins-v1", "experiment": eid, "mode": "real", "objects": objects}
        body = json.dumps(doc, indent=1, sort_keys=True).encode()
        obj = f"approvals/b2-official/pins/{eid.lower()}.json"
        f = Path(t) / "pins.json"
        f.write_bytes(body)
        gcloud("storage", "cp", "--no-clobber", str(f), f"gs://{BUCKET}/{obj}")
        gen = generation(obj)
        assert sha(cat(obj, gen)) == sha(body), "pin object differs (pre-existing?)"
    rec["input_pins"] = {"object": obj, "generation": gen, "sha256": sha(body), "objects": len(objects)}
    out = out_dir(eid)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"pins_{eid}.json").write_bytes(body)
    (out / f"inputs_{eid}.json").write_text(json.dumps(rec, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({k: rec[k] for k in ("experiment", "payload_sha256", "valid_hours_left", "input_pins")}))


if __name__ == "__main__":
    cmd, eid = sys.argv[1], sys.argv[2]
    if cmd == "check":
        r = check(eid)[0]
        print(json.dumps({k: r[k] for k in ("experiment", "payload_sha256", "issued_at", "expires_at", "valid_hours_left")}))
    else:
        upload(eid)
