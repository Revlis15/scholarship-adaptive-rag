"""cloud_smoke.py (acceptance §12) with fake storage, fake models and fake cgroup files: pin validation before any storage
request, exact-generation staging, co-resident status aggregation, memory headroom, missing receipts. No cloud, no model.

Run: python -m unittest tests.test_cloud_smoke -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Evidence: $CLOUD_SMOKE_EVIDENCE.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import cloud_smoke as CS  # noqa: E402
import reranker as RR  # noqa: E402

EVIDENCE: list[dict] = []


def note(case, **kw):
    EVIDENCE.append({"case": case, **kw})


def tearDownModule():
    out = os.environ.get("CLOUD_SMOKE_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-cloud-smoke-test-evidence-v1", "cases": EVIDENCE}, indent=1,
                                        sort_keys=True, default=str), "utf-8")


class Blob:
    def __init__(self, g, data):
        self.generation, self._data, self.size = g, data, len(data)

    def download_as_bytes(self, **kw):
        return self._data

    def download_to_filename(self, path, **kw):
        Path(path).write_bytes(self._data)


class Bucket:
    def __init__(self):
        self.objects, self.calls = {}, []

    def put(self, name, g, data):
        self.objects.setdefault(name, {})[g] = data

    def get_blob(self, name, generation=None, **kw):
        self.calls.append((name, generation, kw))
        data = self.objects.get(name, {}).get(generation)
        return None if data is None else Blob(generation, data)


class SmokeWorld:
    """Synthetic files under the REAL object names; the image constants are patched to their synthetic hashes."""

    def __init__(self, root: Path):
        self.root, self.bucket = root, Bucket()
        self.rr_files, self.rr_bytes, self.m3 = {}, {}, {"manifest": None, "files": {}}
        g = 5000
        rr_prefix = f"models/{RR.MODEL_ID}/{RR.REVISION}/"
        rr_gens = {}
        for name in sorted(RR.FILES):
            g += 1
            data = f"synthetic reranker {name}".encode()
            self.bucket.put(rr_prefix + name, g, data)
            self.rr_files[name], self.rr_bytes[name], rr_gens[name] = hashlib.sha256(data).hexdigest(), len(data), g
        rr_man = json.dumps({"model_id": RR.MODEL_ID, "revision": RR.REVISION, "files": {
            n: {"sha256": self.rr_files[n], "bytes": self.rr_bytes[n], "hub_match": True} for n in RR.FILES}}).encode()
        self.bucket.put(rr_prefix + "MANIFEST.json", 6000, rr_man)
        m3_prefix = f"models/BAAI/bge-m3/{CS.BGE_M3_REV}/"
        for name in sorted(CS.BGE_M3["files"]):
            g += 1
            data = f"synthetic bge-m3 {name}".encode()
            self.bucket.put(m3_prefix + name, g, data)
            self.m3["files"][name] = (g, hashlib.sha256(data).hexdigest(), len(data))
        m3_man = json.dumps({"model_id": "BAAI/bge-m3", "revision": CS.BGE_M3_REV, "files": {
            n: {"sha256": s, "bytes": b, "hub_match": True} for n, (_, s, b) in self.m3["files"].items()}}).encode()
        self.bucket.put(m3_prefix + "MANIFEST.json", 7000, m3_man)
        self.m3["manifest"] = {"generation": 7000, "sha256": hashlib.sha256(m3_man).hexdigest(), "bytes": len(m3_man)}
        self.pins = {"bucket": CS.BUCKET, "reranker": {
            "revision": RR.REVISION, "manifest": {"generation": 6000, "sha256": hashlib.sha256(rr_man).hexdigest(), "bytes": len(rr_man)},
            "files": {n: {"generation": rr_gens[n]} for n in RR.FILES}}}

    def patches(self):
        return [mock.patch.dict(RR.FILES, self.rr_files), mock.patch.dict(RR.FILE_BYTES, self.rr_bytes),
                mock.patch.object(CS, "BGE_M3", self.m3), mock.patch.object(CS, "TARGET", self.root / "models")]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.out = root / "out"
        self.out.mkdir()
        self.w = SmokeWorld(root)
        self.ps = self.w.patches()
        for p in self.ps:
            p.start()

    def tearDown(self):
        for p in reversed(self.ps):
            p.stop()
        self.tmp.cleanup()

    def stage(self, pins, clock=None):
        with mock.patch.dict(os.environ, {"SMOKE_PINS": json.dumps(pins)}):
            return CS.stage(self.out, bucket=self.w.bucket, **({"clock": clock} if clock else {}))


class Staging(Base):
    def test_exact_generations_staged(self):
        rec = self.stage(self.w.pins)
        note("stage_pass", status=rec["status"], objects=rec.get("objects"), calls=len(self.w.bucket.calls))
        self.assertEqual(rec["status"], "PASS")
        self.assertEqual(rec["objects"], len(RR.FILES) + len(CS.BGE_M3["files"]) + 2)
        self.assertTrue(all(g is not None and kw.get("retry", "x") is None and kw.get("timeout") for _, g, kw in self.w.bucket.calls))
        self.assertTrue(all(n.startswith("models/") for n, _, _ in self.w.bucket.calls))

    def mutate(self, f):
        p = json.loads(json.dumps(self.w.pins))
        f(p)
        return p

    def denied_before_io(self, case, f, code="DENY_SMOKE_PINS"):
        rec = self.stage(self.mutate(f) if callable(f) else f)
        note(case, status=rec["status"], code=rec.get("code"), storage_calls=len(self.w.bucket.calls))
        self.assertEqual((rec["status"], rec.get("code")), ("FAIL", code))
        self.assertEqual(self.w.bucket.calls, [])  # refused before any storage request

    def test_wrong_bucket(self):
        self.denied_before_io("wrong_bucket", lambda p: p.update(bucket="other-bucket"))

    def test_extra_key_target(self):
        self.denied_before_io("extra_target_key", lambda p: p.update(models={"/tmp/x": {}}))

    def test_wrong_revision(self):
        self.denied_before_io("wrong_revision", lambda p: p["reranker"].update(revision="0" * 40))

    def test_missing_file(self):
        self.denied_before_io("missing_file", lambda p: p["reranker"]["files"].pop("tokenizer.json"))

    def test_extra_file(self):
        self.denied_before_io("extra_file", lambda p: p["reranker"]["files"].update({"../corpus/x": {"generation": 1}}))

    def test_object_override_refused(self):
        self.denied_before_io("object_override", lambda p: p["reranker"]["files"]["config.json"].update(
            object="queries/stage-b-r1/dev73-labelfree-v1.jsonl"))

    def test_generation_bool(self):
        self.denied_before_io("generation_bool", lambda p: p["reranker"]["files"]["config.json"].update(generation=True))

    def test_manifest_placeholder(self):
        self.denied_before_io("manifest_tbd", lambda p: p["reranker"]["manifest"].update(sha256="TBD"))

    def test_not_json(self):
        self.denied_before_io("not_json", "x")

    def test_hash_mismatch(self):
        name = f"models/{RR.MODEL_ID}/{RR.REVISION}/config.json"
        g = self.w.pins["reranker"]["files"]["config.json"]["generation"]
        self.w.bucket.objects[name][g] = b"Z" * self.w.rr_bytes["config.json"]  # same size, other bytes
        rec = self.stage(self.w.pins)
        note("hash_mismatch", code=rec.get("code"))
        self.assertEqual((rec["status"], rec["code"]), ("FAIL", "DENY_SMOKE_HASH"))

    def test_deadline_before_request(self):
        t = {"now": 0.0}

        def clock():
            t["now"] += 100.0
            return t["now"]
        rec = self.stage(self.w.pins, clock=clock)
        note("staging_deadline", code=rec.get("code"), calls=len(self.w.bucket.calls))
        self.assertEqual((rec["status"], rec["code"]), ("FAIL", "DENY_SMOKE_DEADLINE"))


# ---------------------------------------------------------------- measure (fake models)
class Tok:
    def _ids(self, text):
        return [3 + zlib.crc32(w.encode()) % 1000 for w in text.split()]

    def _pair(self, q, p, truncation, max_length):
        qi, pi = self._ids(q), self._ids(p)
        if truncation == "only_second" and max_length and 4 + len(qi) + len(pi) > max_length:
            pi = pi[:max_length - 4 - len(qi)]
        return [0] + qi + [2, 2] + pi + [2]

    def __call__(self, q, p=None, padding=None, truncation=None, max_length=None, add_special_tokens=True, **kw):
        if p is None:
            return {"input_ids": self._ids(q) if not add_special_tokens else [0] + self._ids(q) + [2]}
        if isinstance(q, list):
            ids = [self._pair(a, b, truncation, max_length) for a, b in zip(q, p)]
            width = max(map(len, ids))
            return {"input_ids": [x + [1] * (width - len(x)) for x in ids],
                    "attention_mask": [[1] * len(x) + [0] * (width - len(x)) for x in ids]}
        return {"input_ids": self._pair(q, p, truncation, max_length)}


class Scorer:
    tokenizer = Tok()

    def score(self, q, passages, timing):
        timing["tokenize_ms"] += 0.1
        timing["inference_ms"] += 1.0
        return [float(-len(p.split())) for p in passages]  # identical passages -> identical scores

    def pair_lengths(self, q, passages):
        return [len(self.tokenizer._pair(q, p, None, None)) for p in passages]


class Embedder:
    def __init__(self, broken=False):
        self.broken = broken

    def encode(self, texts, normalize_embeddings=True):
        return [] if self.broken else [[0.1, 0.2] for _ in texts]


def cgroup_fake(limit=16 * 2**30, used=6 * 2**30):
    return lambda: {"limit": limit, "current": used, "peak": used, "working_set": used, "shmem": 2**30, "anon": used - 2**30}


class Measure(Base):
    def setUp(self):
        super().setUp()
        (self.out / "stage.json").write_text(json.dumps({"status": "PASS", "staged_file_bytes": 4_586_000_000,
                                                         "staging_seconds": 61.0}))

    def run_measure(self, embedder=None, cgroup=None, stage_status=None):
        if stage_status:
            (self.out / "stage.json").write_text(json.dumps({"status": stage_status}))
        return CS.measure(self.out, scorer_factory=Scorer, embedder_factory=lambda: embedder or Embedder(),
                          cgroup=cgroup or cgroup_fake())

    def test_co_resident_measured_pass(self):
        rec = self.run_measure()
        note("measure_pass", status=rec["status"], co=rec["co_resident"], pairs=rec["pairs_scored"],
             real=rec["real_tokens_attention_mask"], padded=rec["padded_tokens"], memory=rec["memory"])
        self.assertEqual((rec["status"], rec["co_resident"]["status"]), ("PASS", "MEASURED"))
        self.assertEqual(rec["pairs_scored"], 200)
        self.assertTrue(rec["co_resident"]["bge_m3_used_during_timing"])
        self.assertLess(rec["real_tokens_attention_mask"], rec["padded_tokens"])  # attention mask, not padding
        self.assertTrue(rec["memory"]["headroom_pass"])
        self.assertIn("cgroup", rec["memory"]["method"])

    def test_embedder_not_resident_never_pass(self):
        rec = self.run_measure(embedder=Embedder(broken=True))
        note("co_resident_not_measured", status=rec["status"], co=rec["co_resident"]["status"])
        self.assertEqual((rec["status"], rec["co_resident"]["status"]), ("FAIL", "NOT_MEASURED"))

    def test_embedder_load_failure(self):
        def boom():
            raise MemoryError
        rec = CS.measure(self.out, scorer_factory=Scorer, embedder_factory=boom, cgroup=cgroup_fake())
        note("co_resident_load_failure", status=rec["status"], code=rec.get("code"), co=rec["co_resident"]["status"])
        self.assertEqual((rec["status"], rec["co_resident"]["status"], rec["code"]), ("FAIL", "NOT_RUN", "MemoryError"))

    def test_memory_headroom_fail(self):
        rec = self.run_measure(cgroup=cgroup_fake(used=14 * 2**30))
        note("memory_headroom_fail", status=rec["status"], headroom=rec["memory"]["headroom_after_peak"])
        self.assertEqual(rec["co_resident"]["status"], "MEASURED")
        self.assertEqual(rec["status"], "FAIL")
        self.assertFalse(rec["memory"]["headroom_pass"])

    def test_no_cgroup_metrics_upper_bound(self):
        rec = CS.measure(self.out, scorer_factory=Scorer, embedder_factory=Embedder, cgroup=lambda: None)
        note("no_cgroup", method=rec["memory"]["method"], peak=rec["memory"]["peak_used"])
        self.assertTrue(rec["memory"]["method"].startswith("NO_CGROUP_METRICS"))
        self.assertGreaterEqual(rec["memory"]["peak_used"], 4_586_000_000)

    def test_not_staged(self):
        rec = self.run_measure(stage_status="FAIL")
        self.assertEqual((rec["status"], rec["code"]), ("FAIL", "DENY_SMOKE_NOT_STAGED"))


class Report(Base):
    def write(self, stage=None, measure=None):
        if stage:
            (self.out / "stage.json").write_text(json.dumps(stage))
        if measure:
            (self.out / "measure.json").write_text(json.dumps(measure))

    def rep(self, rc):
        with mock.patch("builtins.print"):
            return CS.report(self.out, rc)

    def test_pass(self):
        self.write({"status": "PASS"}, {"status": "PASS", "co_resident": {"status": "MEASURED"}})
        self.assertEqual(self.rep(0), 0)

    def test_missing_measure_receipt(self):
        self.write({"status": "PASS"})
        self.assertEqual(self.rep(0), 1)

    def test_nonzero_command(self):
        self.write({"status": "PASS"}, {"status": "PASS", "co_resident": {"status": "MEASURED"}})
        self.assertEqual(self.rep(3), 1)

    def test_skipped_co_resident(self):
        self.write({"status": "PASS"}, {"status": "PASS", "co_resident": {"status": "SKIPPED_RAM_GUARD"}})
        self.assertEqual(self.rep(0), 1)
        note("report_rules", missing_receipt="FAIL", nonzero_rc="FAIL", skipped_co_resident="FAIL")

    def test_out_dir_must_exist_and_be_fixed(self):
        with mock.patch("builtins.print"):
            self.assertEqual(CS.main(["report", "--out", str(self.out)]), 2)  # not /tmp/out


if __name__ == "__main__":
    unittest.main()
