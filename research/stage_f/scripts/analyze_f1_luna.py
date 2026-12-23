"""F1 analysis with Luna as independent judge. Decision rule, router and statistics are the frozen analyze_fg functions, unchanged; only the second judge folder differs."""
import json, sys
from pathlib import Path
F = Path(__file__).resolve().parents[1]; R = F.parent; sys.path[:0] = [str(F/"scripts")]
import analyze_fg as Z
def main_f1():
    import os; os.chdir(R/"stage_c/evaluation"); import audit_l as Q
    for l in (F/"SHA256SUMS_F1_FREEZE_V3.txt").read_text("utf8").splitlines(): h, n = l.split("  ", 1); assert Q.A.sha(F/n) == h, n
    x = {"sonnet": Q.seal(F/"evaluation/inbox/sonnet", "claude"), "luna": Q.seal(F/"evaluation/inbox/luna/packets", "codex")}; cov = Q.A.read(F/"evaluation/READ_COVERAGE.json")["gaps"]; assert cov == 0
    j = {"G024": Q.A.rows(R/"stage_e/evaluation/j000/G024.j000.jsonl"), "G024R": Q.A.rows(F/"evaluation/j000/G024R.j000.jsonl")}; assert not any(r["generation_failure"] or r.get("citation_valid") is False for v in j.values() for r in v)
    its = {y["item_id"]: y for p in Q.main for y in Q.A.rows(p)}; need = {m["qid"]: len(its[m["item_id"]]["gold_required_claims"]) for m in Q.A.rows(F/"evaluation/TREATMENT_MAPPING_SEALED.jsonl")}; g = Z.scores(F/"evaluation", j, need, None, {k: v[0] for k, v in x.items()}); ids = sorted(g["sonnet"]["G024"]); assert len(ids) == 73 and None not in [z for v in g.values() for w in v.values() for z in w.values()]
    m = {r["qid"]: Z.W.dense_signals(r["chunk_top50"])["margin12"] for r in Q.A.rows(R/"evidence/main/rankings.jsonl")}; li = lambda k, a: [g[k][a][q] for q in ids]; res, route = Z.f1(ids, [m[q] for q in ids], li("sonnet", "G024"), li("sonnet", "G024R"), (li("luna", "G024"), li("luna", "G024R")))
    res["luna"] = res.pop("sol")
    old = json.loads((R/"stage_e/evaluation/GAS_BY_QUESTION.json").read_text("utf8")); res["g024_drift_vs_stage_e"] = {k: Z.paired(li(k, "G024"), [old[f"{k}:G024:stage_e"][q] for q in ids]) for k in ("sonnet",)}
    (F/"evaluation/F1_RESULT.json").open("x").write(json.dumps(dict(result="PROVISIONAL_NOT_HUMAN_VALIDATED", seals={k: v[1] for k, v in x.items()}, **res, routes=route), indent=1)); (F/"evaluation/F1_GAS_BY_QUESTION.json").open("x").write(json.dumps(g, indent=1)); print(json.dumps(res))
if __name__ == "__main__": main_f1()
