"""Inclusion probability of every item under the real selection procedure (strata, 5/5 split of abstentions, one item per question), by re-running it 20,000 times.
inclusion.py  writes INCLUSION_PROB.json and checks that inverse-probability (Hajek) weights recover known population values. Uses judge scores only."""
import json
from collections import Counter
from pathlib import Path
from statistics import mean
import build_audit as B
H = Path(__file__).resolve().parent; N = 20000
def draws(n, start):
    keep = B.SEED
    try:
        for i in range(n): B.SEED = start+i; yield [(p["config"], p["qid"]) for p in B.pick()]
    finally: B.SEED = keep
def main():
    c = Counter(k for d in draws(N, 10**9) for k in d); pop = [(m["config"], m["qid"]) for m in B.M]; pi = {k: c[k]/N for k in pop}; assert min(pi.values()) > 0 and abs(sum(pi.values())-30) < 1e-9
    son, sol = ({(m["config"], m["qid"]): B.G[f"{j}:{m['config']}:stage_e"][m["qid"]] for m in B.M} for j in ("sonnet", "sol")); f = {"mean difference": lambda k: son[k]-sol[k], "mean absolute difference": lambda k: abs(son[k]-sol[k]), "same score": lambda k: float(son[k] == sol[k])}
    S = list(draws(2000, 2*10**9)); st = {(m["config"], m["qid"]): B.stratum(m) for m in B.M}; W = {t: len(v)/len(pop) for t, v in B.pop.items()}
    for n, g in f.items():
        true = mean(map(g, pop)); hajek = mean(sum(g(k)/pi[k] for k in d)/sum(1/pi[k] for k in d) for d in S); three = mean(sum(W[t]*mean(g(k) for k in d if st[k] == t) for t in W) for d in S); raw = mean(mean(map(g, d)) for d in S)
        print(f"{n}: population {true:.4f} | inverse probability {hajek:.4f} | three-stratum weights {three:.4f} | unweighted {raw:.4f}"); assert abs(hajek-true) < .01
    key = json.loads((H/"KEY_KHONG_MO_TRUOC_KHI_CHAM_XONG.json").read_text("utf8"))["items"]; (H/"INCLUSION_PROB.json").write_text(json.dumps({k["audit_id"]: pi[k["config"], k["qid"]] for k in key}, indent=1), "utf8")
if __name__ == "__main__": main()
