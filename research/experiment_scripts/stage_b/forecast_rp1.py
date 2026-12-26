"""B-R1 cost and capacity forecast from the measured smoke (GCP_RESEARCH_RP1). Prices asia-southeast1 Cloud Run jobs.
Usage: forecast_rp1.py <smoke_report.json> <smoke wall s> <modelfetch wall s> [main padded tokens]"""
import json
import sys

CPU, MEM = 0.0000216, 0.0000024  # USD per vCPU-s, per GiB-s
rep = json.loads(open(sys.argv[1], encoding="utf-8").read())
smoke_s, fetch_s = float(sys.argv[2]), float(sys.argv[3])
work_tokens = float(sys.argv[4]) if len(sys.argv) > 4 else 1.35e6
m = rep.get("measure") or rep
tps = m.get("padded_tokens_per_forward_second") or m.get("throughput", {}).get("padded_tokens_per_forward_second")
forward_s = work_tokens / tps
main_s = forward_s * 1.15 + 600  # dense, hydrate, embedder load, restore/staging, publication
cost = lambda s, cpu, gib: s * (cpu * CPU + gib * MEM)  # noqa: E731
items = {"modelfetch": cost(fetch_s, 4, 16), "smoke": cost(smoke_s, 8, 16), "main_forecast": cost(main_s, 8, 16),
         "main_worst_timeout": cost(4800, 8, 16), "gcs_ops": 0.05}
spent = items["modelfetch"] + items["smoke"] + items["gcs_ops"]
print(json.dumps({"throughput_padded_tok_s": tps, "forward_s": forward_s, "main_s_forecast": main_s,
                  "main_within_timeout": main_s < 4800 - 300, "items_usd": items,
                  "total_forecast_usd": spent + items["main_forecast"], "total_worst_usd": spent + items["main_worst_timeout"],
                  "budget_usd": 1.50}, indent=1))
