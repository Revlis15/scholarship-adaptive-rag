"""Technical gates T1-T5 of VALIDATION_PROTOCOL_V3. No label, Gold, QREL or GAS is read. Prints counts only. check_g.py dev | check_g.py validation"""
import json, os, sys
from collections import Counter
from pathlib import Path
X = Path(__file__).resolve().parent; G = X.parent; sys.path[:0] = [str(X), str(G.parent/"stage_c/execution/scripts"), str(G.parent/"scripts")]
import build_g as B, pipeline as P, stage_g_gen as s
import stage_c_j000 as J0
v, g, J, L, sha = B.v3, B.v3.g, B.J, B.L, B.sha
def routes(rec, T, hashes=None):
    """T4 and T5 on online records. Returns the problems."""
    bad = []
    for r in rec:
        d, k = r["dense_top50"], r["decision"]; m = d[0]["cosine"]-d[1]["cosine"]; go = {"never": False, "always": True, "adaptive": m < T}[r["mode"]]
        if len(d) != 50 or [x["cosine"] for x in d] != sorted((x["cosine"] for x in d), reverse=True) or k["value"] != m or k["threshold"] != T or k["rerank"] != (m < T) or r["reranked"] != go or r["branch"] != ("G024R" if go else "G024"): bad.append(("T4", r["qid"], r["mode"]))
        src = [x["chunk_id"] for x in (r["rerank30"] if go else d)][:5]
        if r["shown"] != src[:len(r["shown"])] or (go and (len(r["rerank30"]) != 30 or {x["chunk_id"] for x in r["rerank30"]} != {x["chunk_id"] for x in d[:30]})): bad.append(("T4", r["qid"], "order"))
        if r["evidence_tokens"] > P.BUDGET or r["prompt_tokens"]+P.OUT > P.WINDOW or P.sha(r["prompt"]) != r["prompt_sha256"]: bad.append(("T5", r["qid"], r["mode"]))
    by = {(r["qid"], r["mode"]): r for r in rec}
    for (q, m), r in by.items():
        if m == "adaptive" and (q, "always") in by and r["prompt_sha256"] != by[q, "always" if r["reranked"] else "never"]["prompt_sha256"]: bad.append(("T4", q, "branch prompt"))
    return bad
def staged(folder, cfg, cfg_sha):
    """Every model and input byte the VM used, by hash and generation."""
    st = J(next(folder.glob("staging*"))); f = st["files"]; return all(f[k+"/"+n]["ok"] and all(f[k+"/"+n][t] == p[t] for t in ("sha256", "generation")) for k in ("model_files", "inputs") for n, p in cfg[k].items())
def arm(base, cf, items_bytes, pin, want, version, reps=10):
    """Verifies one generation configuration end to end. want = {item_key: prompt_sha256}. Returns (records by key, summary)."""
    os.environ["IMAGE_REF"] = v.IMAGE; g.VERSION = version; cfg = J(cf); items = {i["item_key"]: i for i in v.check_inputs(items_bytes, pin["sha256"], pin["n"])}; r, = [r for p in (base/"receipts").glob("run_receipt.*.json") if (r := J(p))["status"] == "COMPLETED"]; st = r["steps"]["staging"]
    assert r["version"] == version and r["config_sha256"] == sha(cf) and r["environment"]["image_ref"] == v.IMAGE and r["steps"]["eq2_token_counts"]["status"] == "PASS"
    for k in ("model_files", "inputs"):
        for n, p in cfg[k].items(): f = st["files"][k+"/"+n]; assert f["ok"] and all(p[t] == f[t] for t in ("generation", "sha256"))
    fp = g.fingerprint(cfg, sha(cf), st); assert r["run_fingerprint"] == fp; out = base/"final"/r["attempt"]; assert all(sha(out/k) == m["sha256"] for k, m in r["outputs"].items())
    hs = {x["item_key"]: g.sha_bytes(x["prompt"].encode()) for x in L(out/"rendered_prompts.jsonl")}; assert list(hs) == list(items) and hs == want; ph = {}
    for phase, n in (("main", pin["n"]), ("repeat", reps)):
        keys = list(items)[:n]; rec = L(out/phase/"generations.jsonl"); assert [x["item_key"] for x in rec] == keys and sorted(p.stem for p in (base/phase/"items").glob("*.json")) == sorted(keys)
        for x in rec:
            q = x["item_key"]; ck = J(base/phase/"items"/(q+".json")); assert ck == g.Store.seal(ck); assert len(ck.pop("prompt_token_ids")) == x["prompt_tokens"] and ck == x and x["run_fingerprint"] == fp and x["prompt_sha256"] == hs[q] and x["prompt_tokens"]+P.OUT <= P.WINDOW and all(x[t] == z for t, z in v.extra(items[q], cfg, x["raw_text"]).items() if t != "retry_history")
        ph[phase] = rec
    S = r["steps"]; same = sum(a["output_token_ids"] == b["output_token_ids"] for a, b in zip(ph["main"], ph["repeat"]))
    return {x["item_key"]: x for x in ph["main"]}, dict(n=pin["n"], repeats=reps, repeat_token_identical=same, finish=dict(Counter(x["finish_reason"] for x in ph["main"])), output_tokens=sum(x["output_tokens"] for x in ph["main"]), prompt_tokens=sum(x["prompt_tokens"] for x in ph["main"]), max_prompt_tokens=max(x["prompt_tokens"] for x in ph["main"]), main_s=S["pass_main"]["seconds_this_attempt"], repeat_s=S["pass_repeat"]["seconds_this_attempt"], load_s=S["model_load"]["seconds"], fingerprint=fp)
def fmt(answers, bundles):
    """T2: frozen J000 format check, called without Gold or QREL. bundles = {(arm, qid): row}."""
    c, bad = Counter(), 0
    for k, x in answers.items():
        r = J0.score_item(bundles[k], x["answer_text"]); c[r["format"]] += 1; bad += r.get("citation_valid") is False
    return dict(format=dict(c), invalid_citations=bad)
def dev():
    """Final policy with real models on Dev: parity with the F1 evidence, final threshold, T4/T5."""
    cf = X/"configs_dev/G-DEV-POLICY.json"; cfg = J(cf); base = X/"raw/G-DEV-POLICY"; rec = [J(p) for p in (base/"items").rglob("*.json")]; rc = J(next(base.glob("receipt.COMPLETE*"))); f = B.dev_parity(); T = B.T
    f1 = {r["qid"]: r for p in (G.parent/"stage_f/exec/raw/F-ONLINE/items").glob("*/*.json") for r in [J(p)] if r["mode"] == "never"}; f1r = {r["qid"]: r for p in (G.parent/"stage_f/exec/raw/F-ONLINE/items/always").glob("*.json") for r in [J(p)]}
    import adapters as A; bad = A.parity(rec, f)+routes(rec, T); same = sum(r["prompt_sha256"] == (f1r if r["reranked"] else f1)[r["qid"]]["prompt_sha256"] for r in rec)
    ok = len(rec) == 73 == len({r["qid"] for r in rec}) and not bad and rc["parity_checked"] and not rc["parity_problems"] and same == 73 and staged(X/"raw/vm_dev/runs/G-DEV-POLICY", cfg, None) and sum(r["reranked"] for r in rec) == 15
    o = dict(status="PASS" if ok else "FAIL", questions=len(rec), reranked=sum(r["reranked"] for r in rec), threshold=T, problems=bad, prompts_equal_f1_real_model_run=same, detail=rc["parity"], latency_adaptive=rc["latency"]["adaptive"], fingerprint=rc["fingerprint"], versions=rc["versions"]); (G/"DEV_POLICY_PARITY.json").open("x").write(json.dumps(o, indent=1)); print(json.dumps(o, indent=1)); assert ok
def validation():
    D = G/"test"; T = B.T; cfg = J(X/"configs_v_online/G-T-ONLINE.json"); rec = [J(p) for p in (X/"raw/G-T-ONLINE/items").rglob("*.json")]; rc = J(next((X/"raw/G-T-ONLINE").glob("receipt.COMPLETE*"))); qs = [x["qid"] for x in L(B.U/"stagec-stage-g-t900-queries-v1.jsonl")]
    assert len(rec) == 108 and {(r["qid"], r["mode"]) for r in rec} == {(q, m) for q in qs for m in P.MODES} and cfg["thresholds"]["global"] == T; bad = routes(rec, T); pins = J(X/"items_g.json"); use = {(a, q): k for a, q, k in J(D/"USE.json")}; bd = {(a, r["qid"]): r for a in ("C00", "G024", "G024R", "ADAPTIVE") for r in L(D/f"{a}.bundle.jsonl")}
    want = {k: bd[x]["prompt_sha256"] for x, k in use.items()}; gen, S = {}, {}
    for cid in B.BASE:
        data = (B.U/f"stagec-stage-g-t900-{cid[4:].lower()}-items-v1.jsonl").read_bytes(); ks = [json.loads(l)["item_key"] for l in data.splitlines()]; out, S[cid] = arm(X/"raw"/cid, X/f"configs_v_gen/{cid}.json", data, pins[cid], {k: want[k] for k in ks}, s.version()); gen |= out
    comp = {x: gen[k] for x, k in use.items()}; assert all(comp[x]["prompt_sha256"] == bd[x]["prompt_sha256"] for x in use); arms = {a: {q: comp[a, q] for q in qs} for a in ("C00", "G024", "G024R", "ADAPTIVE")}; F2 = {a: fmt({(a, q): z for q, z in w.items()}, bd) for a, w in arms.items()}
    adaptive = {r["qid"]: r for r in rec if r["mode"] == "adaptive"}; assert all(use["ADAPTIVE", q] == use["G024R" if adaptive[q]["reranked"] else "G024", q] for q in qs)
    t = dict(T1_complete=all(len(w) == 36 for w in arms.values()), T1_repeat_9_of_10={k: x["repeat_token_identical"] >= 9 for k, x in S.items()}, T2=all(f["format"].get("INVALID", 0) == 0 and f["invalid_citations"] == 0 for f in F2.values()), T3=staged(X/"raw/vm_v_online/runs/G-T-ONLINE", cfg, None), T4=not [b for b in bad if b[0] == "T4"], T5=not [b for b in bad if b[0] == "T5"])
    lat = {m: rc["latency"][m] for m in P.MODES}; k = sum(r["reranked"] for r in adaptive.values()); o = dict(gates=t, mandatory_passed=all(x for n, x in t.items() if n != "T1_repeat_9_of_10"), repeat_gate_nonblocking=t["T1_repeat_9_of_10"], problems=len(bad), rerank=dict(n=k, share=k/36), generation=S, format=F2, unique_generations=len(gen), answers=len(use), changed_prompt_g024_vs_g024r=sum(want[use["G024", q]] != want[use["G024R", q]] for q in qs), latency=lat, online_fingerprint=rc["fingerprint"], versions=rc["versions"])
    for a, w in arms.items(): (D/f"{a}.generations.jsonl").write_text("".join(json.dumps(w[q], ensure_ascii=False, sort_keys=True)+"\n" for q in qs), "utf8", newline="\n")
    (D/"TEST_TECHNICAL_RESULT.json").open("x").write(json.dumps(o, indent=1)); print(json.dumps(o, indent=1))
if __name__ == "__main__": dict(dev=dev, validation=validation)[sys.argv[1]]()
