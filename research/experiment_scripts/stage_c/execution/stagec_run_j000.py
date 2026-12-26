"""SL26-RP1-STAGEC-J000-RUN-V1: run the frozen J000 scorer (scripts/stage_c_j000.py, SL26-RP1-J000-V1) on one
config's generations and fix the generation-failure definition used by GAS (SC-C01):
  GENERATION_FAILURE = J000 format INVALID (this includes an empty answer text, e.g. a gpt-oss output without a final
  channel). Such items are not sent to the judges and score GAS 0.
Usage: stagec_run_j000.py <bundle> <gold_core> <qrel_doc> <generations.jsonl> <config> <out_dir>"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[2] / "scripts"))
import stage_c_j000 as J  # noqa: E402
import stagec_judge_packets as P  # noqa: E402


def main():
    bundle_p, gold_p, qrel_p, gen_p, config, out_dir = sys.argv[1:7]
    bundle = {r["qid"]: r for r in P.jl(bundle_p)}
    gold = P.gold_view(bundle_p, gold_p)
    pos = {}
    for r in P.jl(qrel_p):
        if r["qid"] in bundle and r["relevance"] > 0:
            pos.setdefault(r["qid"], set()).add(r["docid"])
    gens = {r["item_key"]: r for r in P.jl(gen_p)}
    assert set(gens) == set(bundle), "generation item set differs from the 73 Dev questions"
    rows = []
    for qid in sorted(bundle):
        g = gens[qid]
        raw = g["answer_text"]
        r = J.score_item(bundle[qid], raw, gold[qid], pos.get(qid, set()))
        obj, _ = J.parse(raw)
        r["parsed"] = obj
        r["generation_failure"] = r["format"] == "INVALID"
        r["generation_failure_reason"] = (("NO_FINAL_CHANNEL" if g.get("final_channel_found") is False else "FORMAT_INVALID")
                                          if r["generation_failure"] else None)
        r.update({"config": config, "finish_reason": g["finish_reason"], "output_tokens": g["output_tokens"],
                  "prompt_tokens": g["prompt_tokens"], "reasoning_tokens": g.get("reasoning_tokens")})
        rows.append(r)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{config}.j000.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows),
                                             encoding="utf-8", newline="\n")
    agg = J.aggregate(rows)
    agg["generation_failures"] = sum(r["generation_failure"] for r in rows)
    agg["finish_reason_length"] = sum(r["finish_reason"] == "length" for r in rows)
    (out / f"{config}.j000_summary.json").write_text(json.dumps(agg, indent=1), encoding="utf-8")
    print(json.dumps({"config": config, "strict": agg["format_strict_rate"], "valid": agg["format_valid_rate"],
                      "generation_failures": agg["generation_failures"], "abstention": agg["abstention"]}))


if __name__ == "__main__":
    main()
