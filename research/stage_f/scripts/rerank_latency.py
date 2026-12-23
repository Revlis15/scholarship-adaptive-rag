"""Per-question reranker latency harness (prepared, not run). Sequential, one question at a time, warm-up excluded, alternating policies.
score(question, passages) -> scores is injected, so tests need no model. A real run needs an approved host and budget."""
import time
def measure(questions, candidates, score, route, repeats=3, warmup=3, clock=time.perf_counter):
    """route: {qid: bool}. Returns seconds per question for always-rerank and for the selective policy (0 for skipped questions)."""
    ids = sorted(questions); [score(questions[q], candidates[q]) for q in ids[:warmup]]; t = {q: [] for q in ids}
    for r in range(repeats):
        for q in ids if r % 2 == 0 else ids[::-1]: a = clock(); score(questions[q], candidates[q]); t[q].append(clock()-a)
    med = {q: sorted(v)[len(v)//2] for q, v in t.items()}; pick = lambda x, p: sorted(x)[min(len(x)-1, int(p*len(x)))]
    s = lambda v: dict(mean=sum(v)/len(v), p50=pick(v, .5), p95=pick(v, .95)); return dict(always=s(list(med.values())), selective=s([med[q] if route[q] else 0. for q in ids]), reranked=sum(route.values()), n=len(ids))
def test():
    now = [0.]; calls = []
    def score(q, c): calls.append(q); now[0] += len(c); return [0]*len(c)
    r = measure({"a": "x", "b": "y"}, {"a": [1], "b": [1, 2, 3]}, score, {"a": False, "b": True}, warmup=1, clock=lambda: now[0])
    assert r["always"]["mean"] == 2 and r["selective"]["mean"] == 1.5 and r["reranked"] == 1 and len(calls) == 7; print("latency harness ok")
if __name__ == "__main__": test()
