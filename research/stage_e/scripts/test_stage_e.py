"""End-to-end synthetic test of the Stage E harness with a fake engine. No model, no network, no real question."""
import hashlib, json, os, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch
D = Path(__file__).resolve().parents[1]; C = D.parent/"stage_c/execution_cpu"
sys.path[:0] = [str(D/"scripts"), str(C/"full"), str(C/"scripts"), str(D.parent/"scripts")]
import stage_e_gen as s, stage_c_prompt as GP
g = s.g; sha = lambda b: hashlib.sha256(b).hexdigest()
N = types.SimpleNamespace

class Tok:
    def apply_chat_template(self, m, **k): return "".join(x["content"] for x in m)
    def encode(self, t, **k): return [ord(c) for c in t]

class Engine:
    vllm_config = N(model_config=N(dtype="bf16", quantization=None), cache_config=N(cache_dtype="auto")); stop_after = None
    def __init__(self): self.q, self.n = [], 0
    def has_unfinished_requests(self): return bool(self.q)
    def step(self):
        if self.stop_after is not None and self.n >= self.stop_after: raise KeyboardInterrupt("vm lost")
        i, p = self.q.pop(); self.n += 1  # completion order differs from input order
        t = '{"answer":null,"citations":[],"insufficient":true}'
        return [N(finished=True, request_id=str(i), prompt_token_ids=Tok().encode(p), metrics=None, outputs=[N(text=t, token_ids=[1, 2], finish_reason="stop")])]

class LLM:
    def __init__(self, **k): self.llm_engine = Engine(); self.i = 0
    def get_tokenizer(self): return Tok()
    def apply_model(self, f): return [{}]
    def enqueue(self, ps, sp, **k):
        r = []
        for p in ps: self.llm_engine.q.append((self.i, p)); r.append(f"{self.i}-abcdefgh"); self.i += 1
        return r

class T(unittest.TestCase):
    def run_once(self, root, name, bucket, stop=None, N_=73):
        items = []
        for i in range(N_):
            u = GP.render_user(f"q{i}?", [dict(label="E1", rank=1, text=f"synthetic <{i}>")])
            items.append(dict(item_key=f"S{i:02}", system=GP.SYSTEM_PROMPT, user=u, user_message_sha256=GP.sha256_text(u), context_sha256=str(i)))
        data = "".join(json.dumps(x)+"\n" for x in items).encode()
        cfg = json.loads((C/"full/configs/G010B.json").read_bytes())
        cfg.update(config_id="E-G021", expected_items=N_, experiment="E-G021", output_prefix="p/", tokenizer_sha256={}, model_files={}, inputs={"items.jsonl": dict(object="o", generation=1, sha256=sha(data))})
        raw = json.dumps(cfg).encode(); (root/"c.json").write_bytes(raw)
        def download(b, o, gen, dest, want): dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data); return True, sha(data)
        def up(b, o, d, *a):
            if o in bucket and "/items/" in o: return "EXISTS"
            bucket[o] = d; return len(bucket)
        env = dict(CONFIG_PATH=str(root/"c.json"), CONFIG_SHA256=sha(raw), IMAGE_REF=s.v3.IMAGE, STAGEC_WORK=str(root/name/"w"), RUN_DIR=str(root/name/"r"), DEADLINE_EPOCH="9999999999")
        (root/name/"w/model").mkdir(parents=True)
        real = Path
        with patch.dict(os.environ, env), patch.dict(s.ITEMS, {"E-G021": dict(sha256=sha(data), n=N_)}), patch.object(g, "download", download), patch.object(s.v3, "original_upload", up), \
             patch.object(g, "env_record", lambda: {}), patch.object(Engine, "stop_after", stop), patch.dict(sys.modules, {"vllm": N(LLM=LLM, SamplingParams=lambda **k: k)}), \
             patch.object(s.v3, "Path", lambda p: root/"restore" if str(p) == "/work/bundle/restore" else real(p)):
            assert s.main("stage") == 0
            return s.main("run")
    def test_complete_then_lost_vm_and_resume(self):
        keep = g.run_pass, g.upload, g.VERSION
        try:
            with tempfile.TemporaryDirectory() as t:
                root = Path(t); b = {}
                with self.assertRaises(KeyboardInterrupt): self.run_once(root, "vm1", b, stop=30, N_=46)
                saved = {k: v for k, v in b.items() if "/items/" in k}; self.assertEqual(len(saved), 30)
                for k, v in saved.items():
                    p = root/"restore/E-G021"/k.removeprefix("p/"); p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(v)
                b2 = {}; self.assertEqual(self.run_once(root, "vm2", b2, N_=46), 0)
                done = [k for k in b2 if k.startswith("p/main/items/")]; self.assertEqual(len(done), 16)  # only the missing ones are generated
                self.assertFalse(set(done) & set(saved)); self.assertEqual(sum(k.startswith("p/repeat/items/") for k in b2), 10)
                gen = next(v for k, v in b2.items() if k.endswith("main/generations.jsonl")); ids = [json.loads(x)["item_key"] for x in gen.splitlines()]
                self.assertEqual(ids, [f"S{i:02}" for i in range(46)])
        finally: g.run_pass, g.upload, g.VERSION = keep
    def test_wrong_pin(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)/"c.json"; p.write_text(json.dumps(dict(config_id="E-G021", inputs={"items.jsonl": dict(sha256="0")})))
            with patch.dict(os.environ, dict(CONFIG_PATH=str(p), CONFIG_SHA256=sha(p.read_bytes()), IMAGE_REF=s.v3.IMAGE)), self.assertRaises(SystemExit): s.main("run")
    def test_contexts(self):
        for a in ("G021", "G023", "G024", "G001", "G002", "G003", "G005"):
            b = [json.loads(x) for x in (D/f"contexts/{a}.bundle.jsonl").read_text("utf8").splitlines()]; k = [json.loads(x)["reuse_c00"] for x in (D/f"contexts/{a}.packing.jsonl").read_text("utf8").splitlines()]; b = [x for x, y in zip(b, k, strict=True) if not y]; it = [json.loads(x) for x in (D/f"contexts/{a}.items.jsonl").read_text("utf8").splitlines()]
            for r, i in zip(b, it, strict=True):
                self.assertEqual([p["label"] for p in r["passages"]], [f"E{n}" for n in range(1, len(r["passages"])+1)]); self.assertLessEqual(len(r["passages"]), 5)
                self.assertEqual(GP.render_user(r["question"], r["passages"]), i["user"]); self.assertEqual(r["qid"], i["item_key"])
    def test_cost_bound(self): self.assertLess(10500*s.v3.RATE/3600+.30, 2.30)
if __name__ == "__main__": unittest.main()
