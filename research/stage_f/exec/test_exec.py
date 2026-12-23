"""Harness tests with a fake network, fake embedder/scorer built from frozen Dev evidence, and a fake vLLM engine. No model, no cloud."""
import copy, hashlib, json, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
X = Path(__file__).resolve().parent; F = X.parent; R = F.parent; sys.path[:0] = [str(X), str(F/"adaptive"), str(R/"stage_e/scripts")]
import build_f as B, online as O, adapters as A, pipeline as P
g = O.g; assert (B.R/"../../../../ScholarLens-StageA-Remediation/research/stage_a_harness/reranker.py").exists()
gens = {p.name: i+1 for i, p in enumerate(sorted(B.U.iterdir()))}; cfg = B.config(gens)
assert cfg["F-G024R"]["system_sha256"] == json.loads((R/"stage_e/execution/configs/E-G024.json").read_text())["system_sha256"] and cfg["F-G024R"]["decoding"] == dict(max_tokens=512, seed=20261209, skip_special_tokens=True, temperature=0., top_p=1.)
V = {r["qid"]: r["embedding"] for r in A.rows(R.parent/"gcp_stage_a_20261209/evidence/b2_official/runs/E004M/query_vectors.jsonl")}; Q = A.rows(B.U/"stagec-stage-f-queries-v1.jsonl"); qid = {q["question"]: q["qid"] for q in Q}
T = {c["chunk_id"]: c["text"] for c in A.rows(B.U/"stagec-stage-f-chunks-v1.jsonl")}; S = {}
for r in A.rows(R/"br2/evidence/d30_main/rankings.jsonl"):
    for c in r["rerank"]["chunk_top50"]:
        if "rerank_score" in c: S[r["qid"], T[c["chunk_id"]]] = c["rerank_score"]
want = {r["qid"]: r["prompt_sha256"] for r in A.rows(F/"adaptive/contexts/G024R.packing.jsonl")}; w24 = {r["qid"]: r["prompt_sha256"] for r in A.rows(R/"stage_e/contexts/G024.packing.jsonl")}
def go(root, name, store, flip=False, limit=None, passes=None, n_q=73):
    c = copy.deepcopy(cfg["F-ONLINE"]); c["modes"] = passes or c["modes"]; body = {k: k.encode() for k in c["model_files"]}; tok = (R/"stage_d/inputs/qwen3_tokenizer.json").read_bytes(); body["qwen/tokenizer.json"] = tok
    for k in c["model_files"]: c["model_files"][k] = dict(c["model_files"][k], sha256=hashlib.sha256(body[k]).hexdigest())
    by = {(v["object"]): (B.U/Path(v["object"]).name).read_bytes() for v in c["inputs"].values()} | {v["object"]: body[k] for k, v in c["model_files"].items() if k != "qwen/tokenizer.json"} | {c["model_files"]["qwen/tokenizer.json"]["object"]: tok}
    qk = c["inputs"]["queries.jsonl"]; by[qk["object"]] = b"".join(by[qk["object"]].splitlines(True)[:n_q]); qk["sha256"] = hashlib.sha256(by[qk["object"]]).hexdigest(); c["expected_items"] = n_q; raw = json.dumps(c).encode(); (root/"c.json").write_bytes(raw); n = [0]
    def download(b, o, gen, d, sha): d.parent.mkdir(parents=True, exist_ok=True); d.write_bytes(by[o]); h = hashlib.sha256(by[o]).hexdigest(); return h == sha, h
    def upload(b, o, d, *a):
        if o in store: return "EXISTS"
        store[o] = d; return len(store)
    def score(q, ps):
        n[0] += 1
        if limit and n[0] > limit: raise KeyboardInterrupt("vm lost")
        return [(-1 if flip else 1)*S[qid[q], p] for p in ps]
    env = dict(CONFIG_PATH=str(root/"c.json"), CONFIG_SHA256=hashlib.sha256(raw).hexdigest(), IMAGE_REF="img", STAGEC_WORK=str(root/"w"), RUN_DIR=str(root/name), DEADLINE_EPOCH="9999999999")
    with patch.dict(os.environ, env), patch.object(g, "download", download), patch.object(g, "upload", upload): assert O.main("stage") == 0; return O.main("run", lambda p: (lambda q: V[qid[q]]), lambda p, h: score), n[0]
with tempfile.TemporaryDirectory() as t:
    st = {}; rc, _ = go(Path(t), "a", st); assert rc == 0; rec = [json.loads(v) for k, v in st.items() if "/items/" in k]; assert len(rec) == 219 and all(r["prompt_sha256"] == (want if r["reranked"] else w24)[r["qid"]] for r in rec)
    r = json.loads(next(v for k, v in st.items() if "receipt.COMPLETE" in k)); assert r["parity_checked"] and not r["parity_problems"] and r["reranked"] == {"never": 0, "adaptive": 26, "always": 73} and r["questions_with_all_modes"] == 73 and r["parity"]["r30_same_order"] >= 95 and r["parity"]["dense50_same_order"] == 219 and all(v["total"]["n"] == 73 for v in r["latency"].values()) and set(r["latency"]["adaptive"]) == {"embed", "dense", "route", "rerank", "pack", "total"}
with tempfile.TemporaryDirectory() as t:
    st = {}; rc, _ = go(Path(t), "a", st, flip=True, passes=["always"]); assert rc == 1 and any("PARITY_FAILED" in k for k in st) and sum("/items/" in k for k in st) == 1  # stops at the first mismatch
with tempfile.TemporaryDirectory() as t:
    st = {}
    try: go(Path(t), "a", st, limit=60, passes=["always"], n_q=10)
    except KeyboardInterrupt: pass
    k = sum("/items/" in x for x in st); rc, n = go(Path(t), "a", st, passes=["always"], n_q=10); assert 0 < k < 10 and rc == 0 and n == (3+10-k)*8  # warm-up plus only the missing questions
import test_stage_e as TE, stage_f_gen as sf
class Gen(TE.T): pass
TE.s = sf; TE.g = sf.g; src = sf.ITEMS
import unittest
class FGen(unittest.TestCase):
    def test_resume(self):
        x = TE.T("test_complete_then_lost_vm_and_resume"); x.debug()
    def test_pin(self):
        for cid, err in (("F-G024R", SystemExit), ("E-G021", KeyError)):  # wrong input hash; configuration outside Stage F
            with tempfile.TemporaryDirectory() as t:
                p = Path(t)/"c.json"; p.write_text(json.dumps(dict(config_id=cid, inputs={"items.jsonl": dict(sha256="0")})))
                with patch.dict(os.environ, dict(CONFIG_PATH=str(p), CONFIG_SHA256=hashlib.sha256(p.read_bytes()).hexdigest(), IMAGE_REF=sf.v3.IMAGE)), self.assertRaises(err): sf.main("run")
r = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromTestCase(FGen)); assert r.wasSuccessful(); print("exec tests ok: online parity 219/219, parity stop, resume, generation resume")
