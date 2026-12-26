"""analyze_audit.py test | analyze_audit.py KET_QUA_A.json [KET_QUA_B.json].  Human versus judges and human versus human, by stratum. Opens the key only after the files validate."""
import json, sys
from pathlib import Path
from statistics import mean
H = Path(__file__).resolve().parent; sys.path[:0] = [str(H)]
import build_audit as B
CREDIT = dict(correct=1., partial=.5, missing=0., contradicted=0.); ST = list(CREDIT); PI = json.loads((H/"INCLUSION_PROB.json").read_text("utf8"))
def gas(it, a):
    if it["gold_expected_behaviour"] == "ABSTAIN": return float(a["abstention"] == "appropriate")
    c = it["gold_required_claims"]; return mean(CREDIT[a[f"c{x['index']}_status"]] if a[f"c{x['index']}_ctx"] == "yes" else 0. for x in c)
def human(j): return {f"c{c['index']}_status": c["status"] for c in j["required_claims"]} | {f"c{c['index']}_ctx": "yes" if c["supported_by_context"] else "no" for c in j["required_claims"]} | dict(abstention=j["abstention"])
def kappa(p):
    if not p: return None
    n = len(p); k = sorted({x for q in p for x in q}); o = sum(a == b for a, b in p)/n; e = sum((sum(a == c for a, _ in p)/n)*(sum(b == c for _, b in p)/n) for c in k); return dict(n=n, agreement=o, kappa=None if e == 1 else (o-e)/(1-e))
def validate(d, key):
    assert d["complete"] and set(d["answers"]) == {k["audit_id"] for k in key}, "phiếu chưa đủ 30 câu"
    for k in key:
        a, it = d["answers"][k["audit_id"]], B.I[k["item_id"]]
        for c in it["gold_required_claims"]: assert a[f"c{c['index']}_status"] in ST and a[f"c{c['index']}_ctx"] in ("yes", "no"), k["audit_id"]
        assert a["abstention"] in ("not_abstained", "appropriate", "inappropriate") and a["grounding"] in ("all", "some", "contradicted", "none") and a["citation"] in ("all", "some", "wrong", "none") and a["gold_ok"] in ("yes", "no"), k["audit_id"]
def compare(x, y, key):
    """x, y = {audit_id: answers}. Item scores plus claim-level agreement; the overall value uses inverse-probability weights for the 146-item population."""
    def part(ks):
        g = [(gas(B.I[k["item_id"]], x[k["audit_id"]]), gas(B.I[k["item_id"]], y[k["audit_id"]])) for k in ks]; cl = [(x[k["audit_id"]][f], y[k["audit_id"]][f]) for k in ks for c in B.I[k["item_id"]]["gold_required_claims"] for f in [f"c{c['index']}_status"]]
        cx = [(x[k["audit_id"]][f], y[k["audit_id"]][f]) for k in ks for c in B.I[k["item_id"]]["gold_required_claims"] for f in [f"c{c['index']}_ctx"]]
        return dict(items=len(ks), mean_x=mean(a for a, _ in g), mean_y=mean(b for _, b in g), mean_difference=mean(a-b for a, b in g), mean_absolute_difference=mean(abs(a-b) for a, b in g), same_score=mean(a == b for a, b in g), claim_status=kappa(cl), claim_in_context=kappa(cx), abstention=kappa([(x[k["audit_id"]]["abstention"], y[k["audit_id"]]["abstention"]) for k in ks]))
    s = {t: part([k for k in key if k["stratum"] == t]) for t in B.pop}; w = [1/PI[k["audit_id"]] for k in key]; g = [(gas(B.I[k["item_id"]], x[k["audit_id"]]), gas(B.I[k["item_id"]], y[k["audit_id"]])) for k in key]; W = sum(w)
    hj = lambda f: sum(v*f(a, b) for v, (a, b) in zip(w, g))/W
    return dict(by_stratum=s, all_30_unweighted=part(key), population_weighted=dict(method="Hajek, inverse simulated inclusion probability", effective_n=W*W/sum(v*v for v in w), mean_difference=hj(lambda a, b: a-b), mean_absolute_difference=hj(lambda a, b: abs(a-b)), same_score=hj(lambda a, b: a == b)))
def analyze(files, key):
    for d in files: validate(d, key)
    r = {d["rater"]: d["answers"] for d in files} | {k: {x["audit_id"]: human(B.J[k][x["item_id"]]) for x in key} for k in B.J}; n = list(r)
    out = {f"{a} vs {b}": compare(r[a], r[b], key) for i, a in enumerate(n) for b in n[i+1:]}; ans = [d["answers"] for d in files]
    return dict(pairs=out, gold_questioned=[k["audit_id"] for k in key if any(a[k["audit_id"]]["gold_ok"] == "no" for a in ans)], grounding={d["rater"]: {v: sum(a["grounding"] == v for a in d["answers"].values()) for v in ("all", "some", "contradicted", "none")} for d in files})
def test():
    key = json.loads((H/"KEY_KHONG_MO_TRUOC_KHI_CHAM_XONG.json").read_text("utf8"))["items"]; assert len(key) == 30
    for k in key: q, c = k["qid"], k["config"]; assert all(abs(gas(B.I[k["item_id"]], human(B.J[j][k["item_id"]]))-B.G[f"{j}:{c}:stage_e"][q]) < 1e-12 for j in B.J)  # the human formula reproduces the frozen GAS
    fake = dict(rater="A", complete=True, answers={k["audit_id"]: human(B.J["sonnet"][k["item_id"]]) | dict(grounding="all", citation="all", gold_ok="yes") for k in key}); r = analyze([fake], key)["pairs"]
    assert r["A vs sonnet"]["all_30_unweighted"]["same_score"] == 1 and r["A vs sonnet"]["all_30_unweighted"]["claim_status"]["kappa"] == 1 and r["A vs sol"]["by_stratum"]["agreement"]["same_score"] == 1 > r["A vs sol"]["by_stratum"]["disagreement"]["same_score"]
    try: validate(dict(fake, complete=False), key); raise SystemExit("must fail")
    except AssertionError: pass
    for r in "AB":
        t = (H/f"PHIEU_CHAM_{r}.html").read_text("utf8"); assert not any(k["item_id"] in t or k["qid"] in t for k in key) and not any(s in t.lower() for s in ("sonnet", "g024", "disagreement", "stage_e")) and all(k["audit_id"] in t for k in key)
    print("audit tests ok")
if __name__ == "__main__":
    if sys.argv[1:] == ["test"]: test()
    else: k = json.loads((H/"KEY_KHONG_MO_TRUOC_KHI_CHAM_XONG.json").read_text("utf8"))["items"]; r = analyze([json.loads(Path(p).read_text("utf8")) for p in sys.argv[1:]], k); (H/"AUDIT_RESULT.json").open("x").write(json.dumps(r, indent=1)); print(json.dumps(r["pairs"], indent=1))
