"""B2 synthetic E2E on GCP (operator side, local). Synthetic objects only, under gs://BUCKET/b0/b2synth/ (create-only).

  readback                       list every object generation, re-download and compare SHA-256 with the local set
  pins <name> <set> [--parent <db-state prefix>] [--kind exp|e000]
                                 write + upload (create-only) the input pin list for one execution; prints object/gen/sha
  ckpt <db-state prefix>         print checkpoint.json generation and SHA-256 of a finished run (for exprestore / parent pins)

usage: python b2_synthetic_gcp.py <cmd> ...   (gcloud CLI on PATH; never touches real corpus, approvals or ledgers)"""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BUCKET = "scholarlens-dev-research-sl26"
ROOT = "b0/b2synth/"
HERE = Path(__file__).resolve().parents[1]
LOCAL = HERE / "evidence" / "b2" / "synthetic"
STATE = HERE / "evidence" / "b2" / "gcp"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
PARENT_FILES = ("checkpoint.json", "db.dump", "roles.sql", "allowlist.signed.json", "manifest.json")


def gcloud(*args, data=None):
    return subprocess.run([GCLOUD, *args], check=True, capture_output=True, input=data).stdout


def generations(prefix):
    out = gcloud("storage", "ls", "-a", "-r", f"gs://{BUCKET}/{prefix}**").decode().split()
    gens = {}
    for url in out:
        if "#" in url:
            name, gen = url[len(f"gs://{BUCKET}/"):].rsplit("#", 1)
            assert name not in gens, f"more than one generation of {name}"
            gens[name] = int(gen)
    return gens


def cat(obj, gen):
    return gcloud("storage", "cat", f"gs://{BUCKET}/{obj}#{gen}")


def readback():
    gens = generations(ROOT)
    local = {ROOT + p.relative_to(LOCAL).as_posix(): p for p in LOCAL.rglob("*") if p.is_file()
             and (p.parts[len(LOCAL.parts)] == "sets" or p.name in ("trust.json", "ledger.json", "ledger-revoked.json"))}
    remote = {k: v for k, v in gens.items() if not k.startswith(ROOT + "pins/")}
    assert set(remote) == set(local), (sorted(set(remote) ^ set(local)))[:5]
    rows = {}
    for name, gen in sorted(remote.items()):
        data = cat(name, gen)
        sha = hashlib.sha256(data).hexdigest()
        assert sha == hashlib.sha256(local[name].read_bytes()).hexdigest(), f"readback mismatch {name}"
        rows[name] = {"generation": gen, "sha256": sha, "bytes": len(data)}
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "readback.json").write_text(json.dumps({"objects": rows, "count": len(rows), "mismatches": 0}, indent=1, sort_keys=True), "utf-8")
    print(json.dumps({"readback": len(rows), "mismatches": 0}))


def pins(name, set_id, kind="exp", parent=None):
    rb = json.loads((STATE / "readback.json").read_text("utf-8"))["objects"]
    prefix = f"{ROOT}sets/{set_id}/"
    objects = {k[len(prefix):]: {"object": k, "generation": v["generation"], "sha256": v["sha256"]} for k, v in rb.items() if k.startswith(prefix)}
    if parent:
        gens = generations(parent)
        for f in PARENT_FILES:
            data = cat(parent + f, gens[parent + f])
            objects[f"parent/{f}"] = {"object": parent + f, "generation": gens[parent + f], "sha256": hashlib.sha256(data).hexdigest()}
    doc = ({"schema": "sl26-exp-input-pins-v1", "experiment": set_id} if kind == "exp" else {"schema": "sl26-e000-input-pins-v1"}) | {
        "mode": "synthetic", "objects": objects}
    body = json.dumps(doc, indent=1, sort_keys=True).encode()
    obj = f"{ROOT}pins/{name}.json"
    with tempfile.TemporaryDirectory() as t:
        p = Path(t) / "pins.json"
        p.write_bytes(body)
        gcloud("storage", "cp", "--no-clobber", str(p), f"gs://{BUCKET}/{obj}")
    gen = generations(obj)[obj]
    rec = {"object": obj, "generation": gen, "sha256": hashlib.sha256(body).hexdigest(), "objects": len(objects)}
    (STATE / f"pins_{name}.json").write_bytes(body)
    print(json.dumps(rec))


def ckpt(prefix):
    gens = generations(prefix)
    gen = gens[prefix + "checkpoint.json"]
    data = cat(prefix + "checkpoint.json", gen)
    print(json.dumps({"prefix": prefix, "generation": gen, "sha256": hashlib.sha256(data).hexdigest(),
                      "objects": sorted(k[len(prefix):] for k in gens)}))


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:]
    if cmd == "readback":
        readback()
    elif cmd == "pins":
        kw = {}
        if "--parent" in rest:
            i = rest.index("--parent"); kw["parent"] = rest[i + 1]; del rest[i:i + 2]
        if "--kind" in rest:
            i = rest.index("--kind"); kw["kind"] = rest[i + 1]; del rest[i:i + 2]
        pins(rest[0], rest[1], **kw)
    elif cmd == "ckpt":
        ckpt(rest[0])
