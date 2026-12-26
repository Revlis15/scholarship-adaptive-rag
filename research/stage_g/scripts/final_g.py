"""Single unblinding and the final analysis. All four seals are verified before the treatment mapping is read; UNBLINDED.json can be created only once."""
import datetime, json, os
from collections import Counter
from statistics import mean
import joint_data as D
import luna3, analyze_g as G2, analyze_g3 as G3
import analyze_fg as Z
def seals(): 
    os.chdir(D.R/"stage_c/evaluation"); import audit_l as Q; D.point(Q); s = {"sonnet": Q.seal(D.E/"inbox/sonnet", "claude")} | {f"luna{k}": Q.seal(D.E/f"inbox/luna_pass{k}/packets", "codex") for k in (1, 2, 3)}; assert D.J(D.E/"READ_COVERAGE.json")["gaps"] == 0; return Q, s
def analyse(out, sealed, rows, contexts, sent):
    """sealed = {judge: {(main|repeat, item): judgment}}; rows = mapping. Returns the result document."""
    import stagec_judge_schema as V; import stagec_gas as gas
    s, g, br = D.split_of(), D.gold(), D.branch(); docs, shared = D.qrel(); ids = {(m["config"], m["qid"]): m["item_id"] for m in rows}; qof = {m["item_id"]: m["qid"] for m in rows}; fail = {(a, r["qid"]) for a in D.ARMS for r in D.answers(a)[1] if r["generation_failure"]}
    sc = lambda i, j: gas.score_item(g[qof[i]]["answer_kind"], len(g[qof[i]]["components"]), False, j, V.check); val = lambda i, j: sc(i, j)["gas"]; items = sorted(qof); absent = {i for i in items if g[qof[i]]["answer_kind"] == gas.ABSTAIN_KIND}
    arm = lambda f: {a: {q: 0. if (a, q) in fail else f(ids[a, q]) for q in s} for a in D.ARMS}; full = lambda f: (lambda x: x | {"ADAPTIVE": {q: x[br[q]][q] for q in s}})(arm(f))
    son = {i: val(i, sealed["sonnet"]["main", i]) for i in items}; assert None not in son.values(); ps = [{i: sealed[f"luna{k}"].get(("main", i)) for i in items} for k in (1, 2, 3)]
    agg = luna3.aggregate(ps, [{i: contexts[k]["main", i] for i in items} for k in range(3)], [{i: sent[k]["main", i] for i in items} for k in range(3)], val); S = full(son.get); LU = {k: full(lambda i: agg[i][k]) for k in ("official", "first", "mean")}
    rr = {q: br[q] == "G024R" for q in s}; share = lambda qs: mean(rr[q] for q in qs); sub = lambda x, qs: {a: {q: v[q] for q in qs} for a, v in x.items()}; run = lambda qs: G3.run(sub(S, qs), {k: sub(v, qs) for k, v in LU.items()}, {q: docs[q] for q in qs}, share(qs)); pooled = run(sorted(s)); C = (("ADAPTIVE", "G024"), ("G024", "C00"), ("ADAPTIVE", "G024R"), ("ADAPTIVE", "C00"), ("G024R", "G024"))
    def est(x, qs, c): qs = [q for q in qs if None not in (x[c[0]][q], x[c[1]][q])]; r = Z.contrast([x[c[0]][q] for q in qs], [x[c[1]][q] for q in qs]); return {k: r[k] for k in ("absolute", "n_pairs", "improved", "declined", "unchanged", "paired_bootstrap_95")}
    split = {n: dict(questions=len(qs), reranked=sum(rr[q] for q in qs), gas={j: {a: mean(v for q in qs if (v := x[a][q]) is not None) for a in x} for j, x in (("sonnet", S), ("luna", LU["official"]))}, contrasts={j: {f"{a}-{b}": est(x, qs, (a, b)) for a, b in C} for j, x in (("sonnet", S), ("luna", LU["official"]))}) for n, qs in {**{k: sorted(q for q in s if s[q] == k) for k in D.SPLITS}, "POOLED": sorted(s)}.items()}
    drop = set().union(*shared.values()); keep = sorted(set(s)-drop); ex = run(keep); cl = G2.clusters(docs)
    def desc(j, a, qs):
        x = [sc(i, sealed[j]["main", i]) for q in qs for i in [ids[(br[q] if a == "ADAPTIVE" else a), q]]]; t = gas.aggregate(x); return {k: t[k] for k in ("gas", "gas_answerable", "gas_abstain_items", "faithfulness", "citation_support_precision", "conflict_acknowledged_rate", "vietnamese_usability")} | dict(false_abstention=t["abstention_judge"]["FP"], missed_abstention=t["abstention_judge"]["FN"], correct_abstention=t["abstention_judge"]["TP"], unsupported_claims=sum(r["unsupported_claims"] for r in x), contradicted_claims=sum(r["contradicted_claims"] for r in x), answer_claims=sum(r["answer_claims"] for r in x))
    de = {j: {n: {a: desc(j, a, [q for q in s if n in (s[q], "POOLED")]) for a in (*D.ARMS, "ADAPTIVE")} for n in ("VALIDATION", "TEST", "POOLED")} for j in ("sonnet", "luna1")} if not fail else None
    reps = sorted(i for w, i in sealed["sonnet"] if w == "repeat"); pr = lambda a, b: dict(n=len(a), equal=sum(abs(x-y) < 1e-9 for x, y in zip(a, b)), mean_abs=mean(abs(x-y) for x, y in zip(a, b))); med = luna3.aggregate([{i: sealed[f"luna{k}"].get(("repeat", i)) for i in reps} for k in (1, 2, 3)], [{i: contexts[k]["repeat", i] for i in reps} for k in range(3)], [{i: sent[k]["repeat", i] for i in reps} for k in range(3)], val)
    noise = dict(sonnet=pr([son[i] for i in reps], [val(i, sealed["sonnet"]["repeat", i]) for i in reps]), **{f"luna_pass{k}": pr([val(i, sealed[f"luna{k}"]["main", i]) for i in reps], [val(i, sealed[f"luna{k}"]["repeat", i]) for i in reps]) for k in (1, 2, 3)}, luna_median=pr([agg[i]["official"] for i in reps], [med[i]["official"] for i in reps]))
    res = dict(result="PROVISIONAL_NOT_HUMAN_VALIDATED", protocol="Pre-specified pooled analysis, performed with one protocol deviation at the repeatability gate (PROTOCOL_DEVIATIONS.md D1)", generation_failures=len(fail), clusters=dict(n=len(cl), largest=max(map(len, cl))), pooled=pooled, by_split=split, shared_source_exclusion=dict(excluded={k: len(v) for k, v in shared.items()}, questions=len(keep), reranked=sum(rr[q] for q in keep), result=ex), descriptive=de, luna_reliability=luna3.report(agg, absent, son), repeat_noise=noise)
    byq = dict(sonnet=S, luna={k: v for k, v in LU.items()}, luna_passes={i: agg[i]["gas"] for i in items}, items={f"{a}|{q}": i for (a, q), i in ids.items()}, split=s, branch=br); (out/"FINAL_RESULT.json").open("x").write(json.dumps(res, indent=1)); (out/"GAS_BY_QUESTION.json").open("x").write(json.dumps(byq, indent=1)); (out/"LUNA3_AGGREGATE.json").open("x").write(json.dumps(agg, indent=1)); return res
def main():
    for l in (D.G/"SHA256SUMS_G_JOINT_FREEZE.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert D.sha(D.G/n) == h, n
    Q, s = seals(); ctx, sent = [], []
    for k in (1, 2, 3):
        c, h, p = {}, {}, D.E/f"inbox/luna_pass{k}"; ev = sorted((p/"parsed").glob("*.json")); i = 0
        for f in Q.main+Q.repeat:
            r = D.J(p/"packets"/(f.stem+".receipt.json"))["contexts"]
            for line, cx in zip(f.read_bytes().splitlines(), r, strict=True): x = json.loads(line)["item_id"]; w = "repeat" if f in Q.repeat else "main"; c[w, x] = cx; h[w, x] = D.hashlib.sha256(line).hexdigest(); assert json.loads(ev[i].read_bytes())["item_id"] == x; i += 1
        ctx.append(c); sent.append(h)
    a = [v for c in ctx for v in c.values()]; assert len(a) == len(set(a)), "a session is shared between passes"
    (D.E/"UNBLINDED.json").open("x").write(json.dumps(dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(), seals={k: v[1] for k, v in s.items()}, mapping=D.sha(D.E/"TREATMENT_MAPPING_SEALED.jsonl")), indent=1))
    analyse(D.E, {k: v[0] for k, v in s.items()}, D.L(D.E/"TREATMENT_MAPPING_SEALED.jsonl"), ctx, sent); print("unblinded once, results written")
if __name__ == "__main__": main()
