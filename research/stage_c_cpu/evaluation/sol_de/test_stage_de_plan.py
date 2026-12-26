"""Synthetic-only Stage D/E matrix and boundary tests."""
from __future__ import annotations

import hashlib
import json
import unittest

DEV_QUESTIONS = 73
MATRIX = {**{f"G00{i}": 1 for i in range(8)}, "G020": 3, "G021": 3, "G022": 3, "G023": 2, "G024": 2, "G025": 2, "G026": 2, "G027": 3, "G028": 3}


def expected_records(arms: list[str]) -> int:
    return sum(MATRIX[arm] * DEV_QUESTIONS for arm in arms)


def fingerprint(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_fixture(run: dict) -> None:
    required = {"experiment", "split", "question_ids", "input_hash", "config_hash", "status"}
    missing = required - run.keys()
    if missing:
        raise ValueError(f"missing fields: {sorted(missing)}")
    if run["split"] != "Dev":
        raise ValueError("only Dev fixtures are permitted")
    if len(run["question_ids"]) != 2 or len(set(run["question_ids"])) != 2:
        raise ValueError("fixture question IDs must be unique")
    if run["status"] not in {"PLANNED", "COMPLETE"}:
        raise ValueError("invalid status")


def schedule(arm, verified):
    """Synthetic dry run only. No model, file or dataset inputs."""
    deps={"G005":{"ranking"},"G006":{"fixed"},"G007":{"G006","adaptive"},
          "G027":{"G006"},"G028":{"G006"}}
    if not deps.get(arm,set()) <= verified:
        raise ValueError("unresolved dependency")
    return [fingerprint([arm,condition,f"SYN-{i:02}"])
            for condition in range(MATRIX[arm]) for i in range(DEV_QUESTIONS)]


class StageDEPlanTests(unittest.TestCase):
    def test_workload_formulas(self):
        self.assertEqual(expected_records([f"G00{i}" for i in range(8)]), 584)
        self.assertEqual(expected_records([f"G0{i:02d}" for i in range(20, 29)]), 1679)
        self.assertEqual(expected_records(list(MATRIX)), 2263)

    def test_dependency_order(self):
        with self.assertRaises(ValueError):
            schedule("G005",set())
        self.assertEqual(len(schedule("G005",{"ranking"})),73)
        with self.assertRaises(ValueError):
            schedule("G027",set())
        self.assertEqual(len(schedule("G027",{"G006"})),219)

    def test_g007_is_outside_current_boundary(self):
        with self.assertRaises(ValueError):
            schedule("G007",{"G006"})
        self.assertEqual(MATRIX["G007"] * DEV_QUESTIONS, 73)

    def test_dev_only_fixture_and_fingerprint(self):
        payload = {"experiment": "G004", "split": "Dev", "question_ids": ["SYN-01", "SYN-02"]}
        run = {**payload, "input_hash": fingerprint(payload), "config_hash": fingerprint({"prompt": "frozen"}), "status": "PLANNED"}
        validate_fixture(run)
        self.assertEqual(run["input_hash"], fingerprint(payload))

    def test_heldout_fixture_rejected(self):
        run = {"experiment": "G006", "split": "Test", "question_ids": ["SYN-01", "SYN-02"], "input_hash": "x", "config_hash": "y", "status": "PLANNED"}
        with self.assertRaisesRegex(ValueError, "Dev"):
            validate_fixture(run)

    def test_duplicate_fixture_rejected(self):
        run = {"experiment": "G020", "split": "Dev", "question_ids": ["SYN-01", "SYN-01"], "input_hash": "x", "config_hash": "y", "status": "PLANNED"}
        with self.assertRaisesRegex(ValueError, "unique"):
            validate_fixture(run)


if __name__ == "__main__":
    unittest.main()
