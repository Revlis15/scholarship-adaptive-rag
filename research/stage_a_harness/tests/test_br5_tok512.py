"""B-R5 (E041R-RP1-TOK512): TokenWindowChunker and the chunking kind of the research profile.

The research_rp module is loaded under its own name with RP_EXPERIMENT=E041R-RP1-TOK512 so the rerank tests (default
experiment) are unaffected. A real-tokenizer test runs when SL26_BGE_TOKENIZER points to the pinned BGE-M3 tokenizer
directory (57aacf85); otherwise it is skipped.
"""

import copy
import hashlib
import importlib.util
import json
import os
import re
import sys
import unittest
from pathlib import Path

HARNESS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HARNESS))
import token_chunker as TC  # noqa: E402
from sarag.contracts.ids import canonical_json  # noqa: E402
from sarag.pipeline.chunkers import Segment  # noqa: E402


def load_rp(experiment):
    old = os.environ.get("RP_EXPERIMENT")
    os.environ["RP_EXPERIMENT"] = experiment
    try:
        spec = importlib.util.spec_from_file_location(f"research_rp_{experiment.replace('-', '_')}", HARNESS / "research_rp.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if old is None:
            os.environ.pop("RP_EXPERIMENT", None)
        else:
            os.environ["RP_EXPERIMENT"] = old


RP = load_rp("E041R-RP1-TOK512")


class WordTokenizer:
    """Fake fast tokenizer: one token per non-space run, offsets into the text; <s> </s> with special tokens.
    ``first_cost`` > 1 makes the first word of a standalone text cost more tokens (a context effect, as sentencepiece)."""

    def __init__(self, first_cost=1):
        self.first_cost = first_cost

    def __call__(self, text, add_special_tokens=True, truncation=False, return_offsets_mapping=False):
        if isinstance(text, list):
            return {"input_ids": [self(t, add_special_tokens)["input_ids"] for t in text]}
        spans = [(m.start(), m.end()) for m in re.finditer(r"\S+", text)]
        ids = [1] * len(spans) + ([1] * (self.first_cost - 1) if spans and add_special_tokens else [])
        if add_special_tokens:
            ids = [0] + ids + [2]
        out = {"input_ids": ids}
        if return_offsets_mapping:
            out["offset_mapping"] = spans
        return out


def segs(texts):
    return [Segment(t, {"block_ordinal": i, "page": 1}, "paragraph", ("s",)) for i, t in enumerate(texts)]


class TokenWindowTests(unittest.TestCase):
    def chunker(self, max_input=12, overlap=3, tok=None):
        return TC.TokenWindowChunker(TC.TokenWindowConfig(max_input_tokens=max_input, overlap_tokens=overlap), tok or WordTokenizer())

    def test_boundaries_overlap_and_special_tokens(self):
        text = " ".join(f"w{i}" for i in range(40))
        ws = self.chunker().windows(text)
        self.assertEqual([(w.first_token, w.last_token) for w in ws], [(0, 10), (7, 17), (14, 24), (21, 31), (28, 38), (35, 40)])
        self.assertTrue(all(w.input_tokens == (w.last_token - w.first_token) + 2 <= 12 for w in ws))
        for a, b in zip(ws, ws[1:]):
            self.assertEqual(a.last_token - b.first_token, 3)  # 3 shared content tokens

    def test_final_text_recheck_shrinks_window(self):
        text = " ".join(f"w{i}" for i in range(30))
        ws = self.chunker(tok=WordTokenizer(first_cost=3)).windows(text)  # the standalone slice costs 2 extra tokens
        self.assertTrue(all(w.input_tokens <= 12 for w in ws))
        self.assertEqual(ws[0].last_token - ws[0].first_token, 8)
        self.assertEqual(ws[-1].last_token, 30)

    def test_short_and_empty(self):
        c = self.chunker()
        self.assertEqual(len(c.windows("a b c")), 1)
        self.assertEqual(c.windows("   "), [])
        self.assertEqual(c.chunk("D", "p", segs(["", "  "])), [])

    def test_text_and_locators_follow_fixed_size(self):
        parts = [" ".join(f"a{i}" for i in range(6)), " ".join(f"b{i}" for i in range(9)), "c0 c1"]
        c = self.chunker()
        chunks = c.chunk("D", "p", segs(parts))
        text, owners = TC.document_text(segs(parts))
        self.assertEqual(text, "\n".join(parts))
        for ch, w in zip(chunks, c.windows(text)):
            self.assertEqual(ch.text, text[w.start:w.end].strip())
            want = sorted(set(owners[w.start:w.end]))
            self.assertEqual(ch.locators, [{"block_ordinal": i, "page": 1} for i in want])
            self.assertEqual(ch.document_id, "D")
        covered = set()
        for w in c.windows(text):
            covered |= set(range(w.start, w.end))
        self.assertTrue(all(i in covered for i, ch in enumerate(text) if not ch.isspace()))

    def test_deterministic_ids_and_hash(self):
        parts = [" ".join(f"x{i}" for i in range(25))]
        a = [x.chunk_id for x in self.chunker().chunk("D", "p", segs(parts))]
        b = [x.chunk_id for x in self.chunker().chunk("D", "p", segs(parts))]
        c = [x.chunk_id for x in self.chunker(overlap=4).chunk("D", "p", segs(parts))]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertEqual(len(set(a)), len(a))
        self.assertNotEqual(TC.TokenWindowConfig().config_hash, TC.TokenWindowConfig(overlap_tokens=32).config_hash)

    def test_overlap_must_be_smaller(self):
        with self.assertRaises(ValueError):
            TC.TokenWindowConfig(max_input_tokens=12, overlap_tokens=10)

    @unittest.skipUnless(os.environ.get("SL26_BGE_TOKENIZER"), "pinned BGE-M3 tokenizer not provided")
    def test_real_tokenizer_vietnamese(self):
        from transformers import AutoTokenizer
        tok = AutoTokenizer.from_pretrained(os.environ["SL26_BGE_TOKENIZER"], local_files_only=True)
        para = "Sinh viên được xét học bổng khuyến khích học tập khi đạt điểm trung bình tích lũy từ 3,2 trở lên; "
        parts = [para * 40, "Bảng 1: Mức học bổng — loại Xuất sắc, Giỏi, Khá. ", para * 25]
        c = TC.TokenWindowChunker(TC.TokenWindowConfig(), tok)
        chunks = c.chunk("DOC-VI", "p", segs(parts))
        text, _ = TC.document_text(segs(parts))
        ws = [w for w in c.windows(text) if text[w.start:w.end].strip()]
        self.assertGreater(len(chunks), 2)
        for ch, w in zip(chunks, ws):
            n = len(tok(ch.text, add_special_tokens=True, truncation=False)["input_ids"])
            self.assertEqual(n, w.input_tokens)
            self.assertLessEqual(n, 512)
            self.assertIn(ch.text, text)
        for a, b in zip(ws, ws[1:]):
            self.assertEqual(a.last_token - b.first_token, 64)


H = "a" * 64


def pin(obj, sha=H, gen=1796000000000001, size=10):
    return {"object": obj, "generation": gen, "sha256": sha, "bytes": size}


def chunk_rows():
    c = TC.TokenWindowChunker(TC.TokenWindowConfig(max_input_tokens=12, overlap_tokens=3), WordTokenizer())
    rows = []
    for d in ("D1", "D2"):
        text_parts = [" ".join(f"{d}w{i}" for i in range(20))]
        ws = c.windows(TC.document_text(segs(text_parts))[0])
        for ch, w in zip(c.chunk(d, "pkey", segs(text_parts)), ws):
            rows.append({**ch.to_json(), "char_start": w.start, "char_end": w.end, "input_tokens": w.input_tokens})
    return rows, c.config.config_hash


def chunk_bytes(rows):
    return b"".join(canonical_json(r) + b"\n" for r in rows)


def expect_for(rows, chunking_hash, data):
    ids = sorted(r["chunk_id"] for r in rows)
    return {"chunks": len(rows), "chunks_jsonl_sha256": hashlib.sha256(data).hexdigest(),
            "chunk_ids_sha256": hashlib.sha256(canonical_json(ids)).hexdigest(), "chunking_hash": chunking_hash,
            "documents": len({r["document_id"] for r in rows}), "max_input_tokens": 512, "pipeline_config_hash": H,
            "queries": 73, "queries_sha256": H, "queries_qids_sha256": H}


class ChunkSetTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.rows, self.h = chunk_rows()
        self.dir = Path(tempfile.mkdtemp())

    def check(self, rows, expect=None):
        data = chunk_bytes(rows)
        (self.dir / "chunks.jsonl").write_bytes(data)
        e = expect or expect_for(rows, self.h, data)
        return RP.load_chunk_set(self.dir / "chunks.jsonl", e)

    def test_valid(self):
        self.assertEqual(len(self.check(self.rows)), len(self.rows))

    def denied(self, rows, code, expect=None):
        with self.assertRaises(RP.RPDenied) as cm:
            self.check(rows, expect)
        self.assertEqual(cm.exception.code, code)

    def test_tampered_text(self):
        bad = copy.deepcopy(self.rows)
        bad[1]["text"] += " x"
        self.denied(bad, "DENY_CHUNK_TEXT")

    def test_text_hash_and_id_consistent(self):
        bad = copy.deepcopy(self.rows)
        bad[1]["text"] += " x"
        bad[1]["text_sha256"] = hashlib.sha256(bad[1]["text"].encode()).hexdigest()
        self.denied(bad, "DENY_CHUNK_ID")

    def test_locator_change_changes_id(self):
        bad = copy.deepcopy(self.rows)
        bad[0]["locators"] = [{"block_ordinal": 9, "page": 1}]
        self.denied(bad, "DENY_CHUNK_ID")

    def test_order(self):
        bad = copy.deepcopy(self.rows)
        bad[0], bad[1] = bad[1], bad[0]
        self.denied(bad, "DENY_CHUNK_ORDER")

    def test_schema(self):
        bad = copy.deepcopy(self.rows)
        bad[0]["extra"] = 1
        self.denied(bad, "DENY_CHUNK_SCHEMA")

    def test_digest_and_set(self):
        data = chunk_bytes(self.rows)
        e = expect_for(self.rows, self.h, data)
        self.denied(self.rows, "DENY_CHUNKS_SHA256", {**e, "chunks_jsonl_sha256": H})
        self.denied(self.rows, "DENY_CHUNK_SET", {**e, "documents": 3})
        self.denied(self.rows, "DENY_CHUNK_TEXT", {**e, "chunking_hash": H})


def dense_row(qid, ids, docs, scores=None):
    s = scores or [1.0 - i / 100 for i in range(50)]
    top = [{"chunk_id": c, "document_id": docs[c], "cosine": v} for c, v in zip(ids, s)]
    return {"qid": qid, "status": "OK", "retrieval_mode": "dense", "chunk_top50": top, "chunk_top10": top[:10]}


class DenseOutputTests(unittest.TestCase):
    def setUp(self):
        self.ids = [f"c{i:03d}" for i in range(60)]
        self.docs = {c: f"D{i % 7}" for i, c in enumerate(self.ids)}
        self.qids = [f"Q{i:02d}" for i in range(73)]
        self.digest = hashlib.sha256("\n".join(sorted(self.qids)).encode()).hexdigest()

    def data(self, rows):
        return b"".join(json.dumps(r).encode() + b"\n" for r in rows)

    def rows(self):
        return [dense_row(q, self.ids[:50], self.docs) for q in self.qids]

    def test_valid(self):
        self.assertEqual(RP.dense_output_problems(self.data(self.rows()), self.digest, self.docs), [])

    def test_tie_order(self):
        rows = self.rows()
        s = [1.0 - i / 100 for i in range(50)]
        s[3] = s[4]
        rows[0] = dense_row(self.qids[0], self.ids[:3] + [self.ids[4], self.ids[3]] + self.ids[5:50], self.docs, s)
        self.assertTrue(RP.dense_output_problems(self.data(rows), self.digest, self.docs))

    def test_membership_and_rerank_key(self):
        rows = self.rows()
        rows[1]["chunk_top50"][0]["document_id"] = "OTHER"
        rows[1]["chunk_top10"] = rows[1]["chunk_top50"][:10]
        rows[2]["rerank"] = {}
        p = RP.dense_output_problems(self.data(rows), self.digest, self.docs)
        self.assertTrue(any("membership" in x for x in p) and any("candidates" in x for x in p))

    def test_missing_query(self):
        self.assertTrue(RP.dense_output_problems(self.data(self.rows()[:-1]), self.digest, self.docs))


def tok_config():
    import cloud_smoke as CS
    mid, rev = RP.BGE_M3
    models = {mid: {"revision": rev, "manifest": pin(f"models/{mid}/{rev}/MANIFEST.json"),
                    "files": {n: pin(f"models/{mid}/{rev}/{n}", sha=v[1]) for n, v in CS.BGE_M3["files"].items()}}}
    inputs = {n: pin(o) for n, o in RP.INPUTS.items()}
    return {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
            "output_prefix": RP.OUTPUT_PREFIX, "lineage": {"scientific_design": "B-R5", "official": False},
            "inputs": inputs, "models": models, "profile": dict(RP.PROFILE),
            "source": {"commit": "0" * 40, "image": "r/i@sha256:" + "1" * 64},
            "expect": {"chunks": 293, "chunks_jsonl_sha256": H, "chunk_ids_sha256": H, "chunking_hash": H, "documents": 105,
                       "max_input_tokens": 512, "pipeline_config_hash": H, "queries": 73, "queries_sha256": H,
                       "queries_qids_sha256": H}}


class Tok512ConfigTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual((RP.EXPERIMENT, RP.KIND, RP.RERANK_DEPTH), ("E041R-RP1-TOK512", "chunking", None))
        self.assertEqual((RP.PROFILE["task_timeout_s"], RP.PROFILE["budget_usd"], RP.PROFILE["max_retries"]), (1800, 0.40, 0))
        self.assertEqual(RP.OUTPUT_PREFIX, "research-runs/GCP_RESEARCH_RP1/E041R-RP1-TOK512/")
        self.assertEqual(set(RP.model_objects()), {"BAAI/bge-m3"})
        self.assertEqual(set(RP.INPUTS), {"chunks.jsonl", "pipeline.json", "queries.jsonl"})
        for k in ("write_historical_namespace", "write_historical_namespace_E041R-RP1-D30", "read_corpus_manifest",
                  "read_parent_dump"):
            self.assertIn(k, RP.PROBES)
        self.assertFalse(any("db.dump" in o or o.startswith("corpus/") for o in RP.allowed_objects()))

    def test_config(self):
        self.assertEqual(RP.config_problems(tok_config()), [])
        for fn in (lambda c: c["lineage"].update(scientific_design="E041R"),
                   lambda c: c["expect"].update(documents=104),
                   lambda c: c["expect"].update(max_input_tokens=8192),
                   lambda c: c["profile"].update(task_timeout_s=3600),
                   lambda c: c["inputs"]["chunks.jsonl"].update(sha256="b" * 64),
                   lambda c: c["models"].update({"BAAI/bge-reranker-v2-m3": {}})):
            c = tok_config()
            fn(c)
            self.assertTrue(RP.config_problems(c))

    def test_rerank_registry_unchanged(self):
        d30 = load_rp("E041R-RP1-D30")
        self.assertEqual((d30.KIND, d30.RERANK_DEPTH, d30.PROFILE["task_timeout_s"]), ("rerank", 30, 2700))
        self.assertEqual([k for k in d30.PROBES if k.startswith("write_historical")], ["write_historical_namespace"])
        self.assertNotIn("read_corpus_manifest", d30.PROBES)
        self.assertIn("parent/db.dump", d30.INPUTS)


if __name__ == "__main__":
    unittest.main()
