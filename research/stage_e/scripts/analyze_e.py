"""Stage E analysis: frozen GAS scorer, frozen helpers, frozen select_e rule. Needs both seals.  analyze_e.py | analyze_e.py smoke (random judgments, nothing written)"""
import json, os, random, sys
from pathlib import Path
from statistics import mean
sys.path.insert(0, str(Path(__file__).resolve().parent))
D = Path(__file__).resolve().parents[1]; R = D.parent; ROOT = R/"stage_c/evaluation"; os.chdir(ROOT)
import audit_e as Q, select_e as S
sys.path.insert(0, str(ROOT/"sol"))
import analysis as F
A = Q.A; gas = F.gas; NEW = S.ARMS; ARMS = ("C00", *NEW); FREEZE = "8a940bce338c871d0a574b670dc3196fdc15de5660d0866ddbfc31eb2faa3c63"
SEC = ("correctness", "completeness", "faithfulness", "citation_support_precision", "unsupported_claims", "contradicted_claims")

def historical():
    old = {}
    for k, f, h in (("sonnet", ROOT/"inbox/claude", "c0fe5fbd94ee2de399e1217a756adf30b8f77c3287fd02cdec4b5d09cb82bf84"), ("sol", ROOT/"inbox/dev_sol/packets", "b6ec4304e2f8842a08fb682c0364756aa4ef2d5e8b46c01189af70f485629d4c")):
        assert A.sha(f/"SEALED_SHA256SUMS.txt") == h
        for l in (f/"SEALED_SHA256SUMS.txt").read_text().splitlines(): x, n = l.split("  ", 1); assert A.sha(f/n) == x
        old[k] = {y["item_id"]: y for p in f.glob("dev_packet_*.judgments.jsonl") for y in A.rows(p)}
    return old

def analyze(sd, seals, gaps):
    M = A.rows(D/"evaluation/TREATMENT_MAPPING_SEALED.jsonl"); ids = {(m["config"], m["qid"]): m["item_id"] for m in M}; inv = {}
    for m in M: inv.setdefault(m["item_id"], (m["config"], m["qid"]))
    items = {x["item_id"]: x for p in Q.main for x in A.rows(p)}; j0 = {("C00", r["qid"]): r for r in A.rows(A.H/"full/j000/G010B.j000.jsonl")} | {(a, r["qid"]): r for a in NEW for r in A.rows(D/f"evaluation/j000/{a}.j000.jsonl")}
    pack = {a: A.rows((R/"stage_d/contexts/C00.packing.jsonl") if a == "C00" else D/f"contexts/{a}.packing.jsonl") for a in ARMS}; qs = sorted(r["qid"] for r in pack["C00"]); assert len(qs) == 73
    gen = A.read(D/"evaluation/GENERATION_SUMMARY.json"); rep = [x["item_id"] for p in Q.repeat for x in A.rows(p)]; hist = historical(); hid = {m["qid"]: m["item_id"] for m in A.rows(A.H/"full/evaluation/TREATMENT_MAPPING_SEALED.jsonl") if m["config"] == "G010B"}
    J = lambda k, a, q, w="main": sd[k].get((w, ids.get((a, q)))); need = {q: len(items[ids["C00", q]]["gold_required_claims"]) for q in qs}
    def score(a, q, j): r = j0[a, q]; return gas.score_item(r["gold_answer_kind"], need[q], r["generation_failure"], j, F.schema.check)
    res, ci, series = dict(status="PROVISIONAL_NOT_HUMAN_VALIDATED", control="C00 re-judged in Stage E", multiple_comparisons="7 contrasts, unadjusted", seals=seals), {}, {}
    for k in sd:
        arms, V = {}, {a: [score(a, q, J(k, a, q)) for q in qs] for a in ARMS}
        for a in ARMS:
            v = V[a]; series[k, a] = [x["gas"] for x in v]; un = [x for x in v if x["abstain_item"]]; an = [x for x in v if not x["abstain_item"]]; st = [c["status"] for q in qs if (j := J(k, a, q)) for c in j["required_claims"]]
            arms[a] = dict(metrics=gas.aggregate(v), intervals=F.intervals(v), focus=dict(false_abstention=sum(bool(x.get("judge_abstained")) for x in an), correct_abstention=sum(x["gas"] == 1 for x in un), answered_unanswerable=sum(not x.get("judge_abstained") for x in un),
                unsupported_or_contradicted_on_unanswerable=sum(x.get("unsupported_claims", 0)+x.get("contradicted_claims", 0) for x in un), claim_status={s: st.count(s) for s in gas.CLAIM_STATUS},
                unsupported_claims_total=sum(x.get("unsupported_claims", 0) for x in v), contradicted_claims_total=sum(x.get("contradicted_claims", 0) for x in v), items_with_ungrounded_claim=sum(x.get("unsupported_claims", 0)+x.get("contradicted_claims", 0) > 0 for x in v)))
        pair = {(a, b): F.paired(series[k, a], series[k, b]) for a in ARMS for b in ARMS if a != b}; ci[k] = {x: c["paired_bootstrap_95"] for x, c in pair.items()}
        old = [score("C00", q, hist[k][hid[q]])["gas"] for q in qs]; dif = {}
        for i in rep: a, q = inv[i]; dif.setdefault(a, []).append(score(a, q, sd[k]["repeat", i])["gas"]-score(a, q, sd[k]["main", i])["gas"])
        alld = [x for v in dif.values() for x in v]
        res[k] = dict(arms=arms, vs_c00={a: pair[a, "C00"] for a in NEW}, between={f"{a}-{b}": pair[a, b] for n, a in enumerate(NEW) for b in NEW[n+1:]}, secondary_vs_c00={a: {m: F.paired([x.get(m) for x in V[a]], [x.get(m) for x in V["C00"]]) for m in SEC} for a in NEW},
            by_kind={t: {a: mean(x["gas"] for x in V[a] if x["answer_kind"] == t) for a in ARMS} for t in sorted({x["answer_kind"] for x in V["C00"]})},
            c00_drift_stage_e_minus_stage_c=dict(F.paired(series[k, "C00"], old), mean_abs=mean(abs(x-y) for x, y in zip(series[k, "C00"], old)), changed=sum(x != y for x, y in zip(series[k, "C00"], old)), dimensions=F.dimensions([(J(k, "C00", q), hist[k][hid[q]]) for q in qs])),
            repeat=dict(n=len(alld), mean_abs=mean(map(abs, alld)), mean_signed=mean(alld), max_abs=max(map(abs, alld)), by_arm={a: mean(map(abs, v)) for a, v in dif.items()}), repeat_dimensions=F.dimensions([(sd[k]["main", i], sd[k]["repeat", i]) for i in rep]))
    d0 = R/"stage_d/evaluation"; dm = {m["qid"]: m["item_id"] for m in A.rows(d0/"TREATMENT_MAPPING_SEALED.jsonl") if m["config"] == "C01"}; dj = {r["qid"]: r for r in A.rows(d0/"j000/C01.j000.jsonl")}; by = {}
    for k, f, h in (("sonnet", d0/"inbox/sonnet", "5efdf701b6c90890fdd8ffa09d6b09cbe17f8c4a04f322b59cff603d3f859c29"), ("sol", d0/"inbox/sol/packets", "f0c77c18a5f02fdb7466238b482517e4ef9c55b9f93ac082e5e88edd08f8cc77")):
        assert A.sha(f/"SEALED_SHA256SUMS.txt") == h; y = {x["item_id"]: x for p in f.glob("main_packet_*.judgments.jsonl") for x in A.rows(p)}
        by[f"{k}:C01:stage_d"] = {q: gas.score_item(dj[q]["gold_answer_kind"], need[q], dj[q]["generation_failure"], y[dm[q]], F.schema.check)["gas"] for q in qs}; by[f"{k}:C00:stage_c"] = {q: score("C00", q, hist[k][hid[q]])["gas"] for q in qs}
        for a in ARMS: by[f"{k}:{a}:stage_e"] = dict(zip(qs, series[k, a]))
    res["_by_question"] = by
    res["agreement"] = {a: F.dimensions([(J("sonnet", a, q), J("sol", a, q)) for q in qs]) for a in ARMS}; res["agreement"]["all_judged_items"] = F.dimensions([(sd["sonnet"]["main", i], sd["sol"]["main", i]) for i in items]); res["sonnet_minus_sol"] = {a: F.paired(series["sonnet", a], series["sol", a]) for a in ARMS}
    gates = {a: dict(Q1=gen[a]["main"]["n"]+gen[a]["reused_c00"] == 73, Q2=all(None not in series[k, a]+series[k, "C00"] for k in sd), Q3=not any(j0[a, q]["generation_failure"] or j0[a, q].get("citation_valid") is False for q in qs), Q4=gaps == 0) for a in NEW}
    tok = {a: mean(r["evidence_tokens"] for r in pack[a]) for a in ARMS}; res["gates"] = gates; res["evidence_tokens_mean"] = tok; res["answer_without_citation_rate"] = {a: A.read((A.H/"full/j000/G010B.j000_summary.json") if a == "C00" else D/f"evaluation/j000/{a}.j000_summary.json")["answer_without_citation_rate"] for a in ARMS}
    res["decision"] = S.select({a: res["sonnet"]["arms"][a]["metrics"]["gas"] for a in NEW}, {a: ci["sonnet"][a, "C00"] for a in NEW}, {a: ci["sol"][a, "C00"] for a in NEW}, {(a, b): ci["sonnet"][a, b] for a in NEW for b in NEW if a != b},
                               {a: all(g.values()) for a, g in gates.items()}, {a: gen[a]["repeat_token_identical"] for a in NEW}, tok); return res

def main():
    f = D/"SHA256SUMS_STAGE_E_FREEZE.txt"; assert A.sha(f) == FREEZE and any(l == A.sha(Path(S.__file__))+"  ./scripts/select_e.py" for l in f.read_text().splitlines())
    x = {"sonnet": Q.seal(D/"evaluation/inbox/sonnet", "claude"), "sol": Q.seal(D/"evaluation/inbox/sol/packets", "codex")}
    r = analyze({k: v[0] for k, v in x.items()}, {k: dict(sha256=v[1], rationale_over_60_words=v[2]) for k, v in x.items()}, A.read(D/"evaluation/READ_COVERAGE.json")["gaps"])
    (D/"evaluation/GAS_BY_QUESTION.json").open("x").write(json.dumps(r.pop("_by_question"), indent=1))
    (D/"evaluation/ANALYSIS.json").open("x", encoding="utf8").write(json.dumps(r, indent=1, ensure_ascii=False)); print(json.dumps(r["decision"]))
def smoke():
    rng = random.Random(1); sd = {}
    for k in ("sonnet", "sol"):
        sd[k] = {}
        for w, ps in (("main", Q.main), ("repeat", Q.repeat)):
            for x in (x for p in ps for x in A.rows(p)):
                ab = x["answer"]["insufficient"]; sd[k][w, x["item_id"]] = dict(item_id=x["item_id"], abstention=(("appropriate" if x["gold_expected_behaviour"] == "ABSTAIN" else "inappropriate") if ab else "not_abstained"), required_claims=[dict(index=c["index"], status=rng.choice(gas.CLAIM_STATUS), supported_by_context=rng.random() < .7) for c in x["gold_required_claims"]],
                    answer_claims=[] if ab else [dict(claim="x", support=rng.choice(["supported", "unsupported"]), cited_labels=["E1"], citation_supports=True)], context_sufficiency="sufficient", conflict_handling="not_applicable", vietnamese_usability=2, rationale="synthetic")
    b = F.schema.check; F.schema.check = lambda j: []; r = analyze(sd, {}, 0); F.schema.check = b; json.dumps(r); print("smoke ok", len(r["sonnet"]["between"]), r["decision"]["selected"] in ("C00", *NEW))
if __name__ == "__main__": smoke() if sys.argv[1:] == ["smoke"] else main()
