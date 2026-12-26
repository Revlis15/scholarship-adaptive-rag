"""test_adaptive.py            synthetic tests
test_adaptive.py dev        parity with frozen Dev evidence (vectors, rankings, prompts); no generation, no judgment, no score read
test_adaptive.py write      dev + write the G024R contexts"""
import json, sys, tempfile, types
from pathlib import Path
H = Path(__file__).resolve().parent; F = H.parent; R = F.parent; sys.path[:0] = [str(H), str(F/"scripts")]
import adapters as A, pipeline as P, router as W
import numpy as np
def raises(code, f):
    try: f()
    except P.Stop as e: assert str(e) == code, e; return
    raise AssertionError(code)
def world(n=60, dim=8, seed=1):
    r = np.random.default_rng(seed); ids = [f"c{i:03}" for i in range(n)]; idx = P.ExactIndex(ids, r.normal(size=(n, dim)), {i: "d"+i[1:3] for i in ids}); texts = {i: "đoạn "+i for i in ids}
    vec = {f"q{i}": r.normal(size=dim) for i in range(12)}; calls = []
    def score(q, ps): calls.append(q); return [float(int(p[-3:])) for p in ps]
    render = lambda q, ps: q+"|"+"".join(f"[{p['label']}]{p['text']}" for p in ps); return ids, idx, texts, vec, score, calls, P.Packer("<h>", "<t>", render, len)
def synthetic():
    ids, idx, texts, vec, score, calls, pack = world(); qs = [(q, q) for q in vec]
    m = {q: (lambda d: d[0]["cosine"]-d[1]["cosine"])(idx.search(vec[q])) for q in vec}; t = sorted(m.values())[4]; pipe = P.Pipeline(vec.__getitem__, idx, texts, score, P.Policy(t), pack)
    with tempfile.TemporaryDirectory() as d:
        j = P.Journal(d, "fp1"); rec, ok = P.run(pipe, qs, P.MODES, j); assert ok and len(rec) == 36; by = {(r["qid"], r["mode"]): r for r in rec}
        for q in vec:
            a = by[q, "adaptive"]; assert a["reranked"] == (m[q] < t) and a["prompt"] == by[q, "always" if a["reranked"] else "never"]["prompt"] and (a["seconds"]["rerank"] > 0) == a["reranked"]
            top = by[q, "always"]["shown"]; c30 = [x["chunk_id"] for x in a["dense_top50"][:30]]; assert top == sorted(c30, reverse=True)[:5] and by[q, "never"]["shown"] == c30[:5]
        assert sum(by[q, "adaptive"]["reranked"] for q in vec) == 4; pr, use = P.generation_plan(rec); assert len(pr) == len({r["prompt_sha256"] for r in rec if r["mode"] != "adaptive"}) <= 24 and len(use) == 36
        n = len(calls); P.run(pipe, qs, P.MODES, j); assert len(calls) == n  # full resume does no work
        f = j.path("q1", "always"); f.write_text(f.read_text("utf8").replace("q1", "qX", 1), "utf8"); P.run(pipe, qs, P.MODES, j); assert len(calls) == n+8 and list(Path(d).glob("q1.always.bad*"))  # damaged record is kept aside and redone
        raises("FOREIGN_CHECKPOINT", lambda: P.run(pipe, qs, P.MODES, P.Journal(d, "fp2")))
    with tempfile.TemporaryDirectory() as d:
        clock = iter(range(100)); rec, ok = P.run(pipe, qs, ("adaptive",), P.Journal(d, "x"), deadline=5, now=lambda: next(clock)); assert not ok and len(rec) == 5
        rec, ok = P.run(pipe, qs, ("adaptive",), P.Journal(d, "x")); assert ok and len(rec) == 12  # interruption, then exact resume
    bad = lambda **k: P.Pipeline(**(dict(embed=vec.__getitem__, index=idx, texts=texts, score=score, policy=P.Policy(9.), packer=pack) | k)); go = lambda p: p.prepare("q0", "q0")
    raises("RERANK_SCORES", lambda: go(bad(score=lambda q, x: [float("nan")]*len(x)))); raises("RERANK_SCORES", lambda: go(bad(score=lambda q, x: [1.]))); raises("QUERY_VECTOR_INVALID", lambda: go(bad(embed=lambda q: [0.]*8)))
    raises("QUERY_VECTOR_INVALID", lambda: go(bad(embed=lambda q: [1.]*7))); raises("NO_PASSAGE_FITS", lambda: go(bad(texts={i: "x"*5000+i for i in ids}))); raises("MODE", lambda: pipe.prepare("q0", "q0", "other")); raises("POLICY_INVALID", lambda: P.Policy(float("nan")))
    assert not P.Policy(.1)([dict(cosine=.6), dict(cosine=.5-1e-12)])["rerank"] and not any(P.Policy(float("-inf"))(idx.search(vec[q]))["rerank"] for q in vec)
    two = P.ExactIndex(["b", "a"], [[1, 0], [1, 0]], dict(a="d", b="d")); assert [x["chunk_id"] for x in two.search([1, 0])] == ["a", "b"]  # tie by chunk_id
    big = P.Packer("", "", pack.render, len)("q", idx.search(vec["q0"]), {i: "y"*1500 for i in ids}); assert len(big["passages"]) == 2 and big["evidence_tokens"] <= P.BUDGET  # prefix, never a cut passage
    print("adaptive synthetic tests ok")
def dev(write=False):
    src = (R/"stage_e/scripts/build_contexts_e.py").read_text("utf8"); e = types.ModuleType("bce"); e.__file__ = str(R/"stage_e/scripts/build_contexts_e.py"); exec(compile(src, e.__file__, "exec"), e.__dict__); b, GP = e.b, e.GP
    pin = {n: h for h, n in (l.split("  ", 1) for l in (R/"stage_e/STAGE_E_RESEARCH_FREEZE.sha256").read_text("utf8").splitlines())}
    V = R.parent/"gcp_stage_a_20261209/evidence/b2_official/runs/E004M"; cp = b.PIN["e004m"][0]; idx, texts = A.load_index(cp, V/"chunk_vectors.jsonl", {cp.name: b.PIN["e004m"][1], "chunk_vectors.jsonl": P.sha((V/"chunk_vectors.jsonl").read_bytes())})
    qv = {r["qid"]: r["embedding"] for r in A.rows(V/"query_vectors.jsonl")}; dense = {r["qid"]: r["chunk_top50"] for r in A.rows(b.RANK["C00"])}; r30 = {r["qid"]: r["rerank"] for r in A.rows(b.RANK["C01"])}; bund = A.rows(R/"stage_e/contexts/G024.bundle.jsonl"); assert P.sha((R/"stage_e/contexts/G024.bundle.jsonl").read_bytes()) == pin["contexts/G024.bundle.jsonl"]
    quest = [(x["qid"], x["question"]) for x in bund]; back = {t: q for q, t in quest}; assert len(back) == 73
    tok = b.Tokenizer.from_file(str(b.PIN["tokenizer"][0])); n = lambda s: len(tok.encode(s, add_special_tokens=False).ids)
    p0 = next((R/"stage_c/execution_cpu/full/raw/G010B/final").rglob("rendered_prompts.jsonl")); it = b.rows(b.PIN["c00_items"][0].read_bytes()); full = {x["item_key"]: x["prompt"] for x in A.rows(p0)}; head, tail = full[it[0]["item_key"]].split(it[0]["user"])
    x, y = e.SWAP["G024"]; h24 = head.replace(GP.SYSTEM_PROMPT, GP.SYSTEM_PROMPT.replace(x, y))
    sc = {q: {c["chunk_id"]: c["rerank_score"] for c in v["chunk_top50"] if "rerank_score" in c} for q, v in r30.items()}; inv = {q: {} for q in sc}
    for q in sc:
        for c in dense[q][:30]: inv[q].setdefault(texts[c["chunk_id"]], []).append(sc[q][c["chunk_id"]])
    def score(q, ps): return [inv[back[q]][t][0] for t in ps]
    F0 = json.loads((F/"evaluation/F0_RESULT.json").read_text("utf8")); th = F0["primary"]["thresholds"]; pack = {"C00": P.Packer(head, tail, GP.render_user, n), "G024": P.Packer(h24, tail, GP.render_user, n)}
    want = {"C00": {r["qid"]: r["prompt_sha256"] for r in A.rows(R/"stage_d/contexts/C00.packing.jsonl")}, "C01": {r["qid"]: r["prompt_sha256"] for r in A.rows(R/"stage_d/contexts/C01.packing.jsonl")}, "G024": {r["qid"]: r["prompt_sha256"] for r in A.rows(R/"stage_e/contexts/G024.packing.jsonl")}}
    worst, order, items, stats, bundle, keep = 0., 0, [], [], [], {}
    for q, t in quest:
        mk = lambda a: P.Pipeline(lambda s: qv[back[s]], idx, texts, score, P.Policy(th[str(F0["folds"][q])]), pack[a]); r = {(a, m): mk(a).prepare(q, t, m) for a in pack for m in P.MODES}; d = r["G024", "adaptive"]; keep |= {(q, m): r["G024", m] for m in P.MODES}
        worst = max(worst, *(abs(u["cosine"]-w["cosine"]) for u, w in zip(d["dense_top50"], dense[q]))); order += [u["chunk_id"] for u in d["dense_top50"]] == [w["chunk_id"] for w in dense[q]]
        assert r["C00", "never"]["prompt_sha256"] == want["C00"][q] and r["C00", "always"]["prompt_sha256"] == want["C01"][q] and r["G024", "never"]["prompt_sha256"] == want["G024"][q], q
        assert d["reranked"] == bool(F0["routes_primary"][q]) and d["prompt"] == r["G024", "always" if d["reranked"] else "never"]["prompt"], q
        z = r["G024", "always"]; user = GP.render_user(t, z["passages"]); same = z["prompt_sha256"] == want["G024"][q]; ctx = P.sha(json.dumps([[p["label"], p["chunk_id"], P.sha(p["text"])] for p in z["passages"]], separators=(",", ":")))
        stats.append(dict(qid=q, evidence_tokens=z["evidence_tokens"], prompt_tokens=z["prompt_tokens"], passages=len(z["passages"]), prompt_sha256=z["prompt_sha256"], reuse_g024=same)); bundle.append(dict(qid=q, question=t, context_config="G024 + R30 rerank top-5", k=len(z["passages"]), passages=z["passages"], context_sha256=ctx, prompt_version=f"{GP.VERSION}-g024"))
        if not same: items.append(dict(context_sha256=ctx, item_key=q, system=GP.SYSTEM_PROMPT.replace(x, y), user=user, user_message_sha256=GP.sha256_text(user)))
    import items_from_online as IO
    assert len(keep) == 73*3
    arms = ("C00", "G024", "ADAPTIVE", "G024R"); it, use, bd = IO.items(keep, quest, dict(C00=(head, tail), G024=(h24, tail)), e.SWAP["G024"], arms); hs = {a: {x["qid"]: x["prompt_sha256"] for x in bd[a]} for a in arms}
    assert hs["C00"] == want["C00"] and hs["G024"] == want["G024"] and hs["G024R"] == {s["qid"]: s["prompt_sha256"] for s in stats} and all(hs["ADAPTIVE"][q] == hs["G024R" if F0["routes_primary"][q] else "G024"][q] for q, _ in quest) and len(it) == 219 and len(use) == 292
    old = {x["item_key"]: x for x in A.rows(R/"stage_e/contexts/G024.items.jsonl")}; assert all((lambda x: x["system"] == old[q]["system"] and x["user"] == old[q]["user"] and x["context_sha256"] == old[q]["context_sha256"])(next(z for z in it if z["item_key"] == use["G024", q])) for q, _ in quest[:10])
    print("online-to-items ok: 4 arms, 292 answers need", len(it), "generations")
    print("dev parity ok: 73/73 C00, C01 and G024 prompts and 73/73 F0 routes reproduced; dense order identical", order, "max |cosine diff|", worst); print("G024R new prompts", len(items), "identical to G024", 73-len(items), "mean evidence", round(sum(s["evidence_tokens"] for s in stats)/73, 1), "max prompt", max(s["prompt_tokens"] for s in stats))
    dump = lambda v: "".join(json.dumps(k, ensure_ascii=False, sort_keys=True)+"\n" for k in v).encode()
    if write:
        for k, v in (("items", items), ("bundle", bundle), ("packing", stats)): (H/f"contexts/G024R.{k}.jsonl").open("xb").write(dump(v))
    for k, v in (("items", items), ("bundle", bundle), ("packing", stats)):
        if (H/f"contexts/G024R.{k}.jsonl").exists(): assert (H/f"contexts/G024R.{k}.jsonl").read_bytes() == dump(v)
if __name__ == "__main__":
    synthetic()
    if sys.argv[1:]: dev(sys.argv[1] == "write")
