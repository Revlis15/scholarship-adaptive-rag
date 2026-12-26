"""GCP_RESEARCH_RP1 research profile: configuration, scope probes, staging, output integrity (no network, no models)."""

import copy
import hashlib
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cloud_smoke as CS  # noqa: E402
import reranker as RR  # noqa: E402
import research_rp as RP  # noqa: E402

H = "a" * 64


def pin(obj, sha=H, gen=1796000000000001, size=10):
    return {"object": obj, "generation": gen, "sha256": sha, "bytes": size}


def valid_config():
    hashes = RP.expected_file_hashes()
    models = {}
    for mid, m in RP.model_objects().items():
        models[mid] = {"revision": m["revision"], "manifest": pin(m["manifest"]),
                       "files": {n: pin(o, hashes[mid][n]) for n, o in m["files"].items()}}
    return {"schema": RP.CONFIG_SCHEMA, "series": RP.SERIES, "experiment": RP.EXPERIMENT, "bucket": RP.BUCKET,
            "output_prefix": RP.OUTPUT_PREFIX, "lineage": {"scientific_design": "E041R", "official": False},
            "profile": dict(RP.PROFILE), "source": {"commit": "0" * 40, "image": "x/research-cpu-v1@sha256:" + "b" * 64},
            "inputs": {n: pin(o, "c" * 64 if n == "queries.jsonl" else ("d" * 64 if n == "parent/checkpoint.json" else H))
                       for n, o in RP.INPUTS.items()},
            "models": models,
            "expect": {"index_id": "i", "index_identity": H, "binding_sha256": H, "member_digest": H, "content_digest": H,
                       "chunks": 438, "pipeline_config_hash": H, "manifest_sha256": H, "checkpoint_json_sha256": "d" * 64,
                       "queries": 73, "queries_sha256": "c" * 64, "queries_qids_sha256": H, "spec_sha256": RR.SPEC_SHA256}}


class ConfigTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(RP.config_problems(valid_config()), [])

    def mutated(self, fn):
        c = valid_config()
        fn(c)
        return RP.config_problems(c)

    def test_labelled_queries_object_refused(self):
        def f(c):
            c["inputs"]["queries.jsonl"]["object"] = "queries/e000-dev/queries.jsonl"
        self.assertTrue(any("queries.jsonl" in x for x in self.mutated(f)))

    def test_extra_input_refused(self):
        self.assertIn("config: input set", self.mutated(lambda c: c["inputs"].update({"qrels.json": pin("gold/qrels.json")})))

    def test_model_hash_differs_from_image(self):
        def f(c):
            c["models"]["BAAI/bge-reranker-v2-m3"]["files"]["model.safetensors"]["sha256"] = "e" * 64
        self.assertTrue(any("differs from the image pin" in x for x in self.mutated(f)))

    def test_model_revision(self):
        self.assertTrue(self.mutated(lambda c: c["models"]["BAAI/bge-m3"].update(revision="0" * 40)))

    def test_official_lineage_refused(self):
        self.assertIn("config: lineage", self.mutated(lambda c: c["lineage"].update(official=True)))

    def test_profile_and_budget_fixed(self):
        self.assertIn("config: profile", self.mutated(lambda c: c["profile"].update(memory="32Gi")))
        self.assertIn("config: profile", self.mutated(lambda c: c["profile"].update(budget_usd=2.0)))
        self.assertIn("config: profile", self.mutated(lambda c: c["profile"].update(max_retries=1)))

    def test_spec_and_counts(self):
        self.assertIn("config: expect constants", self.mutated(lambda c: c["expect"].update(spec_sha256=H)))
        self.assertIn("config: expect constants", self.mutated(lambda c: c["expect"].update(queries=72)))

    def test_digest_consistency(self):
        self.assertIn("config: queries digest", self.mutated(lambda c: c["expect"].update(queries_sha256=H)))

    def test_bad_generation(self):
        self.assertTrue(self.mutated(lambda c: c["inputs"]["parent/db.dump"].update(generation=0)))
        self.assertTrue(self.mutated(lambda c: c["inputs"]["parent/db.dump"].update(generation=True)))

    def test_output_prefix(self):
        self.assertIn("config: output_prefix", self.mutated(lambda c: c.update(output_prefix="evidence/exp/e041r/")))

    def test_smoke_pins_accepted_by_cloud_smoke(self):
        items = CS.plan(RP.smoke_pins(valid_config()))
        self.assertEqual(len(items), len(RR.FILES) + 1 + len(CS.BGE_M3["files"]) + 1)

    def test_allowed_objects_exclude_protected(self):
        names = RP.allowed_objects()
        self.assertFalse(any(n.startswith(("queries/", "corpus/", "eval-probe/")) for n in names))
        self.assertNotIn(RP.PARENT_PREFIX + "allowlist.signed.json", names)


class Forbidden(Exception):
    code = 403


class FakeBlob:
    def __init__(self, store, name, generation=None):
        self.store, self.name = store, name
        data = store.get(name)
        self.generation = generation if data else None
        self.size = len(data[1]) if data else None

    def download_to_filename(self, path, **kw):
        Path(path).write_bytes(self.store[self.name][1])


class FakeBucket:
    def __init__(self, objects):
        self.objects = objects  # name -> (generation, bytes)

    def get_blob(self, name, generation=None, **kw):
        g, _ = self.objects.get(name, (None, None))
        if g is None or g != generation:
            return None
        b = FakeBlob(self.objects, name, g)
        return b


class StagingTests(unittest.TestCase):
    def setUp(self):
        self.data = b"pipeline bytes"
        self.obj = RP.PIPELINE_OBJECT
        self.bucket = FakeBucket({self.obj: (7, self.data)})
        self.tmp = Path(tempfile.mkdtemp())

    def good(self):
        return {"object": self.obj, "generation": 7, "sha256": hashlib.sha256(self.data).hexdigest(), "bytes": len(self.data)}

    def test_exact_pin_staged(self):
        r = RP.stage_object(self.bucket, self.good(), self.tmp / "p.json", 1e12)
        self.assertEqual(r["generation"], 7)
        self.assertEqual((self.tmp / "p.json").read_bytes(), self.data)

    def test_wrong_generation(self):
        with self.assertRaises(RP.RPDenied) as e:
            RP.stage_object(self.bucket, {**self.good(), "generation": 8}, self.tmp / "p.json", 1e12)
        self.assertEqual(e.exception.code, "DENY_STAGE_PIN")

    def test_wrong_sha(self):
        with self.assertRaises(RP.RPDenied) as e:
            RP.stage_object(self.bucket, {**self.good(), "sha256": H}, self.tmp / "p.json", 1e12)
        self.assertEqual(e.exception.code, "DENY_STAGE_SHA256")

    def test_object_not_approved(self):
        with self.assertRaises(RP.RPDenied) as e:
            RP.stage_object(self.bucket, {**self.good(), "object": "queries/e000-dev/queries.jsonl"}, self.tmp / "q", 1e12)
        self.assertEqual(e.exception.code, "DENY_OBJECT_NOT_APPROVED")

    def test_deadline(self):
        with self.assertRaises(RP.RPDenied) as e:
            RP.stage_object(self.bucket, self.good(), self.tmp / "p.json", 0)
        self.assertEqual(e.exception.code, "DENY_STAGE_DEADLINE")


class ProbeAndPublishTests(unittest.TestCase):
    def test_probe_classification(self):
        def raise_(e):
            raise e
        self.assertEqual(RP.classify_probe(lambda: raise_(Forbidden())), "DENIED_403")
        self.assertEqual(RP.classify_probe(lambda: None), "ALLOWED")
        self.assertTrue(RP.classify_probe(lambda: raise_(KeyError())).startswith("ERROR_"))

    def test_probe_set_covers_labels_and_gold(self):
        targets = " ".join(t for _, t in RP.PROBES.values())
        for needle in ("queries/e000-dev", "eval-probe", "GOLD_SYNC", "gold", "trusted_keys"):
            self.assertIn(needle, targets)

    def test_publish_prefix_guard(self):
        with self.assertRaises(RP.RPDenied):
            RP.publish(None, {}, "evidence/exp/e041r/x/")
        with self.assertRaises(RP.RPDenied):
            RP.publish(None, {}, RP.OUTPUT_PREFIX + "../x/")


def row(qid, ids, scores=None, cut=None, depth=50):
    top = [{"chunk_id": c, "document_id": "D", "cosine": 1.0 - i / 100} for i, c in enumerate(ids)]
    order = sorted(range(depth), key=lambda i: (-(scores or [0.0] * 50)[i], i))
    t = [{"chunk_id": ids[i], "rerank_score": (scores or [0.0] * 50)[i], "dense_rank": i + 1, "document_id": "D"} for i in order]
    t += [{"chunk_id": ids[i], "dense_rank": i + 1, "document_id": "D"} for i in range(depth, 50)]
    rr = {"spec_sha256": RR.SPEC_SHA256, "chunk_top50": t, "chunk_top10": t[:cut or 10], "pairs": depth}
    if depth != 50:
        rr["candidate_depth"] = depth
    return {"qid": qid, "status": "OK", "chunk_top50": top, "chunk_top10": top[:10], "rerank": rr}


class OutputTests(unittest.TestCase):
    def rankings(self, rows):
        return ("\n".join(json.dumps(r) for r in rows) + "\n").encode()

    def setUp(self):
        self.qids = [f"Q{i:02d}" for i in range(73)]
        self.digest = hashlib.sha256("\n".join(sorted(self.qids)).encode()).hexdigest()
        self.ids = [f"c{i:02d}" for i in range(50)]

    def test_valid(self):
        rows = [row(q, self.ids, [float(i % 7) for i in range(50)]) for q in self.qids]
        self.assertEqual(RP.output_problems(self.rankings(rows), self.digest), [])

    def test_missing_query(self):
        rows = [row(q, self.ids) for q in self.qids[:-1]]
        self.assertTrue(RP.output_problems(self.rankings(rows), self.digest))

    def test_candidate_substitution(self):
        rows = [row(q, self.ids) for q in self.qids]
        rows[3]["rerank"]["chunk_top50"][0]["chunk_id"] = "zz"
        self.assertTrue(any("candidates" in p for p in RP.output_problems(self.rankings(rows), self.digest)))

    def test_top10_prefix(self):
        rows = [row(q, self.ids) for q in self.qids]
        rows[5] = row(self.qids[5], self.ids, cut=9)
        self.assertTrue(any("top10" in p for p in RP.output_problems(self.rankings(rows), self.digest)))

    def test_non_finite(self):
        data = self.rankings([row(q, self.ids) for q in self.qids]).replace(b'"rerank_score": 0.0', b'"rerank_score": NaN', 1)
        self.assertTrue(RP.output_problems(data, self.digest))

    def test_depth30_valid_and_no_invented_scores(self):
        rows = [row(q, self.ids, [float(i % 7) for i in range(50)], depth=30) for q in self.qids]
        self.assertEqual(RP.output_problems(self.rankings(rows), self.digest, depth=30), [])
        self.assertTrue(RP.output_problems(self.rankings(rows), self.digest, depth=50))  # D30 rows are not R50 rows
        bad = [row(q, self.ids, depth=30) for q in self.qids]
        bad[0]["rerank"]["chunk_top50"][40]["rerank_score"] = 0.0  # a score on a candidate that was never reranked
        self.assertTrue(any("dense tail" in p for p in RP.output_problems(self.rankings(bad), self.digest, depth=30)))
        bad = [row(q, self.ids, depth=30) for q in self.qids]
        t = bad[1]["rerank"]["chunk_top50"]
        t[30], t[31] = t[31], t[30]  # tail must keep dense order
        self.assertTrue(any("dense tail" in p for p in RP.output_problems(self.rankings(bad), self.digest, depth=30)))
        bad = [row(q, self.ids, depth=30) for q in self.qids]
        t = bad[2]["rerank"]["chunk_top50"]
        t[0], t[35] = t[35], t[0]  # a dense-31..50 candidate promoted into the reranked head
        self.assertTrue(RP.output_problems(self.rankings(bad), self.digest, depth=30))

    def test_experiment_registry(self):
        import os
        import subprocess
        code = ("import json,research_rp as R;print(json.dumps([R.EXPERIMENT,R.RERANK_DEPTH,R.PROFILE,R.OUTPUT_PREFIX,"
                "R.CONFIG_OBJECT,'write_historical_namespace' in R.PROBES]))")
        env = {**os.environ, "RP_EXPERIMENT": "E041R-RP1-D30", "PYTHONDONTWRITEBYTECODE": "1"}
        out = json.loads(subprocess.run([sys.executable, "-c", code], cwd=str(Path(RP.__file__).parent), env=env,
                                        capture_output=True, text=True, check=True).stdout)
        self.assertEqual(out[:2], ["E041R-RP1-D30", 30])
        self.assertEqual(out[2]["task_timeout_s"], 2700)
        self.assertEqual(out[2]["budget_usd"], 0.70)
        self.assertEqual(out[3], "research-runs/GCP_RESEARCH_RP1/E041R-RP1-D30/")
        self.assertEqual(out[4], "research-runs/config/E041R-RP1-D30.config.json")
        self.assertTrue(out[5])
        self.assertEqual((RP.EXPERIMENT, RP.RERANK_DEPTH, RP.PROFILE["task_timeout_s"]), ("E041R-RP1", 50, 4800))
        env["RP_EXPERIMENT"] = "E041R-RP1-D99"
        self.assertNotEqual(subprocess.run([sys.executable, "-c", "import research_rp"], cwd=str(Path(RP.__file__).parent),
                                           env=env, capture_output=True).returncode, 0)

    def test_padded_tokens(self):
        self.assertEqual(RP.padded_tokens([10, 600, 20, 30, 5], 4, 512), 512 * 4 + 5)
        self.assertEqual(RP.padded_tokens([100] * 50, 4, 512), 100 * 50)
        self.assertTrue(math.isfinite(RP.padded_tokens([1] * 50)))


if __name__ == "__main__":
    unittest.main()
