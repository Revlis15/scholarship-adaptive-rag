"""B4 pre-execution checks (read-only; no execution is created). Writes evidence/b4_official/B4_PREFLIGHT.json.
  image digest present in Artifact Registry (immutable repo), job sl-research-b2 config (r2 digest, maxRetries 0, real mode, trust,
  authoritative ledger, VPC), model cache objects for BGE-M3 (generation + SHA-256 = the runtime receipt of E004M@GCP), the
  authoritative revocation ledger (no entry touching E004M/E021*), no existing B4 execution, network (VPC/egress firewall),
  job service-account bucket roles, budget headroom for the three bounded executions.
usage (from phase11_research_initialization, PYTHONPATH=<source>/src): python -s gcp_stage_a_20261209/scripts/b4_preflight.py"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import b2_official_run as R  # noqa: E402

STAGE = HERE.parent
B4 = ("E021H", "E021O", "E021T")


def jg(*a):
    return json.loads(R.g(*a, "--format=json"))


def main():
    out = {"checked_utc": R.now(), "image": R.IMAGE}
    repo = jg("artifacts", "repositories", "describe", "research", "--location=asia-southeast1")
    out["registry_immutable_tags"] = (repo.get("dockerConfig") or {}).get("immutableTags")
    img = jg("artifacts", "docker", "images", "describe", R.IMAGE)
    out["image_present"] = (img.get("image_summary") or {}).get("digest") == R.DIGEST
    out["job"] = {k: v for k, v in R.verify_job().items() if k != "env"} | {"verified": True}
    ex = R.executions()
    out["existing_b4_executions"] = [r for r in ex if r["exp"] in B4]
    assert not out["existing_b4_executions"], "a B4 execution already exists"
    out["running_executions"] = [r["name"] for r in ex if r["completed"] not in ("True", "False")]
    assert not out["running_executions"]
    cache = json.loads((STAGE / "evidence/b2_official/runs/E004M/b0_model_cache.json").read_text("utf-8"))["models"]["BAAI/bge-m3"]
    objs = jg("storage", "objects", "list", f"gs://{R.BUCKET}/models/**")
    gens = {}
    for o in objs:
        if "bge-m3" in o["name"] and cache["revision"] in o["name"]:
            gens[o["name"].split(cache["revision"] + "/", 1)[1]] = int(o["generation"])
    live = {f: gens.get(f) == int(v["generation"]) for f, v in cache["files"].items()}
    out["bge_model_cache"] = {"revision": cache["revision"], "files": len(live), "live_generation_equals_e004m_runtime_receipt": all(live.values()),
                              "mismatch": [f for f, ok in live.items() if not ok]}
    assert all(live.values()), out["bge_model_cache"]
    led = R.subprocess.run([R.GCLOUD, "storage", "cat", f"gs://{R.BUCKET}/{R.LEDGER}", f"--project={R.P}"], check=True,
                           capture_output=True).stdout
    entries = json.loads(led)["entries"]
    hit = [e for e in entries if any(t in str(e.get("value")) for t in ("e004m", "e021"))]
    out["authoritative_ledger"] = {"entries": len(entries), "entries_touching_e004m_or_e021": hit}
    assert not hit
    fw = jg("compute", "firewall-rules", "list", "--filter=network~sl-research-vpc")
    out["firewall"] = sorted((r["name"], r["direction"], r.get("priority"), "deny" if r.get("denied") else "allow") for r in fw)
    pol = jg("storage", "buckets", "get-iam-policy", f"gs://{R.BUCKET}")
    out["bucket_roles_job_sa"] = sorted(b["role"] for b in pol.get("bindings", [])
                                        if "serviceAccount:sl-research-job@scholarlens-dev.iam.gserviceaccount.com" in b.get("members", []))
    worst = sum(R.TIMEOUTS.get(e, (R.TASK_TIMEOUT,))[0] for e in B4) * R.USD_PER_S + 6 * R.TASK_TIMEOUT * R.USD_PER_S
    led2 = json.loads((STAGE / "10_RESOURCE_AND_COST_LEDGER.json").read_text("utf-8"))
    out["budget"] = {"cumulative_usd": led2["cumulative_estimated_usd"], "worst_case_b4_3_runs_6_restores_usd": round(worst, 4),
                     "after_worst_case_usd": round(led2["cumulative_estimated_usd"] + worst, 4), "ceiling_usd": 30.0}
    assert out["budget"]["after_worst_case_usd"] <= 30.0
    p = STAGE / "evidence/b4_official/B4_PREFLIGHT.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1, sort_keys=True, default=str), "utf-8")
    print(json.dumps(out, default=str)[:3000])


if __name__ == "__main__":
    main()
