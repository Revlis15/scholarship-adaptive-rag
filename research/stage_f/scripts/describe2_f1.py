"""Descriptive: judge repeat noise across stages, and latency of the learned routes from the measured per-question times."""
import json, statistics as st
from pathlib import Path
R = Path(__file__).resolve().parents[2]; F = R/"stage_f"; L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]; out = {}
def noise(pk, jd, mainp, repp):
    it = {x["item_id"]: x for p in pk.glob("*.jsonl") for x in L(p)}
    def s(x): i = it[x["item_id"]]; return float(x["abstention"] == "appropriate") if i["gold_expected_behaviour"] == "ABSTAIN" else sum({"correct": 1, "partial": .5}.get(c["status"], 0) for c in x["required_claims"] if c["supported_by_context"])/len(i["gold_required_claims"])
    M = {x["item_id"]: x for p in jd.glob(mainp) for x in L(p)}; P = [(s(M[x["item_id"]]), s(x), it[x["item_id"]]["gold_expected_behaviour"]) for p in jd.glob(repp) for x in L(p) if x["item_id"] in M]
    return dict(n=len(P), equal=sum(a == b for a, b, _ in P), mean_abs=round(st.mean(abs(a-b) for a, b, _ in P), 4), mean_signed=round(st.mean(b-a for a, b, _ in P), 4), changes=[(round(a, 2), round(b, 2), k) for a, b, k in P if a != b]) if P else None
E = F/"evaluation"
for n, d in (("F1 sonnet", E/"inbox/sonnet"), ("F1 luna", E/"inbox/luna/packets")): out[n] = noise(E/"packets", d, "main_*.judgments.jsonl", "repeat_*.judgments.jsonl")
for stg in ("stage_d", "stage_e"):
    e = R/stg/"evaluation"
    for n, d in (("sonnet", e/"inbox/sonnet"), ("sol", e/"inbox/sol/packets")): out[f"{stg} {n}"] = noise(e/"packets", d, "main_*.judgments.jsonl", "repeat_*.judgments.jsonl") if d.is_dir() else str([x.name for x in (e/"inbox").iterdir()])
res = json.loads((E/"F1_RESULT.json").read_text("utf8")); T = res["final_threshold"]; m = {r["qid"]: r["chunk_top50"][0]["cosine"]-r["chunk_top50"][1]["cosine"] for r in L(R/"evidence/main/rankings.jsonl")}
t = {}
for f in (F/"exec/raw/F-ONLINE/items").rglob("*.json"):
    r = json.loads(f.read_text("utf8")); t[r["mode"], r["qid"]] = float(sum(r["seconds"].values()))
ex = next(iter(t.items())); print("example", ex)
if isinstance(ex[1], float):
    ids = list(res["routes"]); pc = lambda v, p: round(sorted(v)[max(0, -(-len(v)*p//100)-1)], 3)
    for n, z in (("G024", dict.fromkeys(ids, False)), ("G024R", dict.fromkeys(ids, True)), ("out_of_fold", res["routes"]), ("final", {q: m[q] < T for q in ids})):
        v = [t["always" if z[q] else "never", q] for q in ids]; out["latency "+n] = dict(n=len(v), reranked=sum(z.values()), p50=round(st.median(v), 3), p95=pc(v, 95), mean=round(st.mean(v), 3))
print(json.dumps(out, indent=1)); 
if isinstance(ex[1], float): (E/"F1_DESCRIPTIVE_2.json").open("x").write(json.dumps(out, indent=1))
