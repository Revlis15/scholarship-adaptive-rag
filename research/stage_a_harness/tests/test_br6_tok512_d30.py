"""B-R6 (E041R-RP1-TOK512-D30, cell C11): R30 on the verified B-R5 TOK512 dense top-50 (kind "chunk_rerank").

research_rp is loaded under its own name with RP_EXPERIMENT=E041R-RP1-TOK512-D30 so the other experiments are unaffected.
The full run (real chunk set, real B-R5 rankings, scorer injected) is exercised in the container integration test.
"""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_br5_tok512 import H, chunk_bytes, chunk_rows, dense_row, load_rp, pin  # noqa: E402

RP = load_rp("E041R-RP1-TOK512-D30")


def c11_row(qid, ids, docs, k=30):
    d = dense_row(qid, ids, docs)
    head = [{"chunk_id": c, "rerank_score": float(-i), "dense_rank": i + 1, "document_id": docs[c]} for i, c in enumerate(ids[:k])]
    head = sorted(head, key=lambda x: (-x["rerank_score"], x["dense_rank"]))
    tail = [{"chunk_id": c, "dense_rank": i + 1, "document_id": docs[c]} for i, c in enumerate(ids) if i >= k]
    t = head + tail
    import reranker as RR
    return {**d, "rerank": {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": t, "chunk_top10": t[:10], "candidate_depth": k,
                            "pairs": k, "pairs_truncated": 0, "ties": 0, "membership_sha256": H, "timing": {}}}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.ids = [f"c{i:03d}" for i in range(60)]
        self.docs = {c: f"D{i % 7}" for i, c in enumerate(self.ids)}
        self.qids = [f"Q{i:02d}" for i in range(73)]
        self.digest = hashlib.sha256("\n".join(sorted(self.qids)).encode()).hexdigest()
        self.dense = [dense_row(q, self.ids[:50], self.docs) for q in self.qids]

    @staticmethod
    def data(rows):
        return b"".join(json.dumps(r).encode() + b"\n" for r in rows)


class ReplayTests(Fixture):
    def test_valid_output(self):
        out = [c11_row(q, self.ids[:50], self.docs) for q in self.qids]
        self.assertEqual(RP.output_problems(self.data(out), self.digest), [])
        self.assertEqual(RP.replay_problems(self.data(out), self.data(self.dense), self.docs), [])

    def test_control_must_equal_b_r5_dense(self):
        out = [c11_row(q, self.ids[:50], self.docs) for q in self.qids]
        out[5]["chunk_top50"][0]["cosine"] = 0.5
        self.assertTrue(RP.replay_problems(self.data(out), self.data(self.dense), self.docs))

    def test_foreign_chunk_set_rejected(self):
        out = [c11_row(q, self.ids[:50], self.docs) for q in self.qids]
        out[7]["rerank"]["chunk_top50"][0]["chunk_id"] = "e004m-chunk"  # a chunk outside the TOK512 set
        p = RP.replay_problems(self.data(out), self.data(self.dense), self.docs)
        self.assertTrue(any("membership" in x for x in p))

    def test_depth_30_invariants(self):
        out = [c11_row(q, self.ids[:50], self.docs) for q in self.qids]
        bad = copy.deepcopy(out)
        bad[0]["rerank"]["chunk_top50"][30]["rerank_score"] = 1.0  # a tail entry with an invented score
        self.assertTrue(RP.output_problems(self.data(bad), self.digest))
        bad = copy.deepcopy(out)
        bad[1]["rerank"]["pairs"] = 50
        self.assertTrue(RP.output_problems(self.data(bad), self.digest))
        bad = [c11_row(q, self.ids[:50], self.docs, k=50) for q in self.qids]
        self.assertTrue(RP.output_problems(self.data(bad), self.digest))


class DenseInputTests(Fixture):
    def test_digest_and_structure(self):
        d = Path(tempfile.mkdtemp())
        data = self.data(self.dense)
        (d / "dense.jsonl").write_bytes(data)
        e = {"dense_rankings_sha256": hashlib.sha256(data).hexdigest(), "queries_qids_sha256": self.digest, "queries": 73}
        self.assertEqual(len(RP.load_dense_input(d / "dense.jsonl", e, self.docs)), 73)
        with self.assertRaises(RP.RPDenied) as cm:
            RP.load_dense_input(d / "dense.jsonl", {**e, "dense_rankings_sha256": H}, self.docs)
        self.assertEqual(cm.exception.code, "DENY_DENSE_SHA256")
        other = {**self.docs, self.ids[0]: "ELSEWHERE"}  # rankings not of this chunk set
        with self.assertRaises(RP.RPDenied) as cm:
            RP.load_dense_input(d / "dense.jsonl", e, other)
        self.assertEqual(cm.exception.code, "DENY_DENSE_INPUT")


def c11_config():
    import reranker as RR
    mid, rev = RP.RERANKER
    models = {mid: {"revision": rev, "manifest": pin(f"models/{mid}/{rev}/MANIFEST.json"),
                    "files": {n: pin(f"models/{mid}/{rev}/{n}", sha=v) for n, v in RR.FILES.items()}}}
    return {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
            "output_prefix": RP.OUTPUT_PREFIX, "lineage": {"scientific_design": "B-R6", "official": False},
            "inputs": {n: pin(o) for n, o in RP.INPUTS.items()}, "models": models, "profile": dict(RP.PROFILE),
            "source": {"commit": "0" * 40, "image": "r/i@sha256:" + "1" * 64},
            "expect": {"chunks": 293, "chunks_jsonl_sha256": H, "chunk_ids_sha256": H, "chunking_hash": H, "documents": 105,
                       "dense_rankings_sha256": H, "dense_execution": "sl-research-rp-vq2qv", "queries": 73,
                       "queries_sha256": H, "queries_qids_sha256": H, "spec_sha256": RR.SPEC_SHA256}}


class C11ConfigTests(unittest.TestCase):
    def test_registry(self):
        self.assertEqual((RP.KIND, RP.RERANK_DEPTH, RP.SCIENTIFIC_DESIGN), ("chunk_rerank", 30, "B-R6"))
        self.assertEqual((RP.PROFILE["task_timeout_s"], RP.PROFILE["budget_usd"], RP.PROFILE["max_retries"]), (3240, 0.70, 0))
        self.assertEqual(RP.OUTPUT_PREFIX, "research-runs/GCP_RESEARCH_RP1/E041R-RP1-TOK512-D30/")
        self.assertEqual(set(RP.model_objects()), {"BAAI/bge-reranker-v2-m3"})
        self.assertEqual(RP.INPUTS["dense_rankings.jsonl"],
                         "research-runs/GCP_RESEARCH_RP1/E041R-RP1-TOK512/main/sl-research-rp-vq2qv/rankings.jsonl")
        self.assertIn("write_historical_namespace_E041R-RP1-TOK512", RP.PROBES)
        self.assertIn("read_parent_dump", RP.PROBES)
        self.assertFalse(any("db.dump" in o or o.startswith("corpus/") for o in RP.allowed_objects()))
        self.assertTrue(RP.OUTPUT_PREFIX.startswith("research-runs/GCP_RESEARCH_RP1/E041R-RP1-TOK512-D30/"))
        self.assertFalse(RP.INPUTS["dense_rankings.jsonl"].startswith(RP.OUTPUT_PREFIX))

    def test_config(self):
        self.assertEqual(RP.config_problems(c11_config()), [])
        for fn in (lambda c: c["lineage"].update(scientific_design="B-R5"),
                   lambda c: c["expect"].update(dense_execution="other"),
                   lambda c: c["expect"].update(spec_sha256=H),
                   lambda c: c["profile"].update(task_timeout_s=3600),
                   lambda c: c["inputs"]["dense_rankings.jsonl"].update(sha256="b" * 64),
                   lambda c: c["models"].update({"BAAI/bge-m3": {}})):
            c = c11_config()
            fn(c)
            self.assertTrue(RP.config_problems(c))

    def test_other_experiments_unchanged(self):
        tok = load_rp("E041R-RP1-TOK512")
        d30 = load_rp("E041R-RP1-D30")
        self.assertEqual((tok.KIND, tok.PROFILE["task_timeout_s"], d30.KIND, d30.RERANK_DEPTH), ("chunking", 1800, "rerank", 30))
        self.assertNotIn("dense_rankings.jsonl", tok.INPUTS)
        self.assertNotIn("write_historical_namespace_E041R-RP1-TOK512", tok.PROBES)


class ChunkSetReuse(unittest.TestCase):
    def test_chunk_set_gate_is_shared(self):
        rows, h = chunk_rows()
        d = Path(tempfile.mkdtemp())
        data = chunk_bytes(rows)
        (d / "c.jsonl").write_bytes(data)
        from sarag.contracts.ids import canonical_json
        e = {"chunks": len(rows), "chunks_jsonl_sha256": hashlib.sha256(data).hexdigest(),
             "chunk_ids_sha256": hashlib.sha256(canonical_json(sorted(r["chunk_id"] for r in rows))).hexdigest(),
             "chunking_hash": h, "documents": 2}
        self.assertEqual(len(RP.load_chunk_set(d / "c.jsonl", e)), len(rows))


if __name__ == "__main__":
    unittest.main()
