"""Shared loading for the joint Validation + Test evaluation. Layout: joint/evaluation/{packets,inbox,evidence}. Prints nothing."""
import hashlib, json, re, sys
from pathlib import Path
G = Path(__file__).resolve().parents[1]; R = G.parent; F = R/"stage_f"; JD = G/"joint"; E = JD/"evaluation"; sys.path[:0] = [str(G/"scripts"), str(F/"scripts"), str(R/"scripts")]
BENCH = next(p/"dataset_final_acceptance/frozen_evaluation/SL26-HISTORICAL-EVAL-FROZEN-V1/benchmark/extended" for p in G.parents if (p/"dataset_final_acceptance").exists()); PIN = {"GOLDEN_CORE.jsonl": "e4f4c52dd98d89c6005aaa32b70c532c67993795a05cef82f744ac84bfd37ef9", "QREL_DOCUMENT_LEVEL.jsonl": "29a674a33661f7f8663fa0ee6ec4854fc40dd9873fb6d2a493997ed1f81a129b"}
SPLITS = {"VALIDATION": ("validation", 30), "TEST": ("test", 36)}; ARMS = ("C00", "G024", "G024R"); SHARED = ("POSTECH", "DISCOVERNUS")
sha = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest(); L = lambda p: [json.loads(x) for x in Path(p).read_text("utf8").split("\n") if x.strip()]; J = lambda p: json.loads(Path(p).read_text("utf8"))
def frozen(name): p = BENCH/name; assert sha(p) == PIN[name]; return L(p)
def split_of():
    out = {}
    for s, (d, n) in SPLITS.items(): q = [r["qid"] for r in L(G/d/"C00.bundle.jsonl")]; assert len(q) == n == len(set(q)); out |= dict.fromkeys(q, s)
    assert len(out) == 66; return out
def gold():
    s = split_of(); g = {r["question_id"]: r for r in frozen("GOLDEN_CORE.jsonl") if r["question_id"] in s}; assert set(g) == set(s) and all(g[q]["frozen_split"] == s[q] for q in s); return {q: dict(answer_kind=r["answer_kind"], components=[dict(factual_component=c["factual_component"]) for c in r["components"]]) for q, r in g.items()}
def qrel():
    """Relevant documents per held-out question, and the questions of the two shared-source pairs in the inherited register (POSTECH Validation/Test, DiscoverNUS Test/Dev): Golden evidence bundle names the source."""
    s = split_of(); docs = {q: set() for q in s}; flat = {r["question_id"]: re.sub(r"[^A-Z]", "", json.dumps(r["evidence_bundle"], ensure_ascii=False).upper()) for r in frozen("GOLDEN_CORE.jsonl") if r["question_id"] in s}; shared = {k: {q for q, t in flat.items() if k in t} for k in SHARED}
    for r in frozen("QREL_DOCUMENT_LEVEL.jsonl"):
        if r["qid"] in docs and r["relevance"] > 0: docs[r["qid"]].add(r["docid"])
    return docs, shared
def answers(arm):
    """(bundle rows, scored rows) of one arm on all 66 questions. J000 without Gold: only the output format decides whether an answer can be judged."""
    import stage_c_j000 as J0
    b = [r for d, _ in SPLITS.values() for r in L(G/d/f"{arm}.bundle.jsonl")]; by = {r["qid"]: r for r in b}; out = []
    for s, (d, _) in SPLITS.items():
        for q, r in zip([x["qid"] for x in L(G/d/f"{arm}.bundle.jsonl")], L(G/d/f"{arm}.generations.jsonl"), strict=True): assert r["prompt_sha256"] == by[q]["prompt_sha256"]; z = J0.score_item(by[q], r["answer_text"]); out.append(z | dict(parsed=J0.parse(r["answer_text"])[0], generation_failure=z["format"] == "INVALID", answer_text=r["answer_text"]))
    return b, out
def branch():
    """{qid: arm that the locked policy selected}, from the recorded online routing. Checked against the generation that ADAPTIVE reuses (when both arms share one prompt, both names point to the same generation)."""
    out = {}
    for d, x in (("validation", "exec/raw/G-V-ONLINE"), ("test", "exec_t/raw/G-T-ONLINE")):
        u = {(a, q): k for a, q, k in J(G/d/"USE.json")}; r = {z["qid"]: z["branch"] for p in (G/x/"items/adaptive").glob("*.json") for z in [J(p)]}; assert set(r) == {q for _, q in u} and all(u["ADAPTIVE", q] == u[a, q] for q, a in r.items()); out |= r
    return out
def point(Q):
    """Points a frozen audit module (audit_f / audit_l) at the joint packets."""
    Q.E = E; Q.main, Q.repeat = (sorted((E/"packets").glob(f"{k}_packet_*.jsonl")) for k in ("main", "repeat")); return Q
