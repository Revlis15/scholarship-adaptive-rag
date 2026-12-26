"""Collect and check the B2 synthetic E2E evidence of one image digest (read-only on GCS).

usage: python b2_collect_e2e.py <image digest sha256:...> <execution name>...
Downloads evidence/<e000|exp>/.../<RUN_ID>/ of each execution into evidence/b2/gcp/runs/<short>/, checks status, image ref,
negatives, model runtime, parent reuse and restore/revocation outcomes, and writes evidence/b2/gcp/e2e_summary.json."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

BUCKET = "scholarlens-dev-research-sl26"
HERE = Path(__file__).resolve().parents[1]
RUNS = HERE / "evidence" / "b2" / "gcp" / "runs"
GCLOUD = shutil.which("gcloud.cmd") or shutil.which("gcloud")
OK_NEG = ("DENIED", "REFUSED", "BLOCKED")
PRECISION = {"E004Q": ("torch.bfloat16", "lasttoken")}
POOL = {"intfloat/multilingual-e5-small": "mean", "BAAI/bge-m3": "cls"}


def g(*a):
    return subprocess.run([GCLOUD, *a], check=True, capture_output=True, text=True).stdout


def fetch(name):
    short = name.rsplit("-", 1)[1]
    listing = g("storage", "ls", f"gs://{BUCKET}/evidence/**").split()
    prefixes = sorted({u.rsplit("/", 1)[0] + "/" for u in listing if f"-{name}/" in u})
    assert len(prefixes) == 1, (name, prefixes)
    d = RUNS / short
    d.mkdir(parents=True, exist_ok=True)
    g("storage", "cp", prefixes[0] + "*", str(d))
    return prefixes[0][len(f"gs://{BUCKET}/"):], d


def load(d, f):
    p = d / f
    return json.loads(p.read_text("utf-8")) if p.exists() else None


def check(name, digest):
    prefix, d = fetch(name)
    env, summ = load(d, "b0_environment.json"), load(d, "exp_summary.json") or load(d, "e000_summary.json") or load(d, "summary.json")
    row = {"execution": name, "evidence_prefix": prefix, "problems": []}
    pb = row["problems"]
    if env is None or digest not in json.dumps(env):
        pb.append("image digest not in b0_environment.json")
    else:
        row["harness"] = env.get("harness")
    if (r := load(d, "e000_receipt.json")) is not None:
        row.update(kind="e000", experiment="E000", status=r["status"])
        pb += [] if r["status"] == "E000_INFERENCE_COMPLETED" else ["status"]
        neg = r.get("negatives") or {}
    elif (r := load(d, "exp_receipt.json")) is not None:
        eid = r.get("experiment") or r.get("expect", {}).get("experiment") or (summ or {}).get("experiment")
        row.update(kind="exp", experiment=eid, status=r["status"])
        pb += [] if r["status"] == "EXP_INFERENCE_COMPLETED" else ["status"]
        neg = r.get("negatives") or {}
        ix, inf, mr = r.get("index", {}), r.get("inference", {}), r.get("model_runtime") or {}
        row.update(index_state=ix.get("state"), shape=ix.get("shape"), chunks=ix.get("chunks"), retrieval_mode=inf.get("retrieval_mode"),
                   queries_ok=inf.get("successful"), model_runtime={k: mr.get(k) for k in ("dtype", "pooling_mode", "max_seq_length", "batch_size")})
        if ix.get("state") != "SEALED_VERIFIED":
            pb.append("index state")
        if ix.get("shape") == "parent_reuse":
            c = ix.get("run", {}).get("counts", {})
            par = r.get("parent", {})
            row["parent_reuse"] = {"parent_state": par.get("state"), "parent_live": par.get("parent_approval_live"),
                                   "chunk_reused": c.get("chunk:REUSED"), "embed_reused": c.get("embed:REUSED"),
                                   "new_vectors": ix.get("new_document_vectors"), "raw_location": ix.get("parent_raw_location"),
                                   "member_eq_parent": ix.get("member_digest") == par.get("index", {}).get("member_digest")}
            pr = row["parent_reuse"]
            if not (pr["parent_state"] == "RESTORED_VERIFIED" and pr["parent_live"] == "ALLOWED" and pr["new_vectors"] == 0
                    and pr["chunk_reused"] == pr["embed_reused"] and pr["raw_location"] == "MATCHED" and pr["member_eq_parent"]):
                pb.append("parent reuse")
        if mr:
            want = PRECISION.get(eid)
            if want and (mr.get("dtype"), mr.get("pooling_mode")) != want:
                pb.append("precision/pooling")
            if not want and mr.get("dtype") != "torch.float32":
                pb.append("dtype")
    elif (r := load(d, "exp_restore.json")) is not None:
        row.update(kind="exprestore", status=r["status"], checkpoint_only=r.get("checkpoint_ledger_only"), live=r.get("live_policy"),
                   serving=r.get("serving_open"), identity=r.get("identity_matches"), revokes=r.get("live_ledger_revokes_this_approval"))
        neg = {}
        if r["status"] != "PASS" or r.get("checkpoint_ledger_only") != "ALLOWED" or not r.get("identity_matches"):
            pb.append("restore")
        if r.get("live_ledger_revokes_this_approval"):
            if (r.get("live_policy"), r.get("serving_open")) != ("DENIED_DENY_REVOKED", "DENIED_INDEX_APPROVAL_REVOKED"):
                pb.append("revocation outcome")
        elif (r.get("live_policy"), r.get("serving_open")) != ("ALLOWED", "ALLOWED"):
            pb.append("live outcome")
    else:
        pb.append("no receipt")
        neg = {}
    bad = {k: v for k, v in neg.items() if k != "unsealed_build_without_seal" and not str(v).startswith(OK_NEG)}
    row["negatives"] = {"count": len(neg), "all_denied": not bad}
    if bad:
        pb.append(f"negatives {sorted(bad)}")
    st = load(d, "exp_staging.json") or load(d, "e000_staging.json") or load(d, "exp_restore_staging.json") or {}
    if st.get("staging_negatives"):
        row["staging_negatives"] = st["staging_negatives"]
    if st.get("work_dir"):
        row["work_dir"] = st["work_dir"]
    row["result"] = "PASS" if not pb else "FAIL"
    return row


def main():
    digest, names = sys.argv[1], sys.argv[2:]
    rows = [check(n, digest) for n in names]
    out = {"schema": "sl26-b2-synthetic-e2e-v1", "image_digest": digest, "runs": rows,
           "passed": sum(r["result"] == "PASS" for r in rows), "total": len(rows)}
    (HERE / "evidence/b2/gcp/e2e_summary.json").write_text(json.dumps(out, indent=1, sort_keys=True), "utf-8")
    for r in rows:
        print(r["execution"][-5:], r.get("kind"), r.get("experiment", ""), r["result"], r["problems"])


if __name__ == "__main__":
    main()
