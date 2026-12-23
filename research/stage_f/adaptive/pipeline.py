"""SL26-RP1-ADAPTIVE-PIPELINE-V1. Research prototype, not part of ScholarLens Public Beta.
question -> embed -> exact dense top-50 -> signal -> route -> (R30 rerank | dense order) -> pack -> prompt -> generate.
Embedder, scorer and generator are injected, so the same code runs with fakes, with frozen Dev evidence and with real models.
No label, Gold, QREL or score is an input. Any technical failure stops the question; there is no silent fallback to another route."""
import hashlib, json, math, os, time
from pathlib import Path
import numpy as np
sha = lambda b: hashlib.sha256(b if isinstance(b, bytes) else b.encode("utf8")).hexdigest()
canon = lambda o: json.dumps(o, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
TOP, DEPTH, SHOWN, BUDGET, WINDOW, OUT = 50, 30, 5, 4096, 8192, 512
MODES = ("never", "always", "adaptive")

class Stop(Exception): pass

class ExactIndex:
    """Exact cosine search over the frozen E004M vectors; ties by chunk_id, as in the frozen SQL."""
    def __init__(self, ids, vectors, docs):
        self.ids = list(ids); v = np.asarray(vectors, np.float64); n = np.linalg.norm(v, axis=1)
        if len(set(self.ids)) != len(self.ids) or v.shape[0] != len(self.ids) or not np.isfinite(v).all() or (n == 0).any(): raise Stop("INDEX_INVALID")
        self.v, self.docs = v/n[:, None], docs
    def search(self, q, k=TOP):
        q = np.asarray(q, np.float64); n = np.linalg.norm(q)
        if q.shape != (self.v.shape[1],) or not np.isfinite(q).all() or n == 0: raise Stop("QUERY_VECTOR_INVALID")
        s = self.v @ (q/n); o = sorted(range(len(s)), key=lambda i: (-s[i], self.ids[i]))[:k]
        return [dict(chunk_id=self.ids[i], document_id=self.docs[self.ids[i]], cosine=float(s[i])) for i in o]

class Policy:
    """Frozen routing rule: rerank when cosine(rank 1) - cosine(rank 2) is strictly below the threshold."""
    def __init__(self, threshold, signal="margin12"):
        if signal != "margin12" or math.isnan(threshold): raise Stop("POLICY_INVALID")
        self.threshold, self.signal = float(threshold), signal
    def __call__(self, dense):
        v = dense[0]["cosine"]-dense[1]["cosine"]; return dict(signal=self.signal, value=v, threshold=self.threshold, rerank=v < self.threshold)

def rerank(question, dense, texts, score, batch=4):
    """R30: the first 30 dense candidates by raw score, ties by dense rank. Same rule as the frozen B-R2 treatment."""
    c = dense[:DEPTH]; got = []
    if len(c) != DEPTH: raise Stop("RERANK_CANDIDATES")
    for i in range(0, DEPTH, batch): got += list(score(question, [texts[x["chunk_id"]] for x in c[i:i+batch]]))
    if len(got) != DEPTH or not all(math.isfinite(x) for x in got): raise Stop("RERANK_SCORES")
    return [dict(c[i], rerank_score=float(got[i]), dense_rank=i+1) for i in sorted(range(DEPTH), key=lambda i: (-got[i], i))]

class Packer:
    """Longest rank-order prefix of the first 5 passages within 4,096 evidence tokens. Never cuts, skips or re-orders."""
    def __init__(self, head, tail, render, count): self.head, self.tail, self.render, self.n = head, tail, render, count
    def __call__(self, question, ranked, texts):
        base = self.n(self.head+self.render(question, [])+self.tail); ps, used = [], 0
        for i, x in enumerate(ranked[:SHOWN], 1):
            p = dict(label=f"E{i}", rank=i, chunk_id=x["chunk_id"], document_id=x["document_id"], text=texts[x["chunk_id"]]); t = self.n(self.head+self.render(question, ps+[p])+self.tail)-base
            if t > BUDGET: break
            ps.append(p); used = t
        if not ps: raise Stop("NO_PASSAGE_FITS")
        prompt = self.head+self.render(question, ps)+self.tail; m = self.n(prompt)
        if m+OUT > WINDOW: raise Stop("WINDOW")
        return dict(prompt=prompt, prompt_sha256=sha(prompt), prompt_tokens=m, evidence_tokens=used, passages=ps)

class Pipeline:
    def __init__(self, embed, index, texts, score, policy, packer, clock=time.perf_counter):
        self.embed, self.index, self.texts, self.score, self.policy, self.packer, self.clock = embed, index, texts, score, policy, packer, clock
    def prepare(self, qid, question, mode="adaptive"):
        if mode not in MODES: raise Stop("MODE")
        c = self.clock; ms = {}; t = c(); v = self.embed(question); ms["embed"] = c()-t
        t = c(); dense = self.index.search(v); ms["dense"] = c()-t; t = c(); d = self.policy(dense); ms["route"] = c()-t
        go = d["rerank"] if mode == "adaptive" else mode == "always"; t = c(); ranked = rerank(question, dense, self.texts, self.score) if go else dense; ms["rerank"] = c()-t if go else 0.
        t = c(); p = self.packer(question, ranked, self.texts); ms["pack"] = c()-t
        return dict(qid=qid, mode=mode, decision=d, reranked=go, branch="G024R" if go else "G024", dense_top50=dense, rerank30=[dict(chunk_id=x["chunk_id"], score=x["rerank_score"]) for x in ranked] if go else None, shown=[x["chunk_id"] for x in p["passages"]], seconds=ms, **p)

class Journal:
    """One sealed file per question; resume skips valid records and refuses records of another configuration."""
    def __init__(self, folder, fingerprint): self.d, self.fp = Path(folder), fingerprint; self.d.mkdir(parents=True, exist_ok=True)
    def path(self, q, mode): return self.d/f"{q}.{mode}.json"
    def get(self, q, mode):
        p = self.path(q, mode)
        if not p.exists(): return None
        try: r = json.loads(p.read_bytes()); s = r.pop("seal")
        except (ValueError, KeyError): p.rename(p.with_suffix(f".bad{time.time_ns()}")); return None
        if s != sha(canon(r)): p.rename(p.with_suffix(f".bad{time.time_ns()}")); return None
        if r["fingerprint"] != self.fp: raise Stop("FOREIGN_CHECKPOINT")
        return r
    def put(self, r):
        r = dict(r, fingerprint=self.fp); p = self.path(r["qid"], r["mode"]); t = p.with_suffix(".tmp"); t.write_text(canon(r | dict(seal=sha(canon(r)))), "utf8"); os.replace(t, p); return r

def run(pipe, questions, modes, journal, deadline=float("inf"), now=time.time):
    """Sequential, one question at a time. Returns (records, complete)."""
    out = []
    for q, text in questions:
        for m in modes:
            r = journal.get(q, m)
            if r is None:
                if now() >= deadline: return out, False
                r = journal.put(pipe.prepare(q, text, m))
            out.append(r)
    return out, True

def generation_plan(records):
    """Identical prompts are generated once. Returns ({prompt_sha: prompt}, {(qid, mode): prompt_sha}); adaptive adds no prompt when both branches are present."""
    prompts, use = {}, {}
    for r in records: prompts[r["prompt_sha256"]] = r["prompt"]; use[r["qid"], r["mode"]] = r["prompt_sha256"]
    return prompts, use
