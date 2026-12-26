"""Local tests of stagec_gen.py with fake vllm/torch modules and an in-memory GCS (no GPU, no network)."""
import base64
import hashlib
import importlib
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SYSTEM = "SYS"


def fake_modules(answer_fn):
    torch = types.ModuleType("torch")
    torch.__version__ = "fake"
    torch.version = types.SimpleNamespace(cuda="13.0")
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    vllm = types.ModuleType("vllm")
    vllm.__version__ = "0.34.0-fake"

    class Tok:
        def apply_chat_template(self, msgs, tokenize, add_generation_prompt, **kw):
            return json.dumps([msgs, kw], ensure_ascii=False)

        def encode(self, s, add_special_tokens=False):
            return s.split()

    class LLM:
        def __init__(self, model, tokenizer, **kw):
            self.kw = kw

        def get_tokenizer(self):
            return Tok()

        def generate(self, prompts, sp, use_tqdm=False):
            res = []
            for p in prompts:
                text = answer_fn(p)
                res.append(types.SimpleNamespace(prompt_token_ids=[0] * 7, outputs=[
                    types.SimpleNamespace(text=text, token_ids=[1] * 3, finish_reason="stop")]))
            return res

    vllm.LLM = LLM
    vllm.SamplingParams = lambda **kw: kw
    return {"torch": torch, "vllm": vllm}


class GenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store, self.uploads = {}, {}
        items = [{"item_key": f"Q{i}", "system": SYSTEM, "user": f"u{i}",
                  "user_message_sha256": hashlib.sha256(f"u{i}".encode()).hexdigest()} for i in range(3)]
        self.items_bytes = "".join(json.dumps(x) + "\n" for x in items).encode()
        self.store[("in/items.jsonl", 5)] = self.items_bytes
        self.store[("models/m/r/model.bin", 7)] = b"weights"

    def tearDown(self):
        self.tmp.cleanup()
        sys.modules.pop("stagec_gen", None)

    def run_gen(self, family="qwen3", answer_fn=lambda p: '{"answer": "x [E1]", "citations": ["E1"], "insufficient": false}',
                model_sha=None):
        cfg = {"bucket": "b", "experiment": "T", "mode": "generation", "family": family, "output_prefix": "out/T/",
               "model_files": {"model.bin": {"object": "models/m/r/model.bin", "generation": 7,
                                             "sha256": model_sha or hashlib.sha256(b"weights").hexdigest()}},
               "inputs": {"items.jsonl": {"object": "in/items.jsonl", "generation": 5,
                                          "sha256": hashlib.sha256(self.items_bytes).hexdigest()}},
               "expected_items": 3, "system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
               "engine": {"gpu_memory_utilization": 0.9}, "template_kwargs": {"enable_thinking": False},
               "decoding": {"temperature": 0.0, "top_p": 1.0, "max_tokens": 8, "seed": 1, "skip_special_tokens": True},
               "repeat_first_n": 2}
        os.environ.update(CONFIG_B64=base64.b64encode(json.dumps(cfg).encode()).decode(), STAGEC_WORK=self.tmp.name,
                          CLOUD_RUN_EXECUTION="ex1")
        sys.modules.update(fake_modules(answer_fn))
        sys.path.insert(0, str(HERE))
        G = importlib.import_module("stagec_gen")
        store, uploads = self.store, self.uploads

        def download(obj, generation, dest, expect):
            data = store[(obj, generation)]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            d = hashlib.sha256(data).hexdigest()
            return d == expect, d

        def upload(obj, data, ctype="x"):
            assert obj not in uploads, "overwrite"
            uploads[obj] = data
            return len(uploads)

        G.download, G.upload = download, upload
        G.GpuSampler.run = lambda self: None
        rc = G.main()
        return rc, G

    def test_completed(self):
        rc, _ = self.run_gen()
        self.assertEqual(rc, 0)
        self.assertEqual(sorted(self.uploads)[-1], "out/T/ex1/run_receipt.json")
        self.assertIn("out/T/ex1/UPLOAD_RECEIPT.json", self.uploads)
        rep = json.loads(self.uploads["out/T/ex1/run_receipt.json"])
        self.assertEqual(rep["status"], "COMPLETED")
        self.assertEqual(rep["steps"]["greedy_repeat"]["identical"], 2)
        rows = [json.loads(x) for x in self.uploads["out/T/ex1/generations.jsonl"].decode().splitlines()]
        self.assertEqual([r["item_key"] for r in rows], ["Q0", "Q1", "Q2"])
        up = json.loads(self.uploads["out/T/ex1/UPLOAD_RECEIPT.json"])
        for name, meta in up.items():
            self.assertEqual(hashlib.sha256(self.uploads["out/T/ex1/" + name]).hexdigest(), meta["sha256"])
        prompt = json.loads(json.loads(self.uploads["out/T/ex1/rendered_prompts.jsonl"].decode().splitlines()[0])["prompt"])
        self.assertEqual(prompt[1], {"enable_thinking": False})

    def test_digest_mismatch_stops_before_load(self):
        rc, _ = self.run_gen(model_sha="0" * 64)
        self.assertEqual(rc, 1)
        rep = json.loads(self.uploads["out/T/ex1/run_receipt.json"])
        self.assertEqual(rep["status"], "STOPPED_STAGING_DIGEST")
        self.assertNotIn("out/T/ex1/generations.jsonl", self.uploads)

    def test_harmony_final_channel(self):
        raw = ("<|channel|>analysis<|message|>think about E1<|end|><|start|>assistant<|channel|>final<|message|>"
               '{"answer": "y [E2]", "citations": ["E2"], "insufficient": false}<|return|>')
        rc, G = self.run_gen(family="gpt-oss", answer_fn=lambda p: raw)
        rows = [json.loads(x) for x in self.uploads["out/T/ex1/generations.jsonl"].decode().splitlines()]
        self.assertEqual(rows[0]["answer_text"], '{"answer": "y [E2]", "citations": ["E2"], "insufficient": false}')
        self.assertTrue(rows[0]["final_channel_found"])
        self.assertEqual(rows[0]["reasoning_text"], "think about E1")
        self.assertEqual(G.split_harmony("<|channel|>analysis<|message|>cut off")[0], None)

    def test_nondeterministic_repeat_is_recorded(self):
        n = {"i": 0}

        def ans(p):
            n["i"] += 1
            return f"a{n['i']}"
        rc, _ = self.run_gen(answer_fn=ans)
        rep = json.loads(self.uploads["out/T/ex1/run_receipt.json"])
        self.assertEqual(rc, 0)
        self.assertEqual(rep["steps"]["greedy_repeat"]["identical"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
