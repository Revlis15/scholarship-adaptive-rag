"""E041R (Stage B-R1) implementation tests: cross-encoder reranking on the dense candidates of E004M, immutable registry,
runtime authorization per bounded batch, fail-closed before the owner-signed payload, destination and route rules.

Run: python -m unittest tests.test_e041r -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
Deterministic fake scorers only, except ``RealTransformersPath`` which loads a TINY randomly initialised
XLMRobertaForSequenceClassification through the same transformers code path (research venv in the image; skipped elsewhere).
None of these tests is a verification of the actual bge-reranker-v2-m3 weights (not downloaded). Evidence: $E041R_EVIDENCE.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import exp_config as C  # noqa: E402
import ledger_freshness as lf  # noqa: E402
import reranker as RR  # noqa: E402
import runtime_inputs as ri  # noqa: E402
import stage_b_r1 as R1  # noqa: E402

EVIDENCE: list[dict] = []


def note(area, case, **kw):
    EVIDENCE.append({"area": area, "case": case, **kw})


def tearDownModule():
    out = os.environ.get("E041R_EVIDENCE")
    if out:
        Path(out).write_text(json.dumps({"schema": "sl26-e041r-test-evidence-v1", "cases": EVIDENCE}, indent=1, sort_keys=True,
                                        default=str), "utf-8")


IDS = [f"chunk-{i:03d}" for i in range(50)]
DENSE = [(cid, 0.9 - i * 0.001) for i, cid in enumerate(IDS)]  # dense order = IDS order
TEXTS = {cid: f"synthetic passage {cid}" for cid in IDS}


def by_number(question, passages, timing):  # higher chunk number -> higher score (reverses the dense order)
    return [float(int(p.rsplit("-", 1)[1])) for p in passages]


def allow(step):
    return None


# ======================================================================== reranking core
class RerankCore(unittest.TestCase):
    def test_membership_ranking_final_top10(self):
        out = RR.rerank_query("q", DENSE, TEXTS, by_number, allow)
        got = [r["chunk_id"] for r in out["chunk_top50"]]
        note("core", "membership_ranking_top10", top10=[r["chunk_id"] for r in out["chunk_top10"]][:3], batches=out["timing"]["batches"])
        self.assertEqual(sorted(got), sorted(IDS))  # exact membership
        self.assertEqual(got, list(reversed(IDS)))  # ordered by score
        self.assertEqual([r["chunk_id"] for r in out["chunk_top10"]], list(reversed(IDS))[:10])
        self.assertEqual(out["membership_sha256"], RR.membership_sha256(IDS))
        self.assertEqual(out["timing"]["batches"], math.ceil(50 / RR.SPEC["batch_size"]))
        self.assertEqual([r["dense_rank"] for r in out["chunk_top50"]][:2], [50, 49])

    def test_deterministic_ties_keep_dense_order(self):
        def tied(question, passages, timing):
            return [1.0 if int(p.rsplit("-", 1)[1]) % 2 else 0.5 for p in passages]
        a = RR.rerank_query("q", DENSE, TEXTS, tied, allow)
        b = RR.rerank_query("q", DENSE, TEXTS, tied, allow)
        odd = [c for c in IDS if int(c[-3:]) % 2]
        note("core", "deterministic_ties", ties=a["ties"])
        self.assertEqual(a["chunk_top50"], b["chunk_top50"])
        self.assertEqual([r["chunk_id"] for r in a["chunk_top50"]][:25], odd)  # ties: dense rank ascending
        self.assertEqual(a["ties"], 48)

    def test_non_finite_scores(self):
        for bad in (float("nan"), float("inf"), float("-inf")):
            def scorer(question, passages, timing, bad=bad):
                return [bad] + [0.0] * (len(passages) - 1)
            with self.assertRaises(RR.RerankIntegrityError) as e:
                RR.rerank_query("q", DENSE, TEXTS, scorer, allow)
            self.assertEqual(e.exception.code, "RERANK_NON_FINITE_SCORE")
        note("failure", "non_finite_scores", code="RERANK_NON_FINITE_SCORE")

    def test_inference_failure_no_fallback(self):
        def boom(question, passages, timing):
            raise RuntimeError("synthetic kernel failure")
        with self.assertRaises(RR.RerankIntegrityError) as e:
            RR.rerank_query("q", DENSE, TEXTS, boom, allow)
        note("failure", "inference_failure", code=e.exception.code)
        self.assertEqual(e.exception.code, "RERANK_INFERENCE_FAILURE")

    def test_missing_candidate_and_text(self):
        with self.assertRaises(RR.RerankIntegrityError) as e1:
            RR.rerank_query("q", DENSE[:49], TEXTS, by_number, allow)
        with self.assertRaises(RR.RerankIntegrityError) as e2:
            RR.rerank_query("q", DENSE[:49] + [DENSE[0]], TEXTS, by_number, allow)  # duplicate replaces a candidate
        texts = dict(TEXTS)
        del texts[IDS[7]]
        with self.assertRaises(RR.RerankIntegrityError) as e3:
            RR.rerank_query("q", DENSE, texts, by_number, allow)
        with self.assertRaises(RR.RerankIntegrityError) as e4:
            RR.rerank_query("q", DENSE, TEXTS, lambda q, p, t: [1.0] * (len(p) - 1), allow)
        codes = [e.exception.code for e in (e1, e2, e3, e4)]
        note("failure", "missing_candidate", codes=codes)
        self.assertEqual(codes, ["RERANK_MISSING_CANDIDATE"] * 3 + ["RERANK_SCORE_SHAPE"])


# ======================================================================== authority per bounded batch (RA-01)
class BatchAuthority(unittest.TestCase):
    def test_revocation_before_reranking(self):
        calls = []

        def scorer(question, passages, timing):
            calls.append(len(passages))
            return [0.0] * len(passages)

        def denied(step):
            raise lf.LedgerDenied("DENY_PARENT_REVOKED", step)
        with self.assertRaises(lf.LedgerDenied) as e:
            RR.rerank_query("q", DENSE, TEXTS, scorer, denied)
        note("RA-01", "parent_revocation_before_reranking", code=e.exception.code, scored_batches=len(calls))
        self.assertEqual((e.exception.code, calls), ("DENY_PARENT_REVOKED", []))

    def test_revocation_during_bounded_batch_discards_it(self):
        steps, kept = [], []

        def scorer(question, passages, timing):
            kept.append(len(passages))
            return [1.0] * len(passages)

        def gate(step):
            steps.append(step)
            if step == "rerank_batch_post" and steps.count("rerank_batch_post") == 3:
                raise lf.LedgerDenied("DENY_REVOKED", step)
        with self.assertRaises(lf.LedgerDenied):
            RR.rerank_query("q", DENSE, TEXTS, scorer, gate)
        note("RA-01", "revocation_during_batch", steps=steps, batches_scored=len(kept), result_returned=False)
        self.assertEqual(steps, ["rerank_batch", "rerank_batch_post"] * 3)
        self.assertEqual(len(kept), 3)  # the third batch was computed but its scores are never returned or written


# ======================================================================== immutable registry and model binding
class Registry(unittest.TestCase):
    def test_spec_and_constants(self):
        spec = C.EXPERIMENTS["E041R"]
        self.assertEqual(RR.PIPELINE_ID, "e041r-rerank-" + hashlib.sha256(RR.canonical(RR.SPEC)).hexdigest())
        self.assertLessEqual(len(RR.PIPELINE_ID), 80)
        self.assertEqual((spec["parent"], spec["retrieval_mode"], spec["expected_chunks"], spec["payload_sha256"]),
                         ("E004M", "dense", 438, None))
        self.assertEqual(spec["model"], C.BGE)
        self.assertEqual(spec["rerank"]["spec_sha256"], RR.SPEC_SHA256)
        self.assertEqual((RR.SPEC["dtype"], RR.SPEC["max_length"], RR.SPEC["truncation"], RR.SPEC["candidate_depth"],
                          RR.SPEC["final_depth"], RR.SPEC["torch_threads"]), ("float32", 512, "only_second", 50, 10, 4))
        self.assertEqual(len(RR.REVISION), 40)
        self.assertEqual(set(RR.FILES), set(RR.FILE_BYTES))
        self.assertIn("E041R", R1.EXPERIMENTS)
        note("registry", "spec_constants", spec_sha256=RR.SPEC_SHA256, pipeline_id=RR.PIPELINE_ID)

    def test_pipeline_hash_from_e004m_pipeline(self):
        from sarag.pipeline.config import PipelineConfig
        from sarag.contracts.ids import canonical_json
        raw = (HERE / "e004m_pipeline.json").read_bytes()
        base = PipelineConfig.model_validate_json(raw)
        self.assertEqual(base.config_hash, C.PARENTS["E004M"]["pipeline_config_hash"])
        self.assertEqual(raw, canonical_json(base.model_dump(mode="json")))
        e041r = PipelineConfig.model_validate(base.model_copy(update={"pipeline_id": RR.PIPELINE_ID}).model_dump(mode="json"))
        diff = {k for k, v in e041r.model_dump(mode="json").items() if v != base.model_dump(mode="json")[k]}
        note("registry", "pipeline_hash", e041r=e041r.config_hash, changed_fields=sorted(diff))
        self.assertEqual(e041r.config_hash, C.EXPERIMENTS["E041R"]["pipeline_config_hash"])
        self.assertEqual(diff, {"pipeline_id"})  # chunking, embedding, retrieval (dense 50 / top 10) exactly E004M's
        self.assertEqual((e041r.retrieval.mode, e041r.retrieval.dense_k, e041r.retrieval.top_k), ("dense", 50, 10))

    def test_invalid_model_or_revision_binding(self):
        with self.assertRaises(RR.RerankIntegrityError) as e1:
            RR.check_spec(C.EXPERIMENTS["E004M"]["pipeline_id"])
        other = dict(RR.SPEC, revision="0" * 40)
        with self.assertRaises(RR.RerankIntegrityError) as e2:
            RR.check_spec("e041r-rerank-" + hashlib.sha256(RR.canonical(other)).hexdigest())
        with tempfile.TemporaryDirectory() as t:
            snap = Path(t)
            for name in RR.FILES:
                (snap / name).write_bytes(b"not the pinned bytes")
            with self.assertRaises(RR.RerankIntegrityError) as e3:
                RR.verify_snapshot(snap)
            (snap / "extra.py").write_bytes(b"remote code")
            with self.assertRaises(RR.RerankIntegrityError) as e4:
                RR.verify_snapshot(snap)
        codes = [e.exception.code for e in (e1, e2, e3, e4)]
        note("registry", "invalid_model_binding", codes=codes)
        self.assertEqual(codes, ["DENY_RERANK_SPEC", "DENY_RERANK_SPEC", "DENY_RERANK_MODEL_FILES", "DENY_RERANK_MODEL_FILES"])


# ======================================================================== fail closed before owner authorization
class AuthorizationPending(unittest.TestCase):
    def test_runtime_expectation_refuses(self):
        import exp_gcp
        with self.assertRaises(R1.ScopeDenied) as e:
            exp_gcp.expectation("E041R", "real", Path("/nonexistent"))
        note("fail_closed", "runtime_expectation", code=e.exception.code)
        self.assertEqual(e.exception.code, "DENY_AUTHORIZATION_PENDING")

    def test_driver_admission_refuses_before_any_read(self):
        import driver

        class NoRead:
            def __getattr__(self, name):
                raise AssertionError(f"bucket.{name} must not be used")
        with tempfile.TemporaryDirectory() as t, mock.patch.object(driver, "EV", Path(t)), \
                mock.patch.dict(os.environ, {"TRUST_OBJECT": "b0/x/trust.json", "REVOCATION_OBJECT": "b0/x/ledger.json",
                                             "TRUST_GENERATION": "1", "TRUST_SHA256": "0" * 64}):
            ob, ledger, decision = driver.admission_gate(NoRead(), {}, "E041R", "real")
            rec = json.loads((Path(t) / "exp_admission.json").read_text())
        note("fail_closed", "driver_admission", code=decision.code, reads=rec["reads"])
        self.assertEqual((decision.status, decision.code), ("DENIED", "DENY_AUTHORIZATION_PENDING"))
        self.assertEqual(ob.protected_reads(), [])

    def test_step_exp_denies_before_any_gcs_access(self):
        import driver
        with tempfile.TemporaryDirectory() as t, mock.patch.object(driver, "WORK", Path(t)), \
                mock.patch.object(driver, "EV", Path(t)), \
                mock.patch.object(driver, "exp_id", lambda: ("E041R", "real")), \
                mock.patch.object(driver, "client", side_effect=AssertionError("no GCS client")), \
                mock.patch.object(driver, "load_exp_pins", side_effect=AssertionError("no pin read")), \
                mock.patch.object(driver, "sh", side_effect=AssertionError("no subprocess")):
            ok = driver.step_exp()
            rec = json.loads((Path(t) / "exp_staging.json").read_text())
            staged = (Path(t) / "exp_inputs").exists()
        note("fail_closed", "step_exp_before_gcs", ok=ok, status=rec["status"], code=rec["code"], staged=staged)
        self.assertEqual((ok, rec["status"], rec["code"], staged),
                         (False, "DENIED_BEFORE_DOWNLOAD", "DENY_AUTHORIZATION_PENDING", False))

    def test_exp_route_stops_before_model_staging(self):
        import driver
        calls = []
        with tempfile.TemporaryDirectory() as t, mock.patch.object(driver, "EV", Path(t)), mock.patch.object(driver, "WORK", Path(t)), \
                mock.patch.object(sys, "argv", ["driver.py", "exp"]), \
                mock.patch.dict(os.environ, {"EXP_ID": "E041R", "EXP_MODE": "real"}), \
                mock.patch.object(driver, "step_env", lambda mode: calls.append("environment") or True), \
                mock.patch.object(driver, "exp_models", side_effect=AssertionError("no model staging")), \
                mock.patch.object(driver, "client", side_effect=AssertionError("no GCS client")), \
                mock.patch.object(driver, "upload_evidence", lambda prefix: calls.append(prefix)):
            rc = driver.main()
            summary = json.loads((Path(t) / "exp_summary.json").read_text())
        note("fail_closed", "exp_route_order", rc=rc, steps=summary["steps"], uploads=calls[1:])
        self.assertEqual(rc, 1)
        self.assertEqual(summary["steps"], {"environment": "PASS", "authorization": "FAIL"})
        self.assertEqual(calls, ["environment", "evidence/exp/e041r/"])  # only the denial evidence, in the E041R namespace

    def test_route_and_destinations(self):
        with self.assertRaises(R1.ScopeDenied) as e:
            R1.assert_route("exprestore", "E041R")
        dests = R1.runtime_destinations("E041R", "20261212T000000Z-run", scoped=True)
        with self.assertRaises(R1.ScopeDenied) as d1:
            R1.check_destination("db-state/exp/e041r/20261212T000000Z-run/checkpoint.json", dests)
        with self.assertRaises(R1.ScopeDenied) as d2:
            R1.check_destination("evidence/exp/e004m/20261212T000000Z-run/rankings.jsonl", dests)
        ok = R1.check_destination("evidence/exp/e041r/20261212T000000Z-run/rankings.jsonl", dests)
        note("scope", "route_and_destination", route=e.exception.code, db_state=d1.exception.code, other_eid=d2.exception.code,
             allowed=ok)
        self.assertEqual((e.exception.code, d1.exception.code, d2.exception.code),
                         ("DENY_ROUTE_EXCLUDED", "DENY_DESTINATION", "DENY_DESTINATION"))
        self.assertTrue(R1.assert_route("exp", "E041R"))


# ======================================================================== strict inputs
class StrictInputs(unittest.TestCase):
    def _write(self, rows):
        t = tempfile.NamedTemporaryFile(delete=False, suffix=".jsonl")
        t.write(b"".join(json.dumps(r, sort_keys=True, ensure_ascii=False).encode() + b"\n" for r in rows))
        t.close()
        self.addCleanup(os.unlink, t.name)
        return Path(t.name)

    def test_wrong_query_digest_and_diagnostic_labels(self):
        rows = [{"qid": f"SYN-{i:02d}", "question": f"synthetic question {i}"} for i in range(3)]
        good = self._write(rows)
        spec = {"object": "queries/syn.jsonl", "count": 3, "sha256": hashlib.sha256(good.read_bytes()).hexdigest(),
                "qids_sha256": R1.qids_digest([r["qid"] for r in rows])}
        self.assertEqual(len(R1.load_dev_queries(good, spec)), 3)
        codes = {}
        with self.assertRaises(ri.RuntimeInputDenied) as e:
            R1.load_dev_queries(good, {**spec, "sha256": "f" * 64})
        codes["wrong_digest"] = e.exception.code
        for label in ("groups", "answer_kind", "cohort"):
            bad = self._write([{**r, label: "x"} for r in rows])
            with self.assertRaises(ri.RuntimeInputDenied) as e:
                R1.load_dev_queries(bad, spec)
            codes[label] = e.exception.code
        note("RA-03", "digest_and_labels", codes=codes)
        self.assertEqual(codes, {"wrong_digest": "DENY_QUERY_DIGEST", "groups": "DENY_EVALUATOR_LABEL_IN_RUNTIME",
                                 "answer_kind": "DENY_EVALUATOR_LABEL_IN_RUNTIME", "cohort": "DENY_EVALUATOR_LABEL_IN_RUNTIME"})


# ======================================================================== run_queries end-to-end (fake DB, fake scorer)
class FakeConn:
    def __init__(self, doc_map):
        self.doc_map = doc_map

    def execute(self, query, params=None):
        if query.startswith("SELECT c.chunk_id,c.document_id"):
            return list(self.doc_map.items())
        return None


class FakeReader:
    def __init__(self, conn, index_id, k1=None, b=None):
        self.conn, self.state, self.member_digest, self.content_digest = conn, "SEALED", "m" * 64, "c" * 64

    def members_digest_now(self):
        return self.member_digest

    def content_digest_now(self):
        return self.content_digest

    def search_dense(self, vec, k):
        start = int(vec[0]) % 10  # each query gets its own 50 candidates out of 60
        return [(f"chunk-{start + i:03d}", 0.95 - i * 0.002) for i in range(k)]

    def authorize(self, hits, sources):
        return set(hits), set(sources)

    def hydrate(self, ids):
        return {cid: SimpleNamespace(text=f"synthetic passage {cid}") for cid in ids}


class FakeGate:
    def __init__(self, deny_at=None):
        self.steps, self.deny_at = [], deny_at

    def check(self, step):
        self.steps.append(step)
        if self.deny_at and step == self.deny_at[0] and self.steps.count(step) == self.deny_at[1]:
            raise lf.LedgerDenied("DENY_PARENT_REVOKED", step)


class FakeScorer:
    def __init__(self, fail=None):
        self.fail = fail

    def score(self, question, passages, timing):
        if self.fail == "nan":
            return [float("nan")] * len(passages)
        timing["tokenize_ms"] += 0.1
        timing["inference_ms"] += 1.0
        return [float(int(p.rsplit("-", 1)[1])) for p in passages]

    def pair_lengths(self, question, passages):
        return [600 if p.endswith("-013") else 100 for p in passages]


class RunQueries(unittest.TestCase):
    def setUp(self):
        import exp_gcp
        self.x = exp_gcp
        self.tmp = tempfile.TemporaryDirectory()
        self.work = Path(self.tmp.name)
        self.doc_map = {f"chunk-{i:03d}": f"doc-{i // 3:02d}" for i in range(60)}
        conn = FakeConn(self.doc_map)

        @contextmanager
        def connect(url):
            yield conn
        tok = mock.Mock(side_effect=lambda texts, truncation=False: {"input_ids": [[1] * 7 for _ in texts]})
        self.model = SimpleNamespace(embed_query=lambda text: [float(len(text))] + [0.0] * 3,
                                     _inner=SimpleNamespace(_model=SimpleNamespace(tokenizer=tok)))
        self.policy_calls = []
        calls = self.policy_calls

        class policy:  # noqa: N801  ApprovalPolicy stand-in (live policy covered by the ledger/admission suites)
            def __init__(self, owner, source=None, min_epoch=None):
                pass

            def assert_active(self):
                calls.append(1)
        self.patches = [mock.patch.object(exp_gcp, "connect", connect), mock.patch.object(exp_gcp, "PgIndexSearch", FakeReader),
                        mock.patch.object(exp_gcp, "ApprovalPolicy", policy),
                        mock.patch.object(exp_gcp, "RagRepository", lambda c: c),
                        mock.patch.object(exp_gcp.measurement, "db_state", lambda c, origin: {"origin": origin})]
        for p in self.patches:
            p.start()
        self.config = SimpleNamespace(retrieval=SimpleNamespace(mode="dense", bm25_k1=1.2, bm25_b=0.75, dense_k=50, bm25_k=50, rrf_k=60,
                                                                top_k=10), embedding=SimpleNamespace(query_prefix=""))
        self.record = {"index_id": "syn-e041r", "content_digest": "c" * 64, "chunks": 60}
        self.queries = [{"qid": f"SYN-{i:02d}", "question": "q" * (5 + i)} for i in range(4)]

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.x.GATE = None
        self.tmp.cleanup()

    def run_q(self, gate, scorer):
        self.x.GATE = gate
        return self.x.run_queries(self.work, {"reader": "x"}, self.record, self.model, object(), self.config, self.queries,
                                  {"epoch": 8, "queries": len(self.queries)}, origin="parent_restored", scorer=scorer)

    def rows(self):
        return [json.loads(line) for line in (self.work / "rankings.jsonl").read_text().splitlines()]

    def test_control_and_treatment_rows(self):
        gate = FakeGate()
        summary = self.run_q(gate, FakeScorer())
        rows = self.rows()
        r0 = rows[0]
        control = [c["chunk_id"] for c in r0["chunk_top50"]]
        treat = [c["chunk_id"] for c in r0["rerank"]["chunk_top50"]]
        note("integration", "control_and_treatment", status=summary["status"], rerank=summary["rerank"]["pairs"],
             truncated=summary["rerank"]["pairs_truncated"], gate_tail=gate.steps[-3:], row_keys=sorted(r0))
        self.assertEqual(summary["status"], "COMPLETED")
        self.assertEqual(len(rows), 4)
        self.assertEqual(sorted(control), sorted(treat))  # same candidates, other order
        self.assertEqual(treat, list(reversed(control)))
        self.assertEqual([c["chunk_id"] for c in r0["rerank"]["chunk_top10"]], treat[:10])
        self.assertEqual([c["chunk_id"] for c in r0["chunk_top10"]], control[:10])  # control untouched
        self.assertTrue(all(c["document_id"] == self.doc_map[c["chunk_id"]] for c in r0["rerank"]["chunk_top50"]))
        self.assertEqual(summary["rerank"]["pairs"], 200)
        self.assertEqual(gate.steps[-1], "rerank_complete")
        self.assertEqual(gate.steps.count("rerank_batch"), 4 * 13)
        self.assertEqual(gate.steps.count("rerank_batch_post"), 4 * 13)
        self.assertIn("control_latency_ms", r0)
        self.assertGreaterEqual(r0["latency_ms"]["total"], r0["control_latency_ms"]["total"])
        self.assertIsNotNone(r0["latency_ms"]["rerank"])
        self.assertIsNone(r0["control_latency_ms"]["rerank"])
        self.assertTrue(ri.ranking_row_is_label_free(r0))
        self.assertEqual(summary["rerank"]["pairs_truncated"], sum(1 for r in rows if any(
            c["chunk_id"] == "chunk-013" for c in r["chunk_top50"])))

    def test_revocation_mid_run_stops_without_fallback(self):
        gate = FakeGate(deny_at=("rerank_batch_post", 20))  # second query, 7th batch
        with self.assertRaises(lf.LedgerDenied):
            self.run_q(gate, FakeScorer())
        rows = self.rows()
        note("integration", "revocation_mid_run", rows=[(r["qid"], r["status"], r.get("failure_code")) for r in rows])
        self.assertEqual([r["status"] for r in rows], ["OK", "FAILED"])
        self.assertEqual(rows[1]["failure_code"], "DENY_PARENT_REVOKED")
        self.assertNotIn("rerank", rows[1])

    def test_non_finite_stops_execution(self):
        with self.assertRaises(RR.RerankIntegrityError):
            self.run_q(FakeGate(), FakeScorer(fail="nan"))
        rows = self.rows()
        note("integration", "non_finite_stops", rows=[(r["qid"], r["status"], r.get("failure_code")) for r in rows])
        self.assertEqual([(r["status"], r.get("failure_code")) for r in rows], [("FAILED", "RERANK_NON_FINITE_SCORE")])


# ======================================================================== publication after revocation (driver, E041R)
class Publication(unittest.TestCase):
    def test_publication_denied_after_revocation_and_no_checkpoint(self):
        import subprocess
        from fixtures import TEST_LEDGER, World
        import driver
        w = World(with_parent=True)
        with tempfile.TemporaryDirectory() as t:
            work = Path(t)
            (work / "evidence").mkdir()
            env = {"EXP_ID": "E041R", "EXP_MODE": "real", "TRUST_OBJECT": "b0/remediation/trust.json",
                   "TRUST_GENERATION": str(w.trust_pin()["generation"]), "TRUST_SHA256": w.trust_pin()["sha256"],
                   "REVOCATION_OBJECT": TEST_LEDGER, "INPUT_PIN_OBJECT": "pins/syn.json", "INPUT_PIN_GENERATION": "1",
                   "INPUT_PIN_SHA256": "0" * 64, "LEDGER_REFRESH_S": "0.1"}
            results = {}
            for revoke in (False, True):
                (work / "evidence").mkdir(exist_ok=True)
                for p in (work / "exp_inputs", work / "exp_work"):
                    if p.exists():
                        import shutil
                        shutil.rmtree(p)

                def sh(cmd, **kw):
                    wd = Path(cmd[cmd.index("--work") + 1])
                    (wd / "rankings.jsonl").write_text('{"qid":"SYN","status":"OK"}\n')
                    (wd / "checkpoint").mkdir()
                    (wd / "checkpoint" / "checkpoint.json").write_text("{}")
                    (driver.EV / "exp_receipt.json").write_text(json.dumps({"status": "EXP_INFERENCE_COMPLETED", "inference": {
                        "status": "COMPLETED", "expected": 1, "successful": 1}}))
                    if revoke:
                        w.revoke("ALLOWLIST", w.child["allowlist_id"])
                    return subprocess.CompletedProcess(cmd, 0, "{}", "")
                with mock.patch.object(driver, "WORK", work), mock.patch.object(driver, "EV", work / "evidence"), \
                        mock.patch.object(driver, "load_exp_pins", lambda eid, mode: (w.bucket, {"objects": w.pins})), \
                        mock.patch.object(driver, "exp_expectation", lambda b, pins, eid, mode: w.expectation()), \
                        mock.patch.object(driver, "e000_env", lambda: {}), mock.patch.object(driver, "sh", sh), \
                        mock.patch.object(driver, "RUN_ID", f"syn-run-{int(revoke)}"), \
                        mock.patch.dict(C.EXPERIMENTS["E041R"], {"payload_sha256": "5" * 64}), \
                        mock.patch.dict(os.environ, env):  # synthetic stand-in for a reviewed signed-payload constant
                    driver.step_exp()
                pub = json.loads((work / "evidence" / "exp_publication.json").read_text())
                ck = work / "evidence" / "exp_checkpoint_upload.json"
                writes = [x["object"] for x in w.bucket.writes if x["object"].startswith(f"evidence/exp/e041r/syn-run-{int(revoke)}/")]
                results[revoke] = (pub["status"], pub.get("code"), (work / "evidence" / "rankings.jsonl").exists(),
                                   json.loads(ck.read_text())["status"] if ck.exists() else None, len(writes),
                                   any(o.endswith("PUBLICATION_COMMIT.json") for o in writes),
                                   any("db-state/" in x["object"] for x in w.bucket.writes))
                for f in (work / "evidence").iterdir():
                    f.unlink()
        note("RA-01", "publication_e041r", allowed=results[False], revoked=results[True])
        # A-01: rankings + receipt committed under results/ then the marker; nothing protected in the evidence directory
        self.assertEqual(results[False], ("COMMITTED", None, False, "NOT_PUBLISHED_BY_SCOPE", 3, True, False))
        self.assertEqual(results[True], ("DENIED", "DENY_REVOKED", False, "NOT_PUBLISHED_BY_SCOPE", 0, False, False))


# ======================================================================== real transformers code path (tiny random model)
@unittest.skipUnless(os.environ.get("E041R_TOKENIZER_DIR"), "needs the pinned tokenizer files (image test only)")
class RealTransformersPath(unittest.TestCase):
    """AutoTokenizer + AutoModelForSequenceClassification exactly as CrossEncoderScorer uses them, with the pinned
    tokenizer and a tiny randomly initialised XLM-R classifier (NOT the bge-reranker-v2-m3 weights)."""

    def test_scorer_loads_and_scores(self):
        import shutil
        import torch
        from transformers import XLMRobertaConfig, XLMRobertaForSequenceClassification
        tok_dir = Path(os.environ["E041R_TOKENIZER_DIR"])
        with tempfile.TemporaryDirectory() as t:
            snap = Path(t)
            torch.manual_seed(0)
            cfg = XLMRobertaConfig(vocab_size=250002, hidden_size=8, num_hidden_layers=1, num_attention_heads=2,
                                   intermediate_size=16, max_position_embeddings=520, num_labels=1, pad_token_id=1)
            XLMRobertaForSequenceClassification(cfg).save_pretrained(snap, safe_serialization=True)
            for name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"):
                shutil.copyfile(tok_dir / name, snap / name)
            files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in snap.iterdir()}
            sizes = {p.name: p.stat().st_size for p in snap.iterdir()}
            for name in ("tokenizer.json", "tokenizer_config.json", "special_tokens_map.json", "sentencepiece.bpe.model"):
                self.assertEqual(files[name], RR.FILES[name], name)  # the real pinned tokenizer
            with mock.patch.object(RR, "FILES", files), mock.patch.object(RR, "FILE_BYTES", sizes):
                scorer = RR.CrossEncoderScorer(snap)
                rt = scorer.runtime()
                timing = {"tokenize_ms": 0.0, "inference_ms": 0.0}
                passages = ["Lotus Synthetic Fellowship 2099 award.", " ".join(["giả lập dài"] * 400), "Orchid grant."]
                s1 = scorer.score("Who can apply?", passages, timing)
                s2 = scorer.score("Who can apply?", passages, timing)
                lengths = scorer.pair_lengths("Who can apply?", passages)
                enc = scorer.tokenizer(["Who can apply?"] * 3, passages, padding="longest", truncation="only_second",
                                       max_length=512)
        note("transformers", "tiny_model_code_path", runtime={k: rt[k] for k in ("architecture", "dtype", "training",
                                                                                     "torch_threads", "tokenizer", "transformers")},
             lengths=lengths, truncated_len=max(len(x) for x in enc["input_ids"]), deterministic=s1 == s2)
        self.assertEqual((rt["architecture"], rt["dtype"], rt["training"]), ("XLMRobertaForSequenceClassification", "torch.float32", False))
        self.assertEqual(rt["torch_threads"], 4)
        self.assertEqual(s1, s2)
        self.assertTrue(all(math.isfinite(x) for x in s1))
        self.assertGreater(lengths[1], 512)
        self.assertEqual(max(len(x) for x in enc["input_ids"]), 512)
        q = scorer.tokenizer("Who can apply?")["input_ids"][:-1]
        self.assertTrue(all(x[:len(q)] == q for x in enc["input_ids"]))  # question kept whole


if __name__ == "__main__":
    unittest.main()
