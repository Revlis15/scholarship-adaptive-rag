"""Real-model adapters for pipeline.py. Heavy imports are lazy. NOT exercised locally with real weights; the first cloud run must pass the parity gate."""
import json, sys, time
from pathlib import Path
import pipeline as P
BGE = ("BAAI/bge-m3", "57aacf8560157b7c1d4f771ce1a199877aeeec74")
def rows(p): return [json.loads(x) for x in Path(p).read_text("utf8").split("\n") if x.strip()]
def load_index(chunks, vectors, pins):
    for p in (chunks, vectors): assert P.sha(Path(p).read_bytes()) == pins[Path(p).name], p
    c = {x["chunk_id"]: x for x in rows(chunks)}; v = {x["chunk_id"]: x["embedding"] for x in rows(vectors)}; assert set(c) == set(v); ids = sorted(c)
    return P.ExactIndex(ids, [v[i] for i in ids], {i: c[i]["document_id"] for i in ids}), {i: c[i]["text"] for i in ids}
class Embedder:
    """BGE-M3 dense vector: CLS token of the last hidden state (1_Pooling pins pooling_mode_cls_token). ExactIndex normalises."""
    def __init__(self, folder):
        import torch
        from transformers import AutoModel, AutoTokenizer
        c = json.loads((Path(folder)/"1_Pooling/config.json").read_text("utf8")); assert c["pooling_mode_cls_token"] and not c.get("pooling_mode_mean_tokens")
        torch.set_num_threads(4); self.t = torch; self.tok = AutoTokenizer.from_pretrained(str(folder), local_files_only=True); self.m = AutoModel.from_pretrained(str(folder), local_files_only=True, dtype=torch.float32).eval()
    def __call__(self, q):
        x = self.tok([q], truncation=True, max_length=512, return_tensors="pt")
        with self.t.inference_mode(): return [float(v) for v in self.m(**x).last_hidden_state[0, 0].tolist()]
class Scorer:
    """Frozen reranker.py (SPEC e461ed51..., FP32, batch 4, 512, 4 threads)."""
    def __init__(self, snapshot, harness):
        sys.path.insert(0, str(harness)); import reranker as RR
        assert RR.SPEC_SHA256 == "e461ed513314fb1e0834b85041d643eeb8264720687d98cb8737b07b31ba3e2c"; self.s = RR.CrossEncoderScorer(Path(snapshot)); self.t = dict(tokenize_ms=0., inference_ms=0.)
    def __call__(self, q, passages): return self.s.score(q, passages, self.t)
def parity(records, frozen, tolerance=1e-4):
    """Gate, unchanged from F1 V1: top-5 dense, every cosine within the tolerance, route, top-5 R30; plus the packed prompt hash of the branch. Returns the failures."""
    bad = []
    for r in records:
        f = frozen[r["qid"]]; a, b = r["dense_top50"], f["dense"]
        if len(a) != len(b) or [x["chunk_id"] for x in a[:5]] != [x["chunk_id"] for x in b[:5]] or max(abs(x["cosine"]-y["cosine"]) for x, y in zip(a, b)) > tolerance: bad.append((r["qid"], "dense"))
        if r["decision"]["rerank"] != f["rerank"]: bad.append((r["qid"], "route"))
        if r["reranked"] and [x["chunk_id"] for x in r["rerank30"][:5]] != f["r30"][:5]: bad.append((r["qid"], "rerank"))
        if r["prompt_sha256"] != f["prompt"][r["branch"]]: bad.append((r["qid"], "prompt"))
    return bad
def parity_detail(records, frozen):
    """Reported, not gated: full-list order and the largest differences."""
    d = [(r, frozen[r["qid"]]) for r in records]; k = [(r, f) for r, f in d if r["reranked"]]; s = lambda f: dict(zip(f["r30"], f["r30_score"]))
    return dict(records=len(d), dense50_same_order=sum([x["chunk_id"] for x in r["dense_top50"]] == [x["chunk_id"] for x in f["dense"]] for r, f in d), max_cosine_difference=max(abs(x["cosine"]-y["cosine"]) for r, f in d for x, y in zip(r["dense_top50"], f["dense"])),
        reranked=len(k), r30_same_order=sum([x["chunk_id"] for x in r["rerank30"]] == f["r30"] for r, f in k), max_rerank_score_difference=max((abs(x["score"]-s(f).get(x["chunk_id"], float("inf"))) for r, f in k for x in r["rerank30"]), default=None))
