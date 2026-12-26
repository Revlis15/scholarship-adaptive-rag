"""SL26-RP1-STAGE-E-SELECTION-V1. Executable Best Fixed rule, frozen before any Stage E generation. Pure functions, no file access."""
ANCHOR = "C00"; ARMS = ("G021", "G023", "G024", "G001", "G002", "G003", "G005")
# Strict total order, simplest first: neural models and indexes needed at query time, then changes to the baseline.
SIMPLICITY = ("G002", "G021", "G024", "G023", "G001", "G005", "G003")

def select(gas, ci_anchor_sonnet, ci_anchor_sol, ci_pair_sonnet, gates, repeat_identical, evidence_tokens):
    """gas: {arm: mean Sonnet GAS}. ci_anchor_*: {arm: (lo, hi)} for arm - C00 re-judged in Stage E. ci_pair_sonnet: {(a, b): (lo, hi)} for a - b.
    gates: {arm: bool}. repeat_identical: {arm: token-identical repeats out of 10}. evidence_tokens: {arm: mean rendered evidence tokens over 73}."""
    passes = [a for a in ARMS if ci_anchor_sonnet[a][0] > 0 and not ci_anchor_sol[a][1] < 0]
    blocked = [a for a in passes if not gates[a]]; ok = [a for a in passes if gates[a]]
    out = dict(eligible=ok, blocked_by_gate=blocked)
    if blocked: return out | dict(selected="UNRESOLVED_OWNER_REVIEW", reason="gate failure on a statistically eligible arm")
    if not ok: return out | dict(selected=ANCHOR, reason="no eligible challenger")
    top = min(ok, key=lambda a: (-round(gas[a], 12), SIMPLICITY.index(a)))
    rivals = [a for a in ok if a != top and not ci_pair_sonnet[top, a][0] > 0]
    if not rivals: return out | dict(selected=top, reason="only eligible arm" if len(ok) == 1 else "highest GAS, CI above every eligible rival")
    pool = [top, *rivals]
    best = min(pool, key=lambda a: (-repeat_identical[a], round(evidence_tokens[a], 6), SIMPLICITY.index(a)))
    return out | dict(selected=best, tie_pool=pool, reason="tie-break: repeatability, evidence tokens, simplicity")

def test():
    z, up = (-.1, .1), (.01, .2); base = lambda v: {a: v for a in ARMS}
    def f(win=(), sol=(), gates=(), pair=(), rep={}, tok={}, gas={}):
        return select(base(.4)|gas, base(z)|{a: up for a in win}, base(z)|{a: (-.2, -.01) for a in sol}, {(a, b): (up if (a, b) in pair else z) for a in ARMS for b in ARMS},
                      base(True)|{a: False for a in gates}, base(9)|rep, base(1500.)|tok)["selected"]
    assert sorted(SIMPLICITY) == sorted(ARMS)
    assert f() == "C00" and f(win=["G001"]) == "G001" and f(win=["G001"], sol=["G001"]) == "C00" and f(win=["G001"], gates=["G001"]) == "UNRESOLVED_OWNER_REVIEW"
    assert f(gates=["G001"]) == "C00"  # a failed gate on an arm that is not eligible changes nothing
    w = ["G001", "G024"]; hi = {"G001": .6}
    assert f(win=w, gas=hi, pair=[("G001", "G024")]) == "G001" and f(win=w, gas=hi) == "G024"  # no separation, all equal -> simpler
    assert f(win=w, gas=hi, rep={"G001": 10}) == "G001" and f(win=w, gas=hi, tok={"G001": 1000.}) == "G001" and f(win=w, gas=hi, rep={"G024": 10}, tok={"G001": 1000.}) == "G024"
    assert f(win=["G001", "G024", "G005"], gas=hi, pair=[("G001", "G024")]) == "G001"  # G024 is beaten by the top arm, so only G005 stays in the tie
    print("selection rule tests ok")
if __name__ == "__main__": test()
