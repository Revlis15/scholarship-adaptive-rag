"""Packets, blinding checks and scoring for F1 with synthetic G024R answers (the G024 answers of other passages) and random judgments, all in a temp folder."""
import json, os, random, sys, tempfile
from pathlib import Path
F = Path(__file__).resolve().parents[1]; R = F.parent; sys.path[:0] = [str(F/"scripts")]
import build_packets_f as B, analyze_fg as Z
os.chdir(R/"stage_c/evaluation"); import audit_f as Q
import stagec_judge_schema as V
rows = B.P.jl; g24 = rows(R/"stage_e/evaluation/j000/G024.j000.jsonl"); rng = random.Random(7)
with tempfile.TemporaryDirectory() as t:
    out = Path(t); m = B.f1(g24, out); assert m["main"] == 146 and m["repeat"] == 20 and m["shared_answers"] == 0 and m["generation_failures"] == 0, m
    Q.E = out; Q.main, Q.repeat = (sorted((out/"packets").glob(f"{k}_packet_*.jsonl")) for k in ("main", "repeat")); Q.check()
    sd = {k: {} for k in ("sonnet", "sol")}
    for k in sd:
        for w, ps in (("main", Q.main), ("repeat", Q.repeat)):
            for x in (x for p in ps for x in Q.A.rows(p)):
                ab = x["answer"]["insufficient"]; sd[k][w, x["item_id"]] = dict(item_id=x["item_id"], abstention=(("appropriate" if x["gold_expected_behaviour"] == "ABSTAIN" else "inappropriate") if ab else "not_abstained"), required_claims=[dict(index=c["index"], status=rng.choice(Z.gas.CLAIM_STATUS), supported_by_context=rng.random() < .7) for c in x["gold_required_claims"]],
                    answer_claims=[] if ab else [dict(claim="x", support="supported", cited_labels=["E1"], citation_supports=True)], context_sufficiency="sufficient", conflict_handling="n/a", vietnamese_usability=2, rationale="synthetic")
    its = {y["item_id"]: y for p in Q.main for y in Q.A.rows(p)}; need = {r["qid"]: len(its[r["item_id"]]["gold_required_claims"]) for r in rows(out/"TREATMENT_MAPPING_SEALED.jsonl")}
    g = Z.scores(out, {"G024": g24, "G024R": g24}, need, None, sd); ids = sorted(need); assert len(ids) == 73 and all(None not in w.values() for v in g.values() for w in v.values())
    m12 = {r["qid"]: Z.W.dense_signals(r["chunk_top50"])["margin12"] for r in rows(R/"evidence/main/rankings.jsonl")}; li = lambda k, a: [g[k][a][q] for q in ids]
    r, _ = Z.f1(ids, [m12[q] for q in ids], li("sonnet", "G024"), li("sonnet", "G024R"), (li("sol", "G024"), li("sol", "G024R"))); assert r["out_of_fold_rate"] <= .52 and r["final_rate_on_dev"] <= .5; print("eval tests ok; synthetic status:", r["status"])
