"""30 blinded items for human raters. Builds two offline forms (rater A and B, different order) and a separate key. Local only: never commit, publish or upload."""
import hashlib, json, random, sys
from collections import Counter
from pathlib import Path
H = Path(__file__).resolve().parent; R = H.parents[1]; E = R/"stage_e/evaluation"; SEED = 20261226
L = lambda p: [json.loads(x) for x in p.read_text("utf8").split("\n") if x.strip()]
M = [m for m in L(E/"TREATMENT_MAPPING_SEALED.jsonl") if m["config"] in ("C00", "G024")]; I = {x["item_id"]: x for p in (E/"packets").glob("main_*.jsonl") for x in L(p)}; G = json.loads((E/"GAS_BY_QUESTION.json").read_text("utf8"))
J = {k: {y["item_id"]: y for p in (E/"inbox"/f).glob("main_*.judgments.jsonl") for y in L(p)} for k, f in (("sonnet", "sonnet"), ("sol", "sol/packets"))}
def stratum(m):
    i, q, c = m["item_id"], m["qid"], m["config"]
    if I[i]["answer"]["insufficient"]: return "abstention"
    st = [sorted((x["index"], x["status"]) for x in J[k][i]["required_claims"]) for k in J]
    return "agreement" if st[0] == st[1] and G[f"sonnet:{c}:stage_e"][q] == G[f"sol:{c}:stage_e"][q] else "disagreement"
pop = {}
for m in M: pop.setdefault(stratum(m), []).append(m)
def pick():
    rng = random.Random(SEED); used, out = set(), []
    def take(xs, n, s):
        xs = sorted(xs, key=lambda m: (m["qid"], m["config"])); rng.shuffle(xs); k = 0
        for m in xs:
            if k < n and m["qid"] not in used: used.add(m["qid"]); out.append(dict(m, stratum=s)); k += 1
        assert k == n, (s, k)
    ab = lambda m: I[m["item_id"]]["gold_expected_behaviour"] == "ABSTAIN"
    take([m for m in pop["abstention"] if ab(m)], 5, "abstention"); take([m for m in pop["abstention"] if not ab(m)], 5, "abstention"); take(pop["disagreement"], 10, "disagreement"); take(pop["agreement"], 10, "agreement"); return out
def main():
    P = pick(); assert len({p["qid"] for p in P}) == 30; rng = random.Random(SEED+1); T = (H/"form_template.html").read_text("utf8"); key = []
    for p in P: key.append(dict(audit_id="HA-"+"".join(rng.choice("0123456789abcdef") for _ in range(6)), **p))
    for r in "AB":
        o = key[:]; random.Random(f"{SEED}{r}").shuffle(o); its = [dict(audit_id=k["audit_id"], **{f: I[k["item_id"]][f] for f in ("question", "passages", "gold_expected_behaviour", "gold_required_claims", "answer")}) for k in o]; d = json.dumps(its, ensure_ascii=False).replace("</", "<\\/")
        (H/f"PHIEU_CHAM_{r}.html").write_text(T.replace("__RATER__", r).replace("__ITEMS__", d), "utf8")
    (H/"KEY_KHONG_MO_TRUOC_KHI_CHAM_XONG.json").write_text(json.dumps(dict(seed=SEED, population={k: len(v) for k, v in pop.items()}, items=key), indent=1), "utf8"); print({k: len(v) for k, v in pop.items()}, Counter(p["stratum"] for p in P), Counter(p["config"] for p in P), Counter(I[p["item_id"]]["gold_expected_behaviour"] for p in P), "claims", sum(len(I[p["item_id"]]["gold_required_claims"]) for p in P))
if __name__ == "__main__": main()
