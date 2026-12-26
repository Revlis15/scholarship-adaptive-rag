"""Descriptive F1 extras after unblinding. No decision uses these numbers."""
import json, statistics as st
from pathlib import Path
F = Path(__file__).resolve().parents[1]; E = F/"evaluation"; R = F.parent; L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]; J = lambda p: json.loads(p.read_text("utf8"))
res, g = J(E/"F1_RESULT.json"), J(E/"F1_GAS_BY_QUESTION.json"); ids = sorted(g["sonnet"]["G024"]); T = res["final_threshold"]
m = {r["qid"]: r["chunk_top50"][0]["cosine"]-r["chunk_top50"][1]["cosine"] for r in L(R/"evidence/main/rankings.jsonl")}; fin = {q: m[q] < T for q in ids}; oof = res["routes"]; out = {}
mean = lambda v: round(st.mean(v), 4)
out["final_policy_in_sample"] = {j: mean([g[j]["G024R" if fin[q] else "G024"][q] for q in ids]) for j in g}; out["final_policy_reranks"] = sum(fin.values()); out["oof_and_final_routes_agree"] = sum(fin[q] == oof[q] for q in ids)
mp = L(E/"TREATMENT_MAPPING_SEALED.jsonl"); items = {x["item_id"]: x for p in (E/"packets").glob("*.jsonl") for x in L(p)}; rows = {}
for j, f in (("sonnet", "sonnet"), ("luna", "luna/packets")):
    d = E/"inbox"/f; M = {x["item_id"]: x for p in d.glob("main_*.judgments.jsonl") for x in L(p)}; Rr = {x["item_id"]: x for p in d.glob("repeat_*.judgments.jsonl") for x in L(p)}
    def s(x): i = items[x["item_id"]]; return float(x["abstention"] == "appropriate") if i["gold_expected_behaviour"] == "ABSTAIN" else sum({"correct": 1, "partial": .5}.get(c["status"], 0) for c in x["required_claims"] if c["supported_by_context"])/len(i["gold_required_claims"])
    rep = [(s(M[k]), s(v)) for k, v in Rr.items() if k in M]; out[f"{j}_repeat"] = dict(n=len(rep), equal=sum(a == b for a, b in rep), mean_abs=mean([abs(a-b) for a, b in rep]) if rep else None)
    for a in ("G024", "G024R"):
        xs = [M[y["item_id"]] for y in mp if y["config"] == a]; cl = [c for x in xs for c in x["answer_claims"]]; out[f"{j}_{a}"] = dict(false_abstention=sum(x["abstention"] == "inappropriate" for x in xs), unsupported_claims=sum(c["support"] != "supported" for c in cl), claims=len(cl))
pair = [(g["sonnet"][a][q], g["luna"][a][q]) for a in ("G024", "G024R") for q in ids]; out["judge_agreement"] = dict(n=len(pair), equal=sum(x == y for x, y in pair), mean_abs=mean([abs(x-y) for x, y in pair]))
q = lambda v, p: round(sorted(v)[max(0, -(-len(v)*p//100)-1)], 3); rec = {}
for f in (F/"exec/raw/F-ONLINE").rglob("*.jsonl"):
    for r in L(f):
        if "qid" in r and ("total" in str(r)): rec.setdefault(f.name, []).append(r)
out["latency_files"] = {k: (len(v), str(v[0])[:0]) for k, v in rec.items()}
print(json.dumps(out, indent=1)); (E/"F1_DESCRIPTIVE.json").open("x").write(json.dumps(out, indent=1))
