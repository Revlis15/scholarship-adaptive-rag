"""SL26-RP1-STAGEC-CPU-PILOT-COLLECT-V1: aggregate the CPU pilot receipts (local copies) into one JSON summary.

Input: results/raw/ mirrored from gs://.../STAGEC-C-P0-CPU-20261220/ (receipts, eq5 reports, items).
Measured values are kept apart from derived estimates; every estimate names its inputs."""
import json
import statistics
import sys
from pathlib import Path

RAW = Path(sys.argv[1])
OUT = Path(sys.argv[2])
VM_USD_H = 0.6530
DEV = {"qwen3": {"prompt_tokens_73": 137608, "p_mean": 1885.0}, "gpt-oss": {"prompt_tokens_73": 136548, "p_mean": 1870.5}}
ASSUMED_OUT = {"qwen3": 250, "gpt-oss": 700}  # compute_fallback V1 assumptions (no Dev outputs exist)


def receipts(arm):
    out = []
    for p in sorted((RAW / arm / "receipts").glob("*.json")):
        out.append(json.loads(p.read_text("utf-8")))
    return out


def item_rows(arm, pass_name):
    d = RAW / arm / pass_name / "items"
    return [json.loads(p.read_text("utf-8")) for p in sorted(d.glob("*.json"))] if d.exists() else []


def phases(rows):
    """Prefill/decode split from vLLM per-request timestamps (engine-core monotonic clock)."""
    t = [r["timing"] for r in rows if r.get("timing") and r["timing"].get("first_token_ts")]
    if not t:
        return None
    start = min(x["scheduled_ts"] or x["queued_ts"] for x in t)
    first = max(x["first_token_ts"] for x in t)
    last = max(x["last_token_ts"] for x in t)
    p_tok = sum(r["prompt_tokens"] for r in rows)
    o_tok = sum(r["output_tokens"] for r in rows)
    ttft = [x["first_token_ts"] - (x["scheduled_ts"] or x["queued_ts"]) for x in t]
    per_req = [(r["output_tokens"] - 1) / (r["timing"]["last_token_ts"] - r["timing"]["first_token_ts"])
               for r in rows if r.get("timing") and r["output_tokens"] > 1
               and r["timing"]["last_token_ts"] > r["timing"]["first_token_ts"]]
    return {"requests": len(t), "prompt_tokens": p_tok, "output_tokens": o_tok,
            "prefill_phase_s": round(first - start, 2), "decode_phase_s": round(last - first, 2),
            "end_to_end_s": round(last - start, 2),
            "prefill_tok_per_s": round(p_tok / max(first - start, 1e-6), 1),
            "decode_tok_per_s_aggregate": round((o_tok - len(t)) / max(last - first, 1e-6), 2),
            "ttft_s_median": round(statistics.median(ttft), 2), "ttft_s_max": round(max(ttft), 2),
            "decode_tok_per_s_per_request_median": round(statistics.median(per_req), 2) if per_req else None,
            "mean_output_tokens": round(o_tok / len(t), 1)}


def main():
    summary = {}
    for arm_dir in sorted(p for p in RAW.iterdir() if p.is_dir() and p.name.startswith("G010")):
        arm = arm_dir.name
        recs = receipts(arm)
        s = {"receipts": []}
        for r in recs:
            s["receipts"].append({k: r.get(k) for k in ("attempt", "status", "passes_requested", "wall_seconds",
                                                          "host_mem_peak_gib")}
                                 | {"model_load": r.get("steps", {}).get("model_load")})
            for k in ("pass_main", "pass_repeat", "pass_smoke", "greedy_repeat", "eq2_token_counts", "eq5_vllm", "eq5_source",
                      "tokenizer_pins", "inputs", "staging"):
                if k in r.get("steps", {}):
                    v = r["steps"][k]
                    if k == "staging":
                        v = {"status": v["status"], "seconds": v["seconds"], "model_bytes": v["model_bytes"],
                             "files": len(v["files"]), "all_ok": all(f["ok"] for f in v["files"].values())}
                    if k == "eq2_token_counts":
                        v = {kk: vv for kk, vv in v.items() if kk != "per_item"}
                    s.setdefault("steps", {})[f"{k}@{r['attempt']}"] = v
            if r.get("precision", {}).get("loaded_model") or r.get("precision", {}).get("activation_dtype"):
                p = r["precision"]
                lm = p.get("loaded_model") or {}
                s["precision"] = {"weight_storage": p.get("weight_storage"), "config_quantization": p.get("config_quantization"),
                                  "activation_dtype": p.get("activation_dtype"), "kv_cache_dtype_effective": p.get("kv_cache_dtype_effective"),
                                  "quantization_method": p.get("quantization_method"),
                                  "loaded_param_elements_by_dtype": lm.get("param_elements_by_dtype"),
                                  "linear_methods": sorted({k.split("|")[0].split(":")[1] + ("|" + k.split("|")[1].split(" object")[0]
                                                                                             if "|" in k else "")
                                                            for k in lm.get("method_classes", {})}),
                                  "probe_error": p.get("loaded_model_error")}
                s["environment"] = {k: r["environment"].get(k) for k in ("cpu_model", "torch_cpu_capability", "torch", "vllm",
                                                                          "logical_cpus", "cpu_env")}
        for pass_name in ("main", "repeat", "smoke"):
            rows = item_rows(arm, pass_name)
            attempts = sorted({r["attempt"] for r in rows})
            if len(attempts) > 1:
                # engine timestamps are per-process monotonic clocks: time only the items generated by the last
                # (resumed) attempt, which ran in one process with a cold prefix cache
                rows = [r for r in rows if r["attempt"] == attempts[-1]]
                s[f"timing_{pass_name}_note"] = f"items of last attempt {attempts[-1]} only ({len(rows)} of 9)"
            if rows:
                s[f"timing_{pass_name}"] = phases(rows)
        eq5 = sorted((RAW / arm / "eq5").glob("eq5_ref_report.*.json")) if (RAW / arm / "eq5").exists() else []
        if eq5:
            e = json.loads(eq5[-1].read_text("utf-8"))
            s["eq5_ref"] = {k: e.get(k) for k in ("status", "load_mode", "metrics", "hf_param_dtypes", "env", "load_seconds",
                                                   "seconds", "load_error_stored_format", "load_error_dequantized")}
        fam = "gpt-oss" if arm == "G010E" else "qwen3"
        # the repeat pass re-sends the same prompts and is served from the prefix cache: never use it for prefill rates
        t = s.get("timing_main")
        s["timing_basis"] = "main" + (" (last attempt only)" if s.get("timing_main_note") else "")
        loads = [x["model_load"]["seconds"] for x in s["receipts"] if x.get("model_load") and x["model_load"].get("seconds")]
        if t:
            p_dev = DEV[fam]["prompt_tokens_73"] + 10 * DEV[fam]["p_mean"]
            est = {}
            for label, mean_out in (("synthetic_mean_output", t["mean_output_tokens"]), ("design_assumed_output", ASSUMED_OUT[fam])):
                o_dev = 83 * mean_out
                sec = (max(loads) if loads else 0) + p_dev / t["prefill_tok_per_s"] + o_dev / t["decode_tok_per_s_aggregate"]
                est[label] = {"mean_output_tokens": mean_out, "seconds": round(sec), "hours": round(sec / 3600, 2),
                              "usd_vm_only": round(sec / 3600 * VM_USD_H, 3)}
            s["full_stage_c_estimate"] = {"basis": "load + Dev prompt tokens / measured prefill rate + Dev output tokens / measured "
                                                   "aggregate decode rate at 9 concurrent requests (lower bound on concurrency)",
                                          "dev_prompt_tokens": p_dev, **est}
        summary[arm] = s
    OUT.write_text(json.dumps(summary, indent=1, ensure_ascii=False), "utf-8", newline="\n")
    print(json.dumps({a: {"basis": v.get("timing_basis"), "t": {k: (v.get("timing_main") or {}).get(k) for k in ("prefill_tok_per_s", "decode_tok_per_s_aggregate", "ttft_s_median", "end_to_end_s", "mean_output_tokens")},
                          "eq5": (v.get("eq5_ref") or {}).get("status"),
                          "est_h": {k: e["hours"] for k, e in (v.get("full_stage_c_estimate") or {}).items() if isinstance(e, dict) and "hours" in e}}
                      for a, v in summary.items()}, indent=1))


if __name__ == "__main__":
    main()
