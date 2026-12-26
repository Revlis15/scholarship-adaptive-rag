"""SL26-RP1-BR6-TRUNC-V1: offline reranker-pair truncation profile of B-R6 (C11 = R30 on TOK512 dense top-50).
Real tokenizer of BAAI/bge-reranker-v2-m3 @953dc6f6 (files verified against reranker.FILES), pairs exactly as the scorer
builds them: tokenizer(question, chunk_text), max_length 512, truncation only_second, padding longest within batch 4 in
dense order. All 73 x 30 = 2 190 pairs; no label, no QREL. Also the same profile for C01 (R30 on E004M, B-R2 evidence).
Usage: br6_truncation.py --snapshot <reranker snapshot> --queries <label-free jsonl> --tok-chunks <chunks.jsonl>
       --tok-rankings <B-R5 rankings.jsonl> --e004m-texts <E004M chunks jsonl (chunk_id,text)> --d30-rankings <B-R2 rankings>
       --out <json>   (no text is written)"""
import argparse
import hashlib
import json
import statistics as st
import sys
from pathlib import Path

ap = argparse.ArgumentParser()
for k in ("snapshot", "queries", "tok-chunks", "tok-rankings", "e004m-texts", "d30-rankings", "out", "harness"):
    ap.add_argument(f"--{k}", type=Path, required=True)
a = ap.parse_args()
sys.path.insert(0, str(a.harness))
import reranker as RR  # noqa: E402

RR.verify_snapshot(a.snapshot)
from transformers import AutoTokenizer  # noqa: E402

tok = AutoTokenizer.from_pretrained(str(a.snapshot), local_files_only=True, trust_remote_code=False)
ML, B, K = RR.SPEC["max_length"], RR.SPEC["batch_size"], 30


def jl(p):
    return [json.loads(x) for x in p.read_text("utf-8").split("\n") if x.strip()]


def stats(v):
    v = sorted(v)
    q = lambda f: v[min(len(v) - 1, int(round(f * (len(v) - 1))))]  # noqa: E731
    return {"n": len(v), "min": v[0], "mean": st.mean(v), "p50": q(.5), "p90": q(.9), "p95": q(.95), "max": v[-1]}


Q = {q["qid"]: q["question"] for q in jl(a.queries)}
q_only = {qid: len(tok(t)["input_ids"]) for qid, t in Q.items()}  # <s> q </s>


def profile(texts, rankings, key):
    pairs, per_q, by_rank = [], {}, {r: [0, 0] for r in range(1, K + 1)}
    padded = 0
    for row in rankings:
        qid = row["qid"]
        ids = [x["chunk_id"] for x in (row[key] if key == "chunk_top50" else row)][:K]
        enc = tok([Q[qid]] * K, [texts[c] for c in ids], truncation=False)
        n = [len(x) for x in enc["input_ids"]]
        p_tokens = [len(tok(texts[c], add_special_tokens=False)["input_ids"]) for c in ids]
        cut = [min(x, ML) for x in n]
        padded += sum(max(cut[i:i + B]) * len(cut[i:i + B]) for i in range(0, K, B))
        t = 0
        for r, (x, pt) in enumerate(zip(n, p_tokens), start=1):
            drop = max(0, x - ML)
            pairs.append({"len": x, "after": min(x, ML), "drop": drop, "ptok": pt})
            by_rank[r][0] += 1
            by_rank[r][1] += drop > 0
            t += drop > 0
        per_q[qid] = t
    over = [p for p in pairs if p["drop"]]
    return {"pairs": len(pairs), "pairs_over_512": len(over), "share_over_512": len(over) / len(pairs),
            "material_threshold_5pct_exceeded": len(over) / len(pairs) > 0.05,
            "pair_tokens_before": stats([p["len"] for p in pairs]), "pair_tokens_after": stats([p["after"] for p in pairs]),
            "passage_tokens_dropped_total": sum(p["drop"] for p in pairs),
            "passage_tokens_total": sum(p["ptok"] for p in pairs),
            "passage_share_dropped": sum(p["drop"] for p in pairs) / sum(p["ptok"] for p in pairs),
            "dropped_per_truncated_pair": stats([p["drop"] for p in over]) if over else None,
            "dropped_share_per_truncated_pair": stats([p["drop"] / p["ptok"] for p in over]) if over else None,
            "padded_tokens_batch4": padded, "padded_tokens_per_query": padded / len(per_q),
            "truncated_pairs_per_query": stats(list(per_q.values())),
            "queries_with_truncation": sum(v > 0 for v in per_q.values()),
            "truncation_by_dense_rank": {r: v[1] for r, v in by_rank.items()}, "per_query_truncated": per_q}


tok_chunks = {r["chunk_id"]: r["text"] for r in jl(a.tok_chunks)}
e004m = {r["chunk_id"]: r["text"] for r in jl(a.e004m_texts)}
tok_rank = jl(a.tok_rankings)
d30 = jl(a.d30_rankings)
assert {r["qid"] for r in tok_rank} == set(Q) == {r["qid"] for r in d30}
assert all(x["chunk_id"] in tok_chunks for r in tok_rank for x in r["chunk_top50"])
assert all(x["chunk_id"] in e004m for r in d30 for x in r["chunk_top50"])
rep = {"version": "SL26-RP1-BR6-TRUNC-V1", "tokenizer": {"model": RR.MODEL_ID, "revision": RR.REVISION},
       "spec": {k: RR.SPEC[k] for k in ("max_length", "truncation", "padding", "batch_size")}, "depth": K,
       "query_tokens_with_specials": stats(list(q_only.values())),
       "inputs_sha256": {k: hashlib.sha256(getattr(a, k.replace("-", "_")).read_bytes()).hexdigest()
                         for k in ("queries", "tok-chunks", "tok-rankings", "e004m-texts", "d30-rankings")},
       "C11_tok512_R30": profile(tok_chunks, tok_rank, "chunk_top50"),
       "C01_e004m_R30": profile(e004m, d30, "chunk_top50")}
a.out.parent.mkdir(parents=True, exist_ok=True)
if a.out.exists():
    raise SystemExit("refusing to overwrite")
a.out.write_text(json.dumps(rep, indent=1, sort_keys=True), "utf-8")
for k in ("C11_tok512_R30", "C01_e004m_R30"):
    r = rep[k]
    print(k, json.dumps({x: r[x] for x in ("pairs", "pairs_over_512", "share_over_512", "passage_tokens_dropped_total",
                                            "passage_share_dropped", "padded_tokens_batch4", "padded_tokens_per_query",
                                            "queries_with_truncation")}))
    print("  before", json.dumps(r["pair_tokens_before"]), "\n  dropped/trunc pair", json.dumps(r["dropped_per_truncated_pair"]),
          "\n  share dropped/trunc pair", json.dumps(r["dropped_share_per_truncated_pair"]),
          "\n  per query", json.dumps(r["truncated_pairs_per_query"]), "\n  by rank", json.dumps(r["truncation_by_dense_rank"]))
print("sha256", hashlib.sha256(a.out.read_bytes()).hexdigest())
