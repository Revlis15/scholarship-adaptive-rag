"""SL26-RP1-STAGEC-BUDGET-V1: Stage C execution matrix and budget from verified asia-southeast1 list prices.

Prices: Cloud Billing Catalog API, read 2026-12-16 (service 152E-C115-5142 Cloud Run, 95FF-2EF5-5EA1 Cloud Storage):
Jobs CPU 0.0000216 USD/vCPU-s, Jobs memory 0.0000024 USD/GiB-s, NVIDIA L4 no zonal redundancy 0.00022404 USD/s,
Standard Storage Singapore 0.020 USD/GiB-month. Artifact Registry 0.10 USD/GiB-month (pricing page, all regions).
Free tier and taxes are not deducted. Durations are planning estimates; caps are the hard task timeouts.
Usage: stage_c_budget.py --out-dir <stage_c>"""
import argparse
import csv
import json
from pathlib import Path

PRICE = {"l4_s": 0.00022404, "vcpu_s": 0.0000216, "gib_s": 0.0000024, "gcs_gib_month": 0.020, "ar_gib_month": 0.10}
PROFILES = {"GPU-L4-8C32G": {"gpu": 1, "vcpu": 8, "gib": 32}, "CPU-8C16G": {"gpu": 0, "vcpu": 8, "gib": 16}}


def usd_per_s(p):
    q = PROFILES[p]
    return q["gpu"] * PRICE["l4_s"] + q["vcpu"] * PRICE["vcpu_s"] + q["gib"] * PRICE["gib_s"]


# id, group, profile, model(s), calls, prompt tokens, max output tokens/call, expected min, cap min, purpose
ROWS = [
    ("C-MF", "storage", "CPU-8C16G", "6 pinned checkpoints -> GCS (79.0 GB)", 0, 0, 0, 25, 60,
     "copy pinned weights once; per-file SHA-256 receipt"),
    ("C-P0", "pilot", "GPU-L4-8C32G", "Qwen3-8B-FP8, gpt-oss-20b, gemma-4-12B-it-FP8 (judge)", 3 * 26, 3 * 26 * 2000, 2048,
     30, 60, "synthetic fixtures only: quota, image, GCS mount, FP8/MXFP4 on L4, templates, greedy repeatability"),
    ("G010A", "generator", "GPU-L4-8C32G", "Qwen3-4B BF16", 83, 157_000, 512, 12, 40, "size ladder"),
    ("G010B", "generator", "GPU-L4-8C32G", "Qwen3-8B BF16 (baseline)", 83, 157_000, 512, 14, 40, "baseline"),
    ("G010C", "generator", "GPU-L4-8C32G", "Qwen3-8B FP8 (precision control)", 83, 157_000, 512, 12, 40,
     "separates precision from size"),
    ("G010D", "generator", "GPU-L4-8C32G", "Qwen3-14B FP8", 83, 157_000, 512, 15, 40, "size ladder (BF16 does not fit)"),
    ("G010E", "generator", "GPU-L4-8C32G", "gpt-oss-20b MXFP4, reasoning low", 83, 156_000, 2048, 15, 40,
     "other family, native MXFP4"),
    ("J010A", "judge", "GPU-L4-8C32G", "gemma-4-12B-it FP8 (primary judge)", 365 + 120, 485 * 3300, 700, 45, 90,
     "all 5 x 73 outputs + 40 synthetic x 3 repeats"),
    ("J010B", "judge", "GPU-L4-8C32G", "gpt-oss-20b (secondary judge, Qwen outputs only)", 292 + 120, 412 * 3300, 1200,
     30, 60, "inter-judge agreement and family-bias check; never judges its own outputs"),
    ("C-RR", "contingency", "GPU-L4-8C32G", "one rerun of any single row (infra failure or documented judge fix)", 0, 0,
     0, 0, 60, "used only with a written reason in the Decision Log"),
]
STORAGE = [("GCS model cache", 79.0 / 1.073741824, PRICE["gcs_gib_month"], 1, 2),
           ("Artifact Registry vLLM image", 10.0, PRICE["ar_gib_month"], 1, 2)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, required=True)
    a = ap.parse_args()
    out, tot = [], {"expected": 0.0, "cap": 0.0}
    groups = {}
    for (rid, grp, prof, model, calls, ptok, maxout, exp_m, cap_m, why) in ROWS:
        rate = usd_per_s(prof)
        e, c = exp_m * 60 * rate, cap_m * 60 * rate
        tot["expected"] += e
        tot["cap"] += c
        g = groups.setdefault(grp, [0.0, 0.0])
        g[0] += e
        g[1] += c
        out.append({"id": rid, "group": grp, "profile": prof, "model": model, "calls": calls, "prompt_tokens_est": ptok,
                    "max_output_tokens_per_call": maxout, "expected_min": exp_m, "timeout_min": cap_m,
                    "usd_per_hour": round(rate * 3600, 4), "expected_usd": round(e, 3), "cap_usd": round(c, 3),
                    "purpose": why})
    st = [{"item": n, "gib": round(g, 1), "usd_per_gib_month": p, "expected_months": em, "cap_months": cm,
           "expected_usd": round(g * p * em, 2), "cap_usd": round(g * p * cm, 2)} for n, g, p, em, cm in STORAGE]
    summary = {"version": "SL26-RP1-STAGEC-BUDGET-V1", "prices_usd": PRICE, "price_source":
               "Cloud Billing Catalog API asia-southeast1, read 2026-12-16 (list price, before free tier)",
               "compute_by_group_usd": {k: {"expected": round(v[0], 2), "cap": round(v[1], 2)} for k, v in groups.items()},
               "compute_usd": {k: round(v, 2) for k, v in tot.items()},
               "storage_usd": {"expected": round(sum(s["expected_usd"] for s in st), 2),
                               "cap": round(sum(s["cap_usd"] for s in st), 2)},
               "human_evaluation_usd": 0.0, "external_api_usd": 0.0}
    summary["total_usd"] = {k: round(summary["compute_usd"][k] + summary["storage_usd"][k], 2) for k in ("expected", "cap")}
    lean = {"G010C", "J010B"}
    lean_cap = sum(r["cap_usd"] for r in out if r["id"] not in lean) + summary["storage_usd"]["cap"]
    summary["lean_variant_without_G010C_J010B_cap_usd"] = round(lean_cap, 2)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    with (a.out_dir / "04_EXECUTION_MATRIX.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    (a.out_dir / "05_BUDGET.json").write_text(json.dumps({"summary": summary, "storage": st}, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
