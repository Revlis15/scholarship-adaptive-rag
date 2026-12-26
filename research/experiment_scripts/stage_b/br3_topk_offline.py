"""SL26-RP1-BR3-TOPK-OFFLINE-V1: B-R3 final top-k, offline from existing rankings (no inference). Dev only, exploratory.

Orderings (all already gated): dense control and R50 from B-R1 (sl-research-rp-296ck, RP1 evaluator gate), R30 from the
D30 execution (D30 gate). For a final chunk cutoff k the context is the top-k chunks; documents are projected in order
(e000_metrics.project). Descriptive B-R3 measures per k (the frozen @5/@10 metrics are unchanged and reported elsewhere):
  ctx_doc_recall@k  = |positive docs in the top-k chunks| / |positive docs|   (generalises the frozen doc_recall_at_5)
  ctx_success@k     = at least one positive doc in the top-k chunks
  ctx_ndcg_linear@k = DCG(linear grades of the unique docs of the top-k chunks, first k) / IDCG(first k)
  chunk_precision@k = share of the k chunks whose document is positive; unique_docs@k; unjudged_chunk_share@k
Paired bootstrap (wave1.paired, 10 000, Random(1103)) on ctx_doc_recall@k and ctx_ndcg@k: ordering vs dense at the same k,
and k vs the next smaller k within an ordering (marginal gain of a larger context).
Usage: br3_topk_offline.py --b-r1 <B-R1 main dir> --d30 <D30 main dir> --out <new dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evaluate_research_rp1 as RP1E  # noqa: E402
import evaluate_research_rp1_d30 as D30E  # noqa: E402

V5 = RP1E.V5
from e000_metrics import _dcg, project  # noqa: E402
from wave1 import paired  # noqa: E402

VERSION = "SL26-RP1-BR3-TOPK-OFFLINE-V1"
KS = (1, 3, 5, 8, 10, 15, 20)


def measures(chunk_docs: list, grades: dict, k: int) -> dict | None:
    pos = {d: g for d, g in grades.items() if g > 0}
    if not pos:
        return None
    top = chunk_docs[:k]
    docs = project(top)
    ideal = sorted(pos.values(), reverse=True)[:k]
    return {"ctx_doc_recall": sum(d in pos for d in docs) / len(pos), "ctx_success": float(any(d in pos for d in docs)),
            "ctx_ndcg_linear": _dcg([grades.get(d, 0) for d in docs[:k]]) / _dcg(ideal),
            "chunk_precision": sum(d in pos for d in top) / len(top), "unique_docs": len(docs),
            "unjudged_chunk_share": sum(d not in grades for d in top) / len(top)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--b-r1", type=Path, required=True)
    ap.add_argument("--d30", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    b1, _, qids, _ = RP1E.gate(a.b_r1)
    d30, _, qids30, _ = D30E.gate(a.d30)
    assert qids == qids30
    import evaluate_exp_gcp as G
    grades = G.qrels()[0]
    orders = {"dense": {q: V5.docs(b1[q]["chunk_top50"]) for q in qids},
              "R30": {q: V5.docs(d30[q]["rerank"]["chunk_top50"]) for q in qids},
              "R50": {q: V5.docs(b1[q]["rerank"]["chunk_top50"]) for q in qids}}
    qs = sorted(q for q in qids if any(g > 0 for g in grades[q].values()))
    m = {o: {k: {q: measures(orders[o][q], grades[q], k) for q in qs} for k in KS} for o in orders}
    rep = {"version": VERSION, "dev_only": True, "queries_with_positive": len(qs), "ks": KS, "table": {}, "vs_dense": {},
           "marginal_k": {}}
    for o in orders:
        rep["table"][o] = {k: {f: sum(m[o][k][q][f] for q in qs) / len(qs) for f in m[o][k][qs[0]]} for k in KS}
        for i, k in enumerate(KS):
            for f in ("ctx_doc_recall", "ctx_ndcg_linear"):
                cur = [m[o][k][q][f] for q in qs]
                if o != "dense":
                    rep["vs_dense"].setdefault(o, {}).setdefault(str(k), {})[f] = paired(cur, [m["dense"][k][q][f] for q in qs])
                if i:
                    rep["marginal_k"].setdefault(o, {}).setdefault(f"{KS[i - 1]}->{k}", {})[f] = \
                        paired(cur, [m[o][KS[i - 1]][q][f] for q in qs])
    a.out.mkdir(parents=True, exist_ok=False)
    (a.out / "br3_topk_offline.json").write_text(json.dumps(rep, indent=1, sort_keys=True, default=str), "utf-8")
    for o in orders:
        print(o, {k: {f: round(v, 3) for f, v in rep["table"][o][k].items()} for k in KS})
    return 0


if __name__ == "__main__":
    sys.exit(main())
