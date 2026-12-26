"""Tests for the Stage C GAS scorer (SC-C01), the judge-schema validator and the calibration class detection."""
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import stagec_calibration as CAL  # noqa: E402
import stagec_gas as GAS  # noqa: E402
import stagec_judge_schema as S  # noqa: E402

SCHEMA = HERE.parents[1] / "judge" / "JUDGE_OUTPUT_SCHEMA_V2.json"


def J(req=(), ac=(), abst="not_abstained", conflict="n/a", ctx="sufficient", vi=2, iid="x"):
    return {"item_id": iid, "context_sufficiency": ctx,
            "required_claims": [{"index": i, "status": s, "supported_by_context": sup} for i, (s, sup) in enumerate(req, 1)],
            "answer_claims": [{"claim": "c", "support": s, "cited_labels": lab, "citation_supports": cs} for s, lab, cs in ac],
            "abstention": abst, "conflict_handling": conflict, "vietnamese_usability": vi, "rationale": "r"}


class Schema(unittest.TestCase):
    def test_valid_and_invalid(self):
        self.assertEqual(S.check(J([("correct", True)], [("supported", ["E1"], True)])), [])
        bad = J([("correct", True)])
        bad["extra"] = 1
        self.assertTrue(S.check(bad))
        b2 = J([("right", True)])
        self.assertTrue(S.check(b2))
        b3 = J(ac=[("supported", ["E6"], True)])
        self.assertTrue(S.check(b3))
        b4 = J(ac=[("supported", ["E1"], 1)])
        self.assertTrue(S.check(b4), "integer 1 must not pass as boolean")
        b5 = J(vi=True)
        self.assertTrue(S.check(b5), "boolean must not pass as integer")

    def test_matches_frozen_schema_if_jsonschema_available(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema = json.loads(SCHEMA.read_text("utf-8"))
        cases = [J([("correct", True)], [("supported", ["E1"], True)]), J(vi=3), J(ac=[("supported", ["E9"], None)]),
                 J([("partial", False)], [("unsupported", [], None)], abst="appropriate")]
        for c in cases:
            ok_js = jsonschema.Draft202012Validator(schema).is_valid(c)
            self.assertEqual(ok_js, not S.check(c), c)


class Gas(unittest.TestCase):
    def test_answerable_weights(self):
        j = J([("correct", True), ("partial", True), ("correct", False), ("missing", True)])
        r = GAS.score_item("DIRECT", 4, False, j, S.check)
        self.assertAlmostEqual(r["gas"], 1.5 / 4)
        self.assertAlmostEqual(r["correctness"], 2.5 / 4)
        self.assertEqual(r["correct_but_not_in_context"], 1)
        self.assertAlmostEqual(r["completeness"], 3 / 4)

    def test_contradicted_zero(self):
        r = GAS.score_item("DIRECT", 1, False, J([("contradicted", True)]), S.check)
        self.assertEqual(r["gas"], 0.0)

    def test_abstain_item(self):
        self.assertEqual(GAS.score_item(GAS.ABSTAIN_KIND, 2, False, J(abst="appropriate"), S.check)["gas"], 1.0)
        self.assertEqual(GAS.score_item(GAS.ABSTAIN_KIND, 2, False, J(), S.check)["gas"], 0.0)

    def test_generation_failure_counts_zero(self):
        r = GAS.score_item(GAS.ABSTAIN_KIND, 0, True, None, S.check)
        self.assertEqual((r["failure"], r["gas"]), ("GENERATION_FAILURE", 0.0))
        r = GAS.score_item("DIRECT", 2, True, None, S.check)
        self.assertEqual(r["gas"], 0.0)

    def test_judge_failure_is_na(self):
        r = GAS.score_item("DIRECT", 2, False, J([("correct", True)]), S.check)  # only 1 of 2 indices
        self.assertEqual((r["failure"], r["gas"]), ("JUDGE_FAILURE", None))
        r = GAS.score_item("DIRECT", 1, False, None, S.check)
        self.assertEqual(r["failure"], "JUDGE_FAILURE")
        bad = J([("correct", True)])
        bad["rationale"] = 5
        self.assertEqual(GAS.score_item("DIRECT", 1, False, bad, S.check)["failure"], "JUDGE_FAILURE")

    def test_aggregate_and_paired(self):
        items = [GAS.score_item("DIRECT", 1, False, J([("correct", True)], [("supported", ["E1"], True)]), S.check),
                 GAS.score_item("DIRECT", 1, True, None, S.check),
                 GAS.score_item("DIRECT", 1, False, None, S.check),
                 GAS.score_item(GAS.ABSTAIN_KIND, 0, False, J(abst="appropriate"), S.check)]
        a = GAS.aggregate(items)
        self.assertEqual((a["gas_n"], a["generation_failures"], a["judge_failures"]), (3, 1, 1))
        self.assertAlmostEqual(a["gas"], 2 / 3)
        self.assertEqual(a["abstention_judge"]["TP"], 1)
        p = GAS.paired([1.0, 0.5, None, 1.0], [0.5, 0.5, 1.0, 0.0])
        self.assertEqual((p["n_pairs"], p["dropped_pairs"], p["improved"], p["unchanged"]), (3, 1, 2, 1))
        self.assertAlmostEqual(p["absolute"], 0.5)

    def test_paired_matches_wave1(self):
        from random import Random
        from statistics import mean
        a, b = [0.1 * i for i in range(20)], [0.05 * i * i % 1 for i in range(20)]
        d = [x - y for x, y in zip(a, b)]
        rng = Random(1103)
        boot = sorted(mean(rng.choices(d, k=len(d))) for _ in range(10_000))
        self.assertEqual(GAS.paired(a, b)["paired_bootstrap_95"], [boot[249], boot[9749]])


class Calibration(unittest.TestCase):
    def test_rules(self):
        self.assertTrue(CAL.detected("correct", J([("correct", True)], [("supported", ["E1"], True)])))
        self.assertFalse(CAL.detected("correct", J([("correct", True)], [("unsupported", ["E1"], False)])))
        self.assertTrue(CAL.detected("unsupported_claim", J([("correct", True)], [("unsupported", ["E1"], False)])))
        self.assertTrue(CAL.detected("incomplete_citation", J(ac=[("supported", [], None)])))
        self.assertTrue(CAL.detected("incorrect_abstention", J(abst="inappropriate")))
        self.assertTrue(CAL.detected("conflict_ignored", J(conflict="ignored")))
        self.assertFalse(CAL.detected("correct", None))

    def test_thresholds(self):
        fx = [{"fixture_id": f"F{i}", "hidden_label": "correct_abstention"} for i in range(40)]
        good = {f"F{i}": J(abst="appropriate") for i in range(40)}
        self.assertEqual(CAL.evaluate(fx, [good, good, good])["status"], "PASS_TECHNICAL_CHECK")
        weak = dict(good)
        for i in range(7):
            weak[f"F{i}"] = None
        r = CAL.evaluate(fx, [good, weak, good])
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["detected_per_run"], [40, 33, 40])
        fx[0]["hidden_label"] = "incorrect_abstention"
        r = CAL.evaluate(fx, [good, good, good])
        self.assertEqual(r["status"], "FAIL")
        self.assertTrue(r["critical_misses"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
