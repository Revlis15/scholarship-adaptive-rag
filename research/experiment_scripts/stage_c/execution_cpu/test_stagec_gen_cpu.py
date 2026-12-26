"""Local tests of stagec_gen_cpu.py with fake vllm/torch modules and an in-memory GCS (no model, no network).
Covers: full run, crash + resume (only missing items regenerated, SamplingParams unchanged), quarantine of partial /
corrupt / stale / tampered records, duplicate detection, staging digest stop, Harmony split, EQ-2 and EQ-5 plumbing."""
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
STATE = {"crash_after": None, "finished": 0, "enqueued": [], "sp_kwargs": []}


def fake_modules(answer_fn):
    torch = types.ModuleType("torch")
    torch.__version__ = "fake"
    torch.backends = types.SimpleNamespace(cpu=types.SimpleNamespace(get_cpu_capability=lambda: "AVX512"))
    torch.get_num_threads = lambda: 8
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    vllm = types.ModuleType("vllm")
    vllm.__version__ = "0.34.0-fake"
    vinputs = types.ModuleType("vllm.inputs")
    vinputs.TokensPrompt = lambda prompt_token_ids: {"prompt_token_ids": prompt_token_ids}

    class SamplingParams:
        def __init__(self, **kw):
            self.kw = kw
            self.output_kind = None

    class Tok:
        def apply_chat_template(self, msgs, tokenize, add_generation_prompt, **kw):
            return json.dumps([msgs, kw], ensure_ascii=False)

        def encode(self, s, add_special_tokens=False):
            return [len(w) for w in s.split()]

    class LP:
        def __init__(self, lp, rank):
            self.logprob, self.rank = lp, rank

    class Engine:
        def __init__(self):
            self.pending = []
            self.model_config = types.SimpleNamespace(dtype="torch.bfloat16", quantization=None)
            self.cache_config = types.SimpleNamespace(cache_dtype="auto")

        def has_unfinished_requests(self):
            return bool(self.pending)

        def step(self):
            ext, prompt = self.pending.pop()  # finish in reverse order to exercise the id mapping
            if STATE["crash_after"] is not None and STATE["finished"] >= STATE["crash_after"]:
                raise KeyboardInterrupt("simulated VM interruption")
            STATE["finished"] += 1
            text = answer_fn(prompt)
            return [types.SimpleNamespace(request_id=ext, finished=True, prompt_token_ids=Tok().encode(prompt),
                                          metrics=None, outputs=[types.SimpleNamespace(
                                              text=text, token_ids=[7, 8, 9], finish_reason="stop")])]

    class LLM:
        def __init__(self, model, tokenizer, **kw):
            self.kw, self.llm_engine, self.counter = kw, Engine(), 0

        def get_tokenizer(self):
            return Tok()

        def enqueue(self, prompts, sp, use_tqdm=False):
            STATE["enqueued"].append(len(prompts))
            STATE["sp_kwargs"].append(dict(sp.kw))
            ids = []
            for p in prompts:
                ext = str(self.counter)
                self.counter += 1
                self.llm_engine.pending.insert(0, (ext, p))
                ids.append(f"{ext}-abcd1234")
            return ids

        def generate(self, prompts, sp, use_tqdm=False):
            ids = prompts[0]["prompt_token_ids"]
            plp = [None] + [{t: LP(-0.1, 1)} for t in ids[1:]]
            return [types.SimpleNamespace(prompt_logprobs=plp)]

        def apply_model(self, fn):
            p = types.SimpleNamespace(dtype="torch.bfloat16", numel=lambda: 10)
            lin = types.SimpleNamespace(quant_method=types.SimpleNamespace())
            model = types.SimpleNamespace(named_modules=lambda: [("l0", lin)], named_parameters=lambda: [("w", p)],
                                          named_buffers=lambda: [])
            return [fn(model)]

    vllm.LLM, vllm.SamplingParams, vllm.inputs = LLM, SamplingParams, vinputs
    return {"torch": torch, "vllm": vllm, "vllm.inputs": vinputs}


class GenCpuTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.store, self.uploads = {}, {}
        items = [{"item_key": f"Q{i}", "system": SYSTEM, "user": f"u{i}",
                  "user_message_sha256": hashlib.sha256(f"u{i}".encode()).hexdigest()} for i in range(3)]
        self.items_bytes = "".join(json.dumps(x) + "\n" for x in items).encode()
        self.store[("in/items.jsonl", 5)] = self.items_bytes
        self.store[("models/m/r/model.bin", 7)] = b"weights"
        self.store[("models/m/r/tokenizer.json", 8)] = b"tok"
        STATE.update(crash_after=None, finished=0, enqueued=[], sp_kwargs=[])

    def tearDown(self):
        self.tmp.cleanup()
        for m in ("stagec_gen_cpu", "vllm", "vllm.inputs", "torch"):
            sys.modules.pop(m, None)

    def cfg(self, family="qwen3", max_tokens=8, model_sha=None):
        return {"bucket": "b", "experiment": "T", "config_id": "G010X", "mode": "pilot-cpu", "family": family,
                "output_prefix": "out/T/",
                "model_files": {"model.bin": {"object": "models/m/r/model.bin", "generation": 7,
                                              "sha256": model_sha or hashlib.sha256(b"weights").hexdigest()},
                                "tokenizer.json": {"object": "models/m/r/tokenizer.json", "generation": 8,
                                                   "sha256": hashlib.sha256(b"tok").hexdigest()}},
                "tokenizer_sha256": {"tokenizer.json": hashlib.sha256(b"tok").hexdigest()},
                "inputs": {"items.jsonl": {"object": "in/items.jsonl", "generation": 5,
                                           "sha256": hashlib.sha256(self.items_bytes).hexdigest()}},
                "expected_items": 3, "system_sha256": hashlib.sha256(SYSTEM.encode()).hexdigest(),
                "engine": {"max_model_len": 8192, "seed": 20261209, "dtype": "bfloat16"},
                "template_kwargs": {"enable_thinking": False},
                "decoding": {"temperature": 0.0, "top_p": 1.0, "max_tokens": max_tokens, "seed": 20261209,
                             "skip_special_tokens": True},
                "repeat_first_n": 2, "eq5_items": 2}

    def run_gen(self, cfg, passes=("main", "repeat", "eq5"), answer_fn=None):
        answer_fn = answer_fn or (lambda p: '{"answer": "x [E1]", "citations": ["E1"], "insufficient": false}')
        raw = json.dumps(cfg, sort_keys=True).encode()
        (self.root / "cfg.json").write_bytes(raw)
        os.environ.update(CONFIG_PATH=str(self.root / "cfg.json"), CONFIG_SHA256=hashlib.sha256(raw).hexdigest(),
                          STAGEC_WORK=str(self.root / "work"), RUN_DIR=str(self.root / "run"), DEADLINE_EPOCH="0")
        for m in ("stagec_gen_cpu",):
            sys.modules.pop(m, None)
        sys.modules.update(fake_modules(answer_fn))
        sys.path.insert(0, str(HERE))
        G = importlib.import_module("stagec_gen_cpu")
        store, uploads = self.store, self.uploads

        def download(bucket, obj, generation, dest, expect):
            data = store[(obj, generation)]
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            d = hashlib.sha256(data).hexdigest()
            return d == expect, d

        def upload(bucket, obj, data, ctype="x"):
            if obj in uploads:
                return "EXISTS"
            uploads[obj] = data
            return len(uploads)

        G.download, G.upload = download, upload
        G.MemSampler.run = lambda self: None
        return G.main_run(list(passes)), G

    def items_dir(self, p="main"):
        return self.root / "run" / p / "items"

    def receipt(self):
        rs = sorted((self.root / "run").glob("run_receipt.*.json"), key=lambda f: f.stat().st_mtime_ns)
        return json.loads(rs[-1].read_text("utf-8"))

    def test_completed(self):
        rc, _ = self.run_gen(self.cfg())
        self.assertEqual(rc, 0)
        rep = self.receipt()
        self.assertEqual(rep["status"], "COMPLETED")
        self.assertEqual(rep["steps"]["pass_main"]["items"], 3)
        self.assertEqual(rep["steps"]["greedy_repeat"]["identical"], 2)
        self.assertEqual(rep["steps"]["eq2_token_counts"]["status"], "PASS")
        self.assertEqual(rep["steps"]["eq5_vllm"]["items"], 2)
        self.assertEqual(rep["precision"]["loaded_model"]["param_tensors_by_dtype"], {"torch.bfloat16": 1})
        self.assertEqual(sorted(p.name for p in self.items_dir().iterdir()), ["Q0.json", "Q1.json", "Q2.json"])
        self.assertIn("out/T/main/items/Q1.json", self.uploads)
        rows = [json.loads(x) for x in (self.root / "run" / "final" / "main__generations.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual([r["item_key"] for r in rows], ["Q0", "Q1", "Q2"])  # input order, not finish order
        self.assertNotIn("prompt_token_ids", rows[0])

    def test_crash_then_resume_generates_only_missing(self):
        STATE["crash_after"] = 2
        with self.assertRaises(KeyboardInterrupt):
            self.run_gen(self.cfg(), passes=("main",))
        self.assertEqual(len(list(self.items_dir().glob("*.json"))), 2)
        (self.items_dir() / ".Q0.999.tmp").write_text("{partial", "utf-8")  # a write cut by the interruption
        STATE["crash_after"] = None
        rc, _ = self.run_gen(self.cfg(), passes=("main", "repeat"))
        self.assertEqual(rc, 0)
        self.assertEqual(STATE["enqueued"], [3, 1, 2])  # crash run: 3; resume: only the 1 missing; repeat: 2
        self.assertEqual(STATE["sp_kwargs"][0], STATE["sp_kwargs"][1])  # unchanged generation parameters
        rep = self.receipt()
        self.assertEqual(rep["steps"]["pass_main"]["resumed_with_existing"], 2)
        self.assertEqual(rep["steps"]["pass_main"]["quarantine_events"][0]["reason"], "partial_or_foreign_file")
        self.assertEqual(len(rep["steps"]["greedy_repeat"]["main_items_from_resumed_attempt"]), 1)

    def test_tampered_and_stale_records_are_regenerated(self):
        self.run_gen(self.cfg(), passes=("main",))
        q1 = self.items_dir() / "Q1.json"
        row = json.loads(q1.read_text("utf-8"))
        row["raw_text"] = "edited"
        q1.write_text(json.dumps(row), "utf-8")
        (self.items_dir() / "junk.json").write_text("not json", "utf-8")
        STATE["enqueued"].clear()
        rc, _ = self.run_gen(self.cfg(), passes=("main",))
        self.assertEqual(rc, 0)
        self.assertEqual(STATE["enqueued"], [1])
        reasons = sorted(e["reason"] for e in self.receipt()["steps"]["pass_main"]["quarantine_events"])
        self.assertEqual(reasons, ["record_sha256_mismatch", "unparseable"])
        # a changed configuration (different fingerprint) never reuses earlier records
        STATE["enqueued"].clear()
        rc, _ = self.run_gen(self.cfg(max_tokens=9), passes=("main",))
        self.assertEqual(STATE["enqueued"], [3])
        self.assertTrue(all(e["reason"] == "run_fingerprint_mismatch"
                            for e in self.receipt()["steps"]["pass_main"]["quarantine_events"]))

    def test_probe_and_eq5_on_existing_records(self):
        self.run_gen(self.cfg(), passes=("main",))
        STATE["enqueued"].clear()
        rc, _ = self.run_gen(self.cfg(max_tokens=9), passes=("probe", "eq5"))  # different fingerprint on purpose
        self.assertEqual(rc, 0)
        self.assertEqual(STATE["enqueued"], [])  # nothing generated
        rep = self.receipt()
        self.assertEqual(rep["steps"]["eq5_source"]["records"], 3)
        self.assertEqual(rep["steps"]["eq5_vllm"]["items"], 2)
        self.assertEqual(rep["steps"]["eq2_token_counts"]["status"], "PASS")

    def test_duplicate_write_is_refused(self):
        rc, G = self.run_gen(self.cfg(), passes=("main",))
        st = G.Store(self.root / "run", "main", "fp", ["Q0"], {"Q0": "x"})
        with self.assertRaises(SystemExit):
            st.write({"item_key": "Q0"})

    def test_digest_mismatch_stops_before_load(self):
        rc, _ = self.run_gen(self.cfg(model_sha="0" * 64))
        self.assertEqual(rc, 1)
        self.assertEqual(self.receipt()["status"], "STOPPED_STAGING_DIGEST")
        self.assertFalse(self.items_dir().exists())

    def test_harmony_final_channel(self):
        raw = ("<|channel|>analysis<|message|>think about E1<|end|><|start|>assistant<|channel|>final<|message|>"
               '{"answer": "y [E2]", "citations": ["E2"], "insufficient": false}<|return|>')
        rc, G = self.run_gen(self.cfg(family="gpt-oss"), passes=("main",), answer_fn=lambda p: raw)
        row = json.loads((self.items_dir() / "Q0.json").read_text("utf-8"))
        self.assertEqual(row["answer_text"], '{"answer": "y [E2]", "citations": ["E2"], "insufficient": false}')
        self.assertTrue(row["final_channel_found"])
        self.assertEqual(G.split_harmony("<|channel|>analysis<|message|>cut off")[0], None)


if __name__ == "__main__":
    unittest.main(verbosity=1)
