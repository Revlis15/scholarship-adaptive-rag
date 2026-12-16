"""Preprocessing Phase 1 (RP1-PP-P01 ... RP1-PP-P06, kind "chunking"): registry, per-arm chunk object, exact truncation
allowance, separate namespaces. research_rp is loaded under its own name per experiment; the other experiments are
unaffected (B-R5 TOK512 keeps a zero truncation allowance)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_br5_tok512 import H, load_rp, pin  # noqa: E402

ARMS = {"P01": 1, "P02": 2, "P02P": 1, "P03": 1, "P06": 2}


def pp_config(rp):
    import cloud_smoke as CS
    mid, rev = rp.BGE_M3
    models = {mid: {"revision": rev, "manifest": pin(f"models/{mid}/{rev}/MANIFEST.json"),
                    "files": {n: pin(f"models/{mid}/{rev}/{n}", sha=v[1]) for n, v in CS.BGE_M3["files"].items()}}}
    return {"schema": rp.CONFIG_SCHEMA, "series": rp.SERIES, "experiment": rp.EXPERIMENT, "bucket": rp.BUCKET,
            "output_prefix": rp.OUTPUT_PREFIX, "lineage": {"scientific_design": "PP-PHASE1", "official": False},
            "inputs": {n: pin(o) for n, o in rp.INPUTS.items()}, "models": models, "profile": dict(rp.PROFILE),
            "source": {"commit": "0" * 40, "image": "r/i@sha256:" + "1" * 64},
            "expect": {"chunks": 438, "chunks_jsonl_sha256": H, "chunk_ids_sha256": H, "chunking_hash": H, "documents": 105,
                       "max_input_tokens": 512, "pipeline_config_hash": H, "queries": 73, "queries_sha256": H,
                       "queries_qids_sha256": H}}


class PPRegistryTests(unittest.TestCase):
    def test_arms(self):
        for arm, t in ARMS.items():
            rp = load_rp(f"RP1-PP-{arm}")
            self.assertEqual((rp.KIND, rp.TRUNCATED_INPUTS, rp.SCIENTIFIC_DESIGN), ("chunking", t, "PP-PHASE1"))
            self.assertEqual(rp.CHUNKS_OBJECT, f"research-runs/inputs/pp-{arm.lower()}-chunks-v2.jsonl")
            self.assertEqual(rp.OUTPUT_PREFIX, f"research-runs/GCP_RESEARCH_RP1/RP1-PP-{arm}/")
            self.assertEqual((rp.PROFILE["cpu"], rp.PROFILE["memory"], rp.PROFILE["max_retries"], rp.PROFILE["task_timeout_s"]),
                             ("8", "16Gi", 0, 1800))
            self.assertEqual(set(rp.INPUTS), {"chunks.jsonl", "pipeline.json", "queries.jsonl"})
            self.assertEqual(set(rp.model_objects()), {"BAAI/bge-m3"})
            # every earlier namespace (incl. the earlier PP arms) must stay unwritable for this experiment
            self.assertIn("write_historical_namespace_E041R-RP1-TOK512-D30", rp.PROBES)
            self.assertIn("read_parent_dump", rp.PROBES)
            self.assertEqual(rp.config_problems(pp_config(rp)), [])

    def test_config_lineage_and_object(self):
        rp = load_rp("RP1-PP-P02")
        c = pp_config(rp)
        c["lineage"]["scientific_design"] = "B-R5"
        self.assertTrue(rp.config_problems(c))
        c = pp_config(rp)
        c["inputs"]["chunks.jsonl"]["object"] = "research-runs/inputs/pp-p02p-chunks-v2.jsonl"  # placebo set under P02
        self.assertTrue(rp.config_problems(c))

    def test_token_gate_exact_allowance(self):
        rp = load_rp("RP1-PP-P02")  # allowance 2
        rows = [{"input_tokens": n} for n in (100, 600, 513, 512)]
        self.assertEqual(rp.token_gate([100, 600, 513, 512], rows, 512), 2)
        self.assertIsNone(rp.token_gate([100, 600, 500, 512], [{"input_tokens": n} for n in (100, 600, 500, 512)], 512))
        self.assertIsNone(rp.token_gate([100, 600, 513, 513], [{"input_tokens": n} for n in (100, 600, 513, 513)], 512))
        self.assertIsNone(rp.token_gate([101, 600, 513, 512], rows, 512))  # count differs from the pinned input_tokens

    def test_tok512_unchanged(self):
        tok = load_rp("E041R-RP1-TOK512")
        self.assertEqual((tok.TRUNCATED_INPUTS, tok.SCIENTIFIC_DESIGN, tok.CHUNKS_OBJECT),
                         (0, "B-R5", "research-runs/inputs/br5-tok512-chunks-v1.jsonl"))
        self.assertIsNone(tok.token_gate([513], [{"input_tokens": 513}], 512))
        self.assertNotIn("write_historical_namespace_RP1-PP-P01", tok.PROBES)


if __name__ == "__main__":
    unittest.main()
