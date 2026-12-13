"""Public input-pin contract using only an in-memory bucket, including optimized Python."""
import hashlib
import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import driver


class PinChecks(unittest.TestCase):
    def load(self, generation=7, digest=None, mode="synthetic"):
        data = json.dumps({"schema": "sl26-exp-input-pins-v1", "mode": mode,
                           "experiment": "fixture"}).encode()
        bucket = Mock()
        blob = bucket.get_blob.return_value
        blob.generation = generation
        blob.download_as_bytes.return_value = data
        client = Mock()
        client.bucket.return_value = bucket
        self.bucket = bucket
        with patch.object(driver, "client", return_value=client), patch.dict(os.environ, {
            "INPUT_PIN_OBJECT": "fixture", "INPUT_PIN_GENERATION": "7",
            "INPUT_PIN_SHA256": digest or hashlib.sha256(data).hexdigest(),
        }):
            return driver.load_exp_pins("fixture", "synthetic")

    def test_valid_order(self):
        bucket, doc = self.load()
        self.assertIs(bucket, self.bucket)
        self.assertEqual(doc, {"experiment": "fixture", "mode": "synthetic",
                               "schema": "sl26-exp-input-pins-v1"})
        self.assertEqual([c[0] for c in bucket.mock_calls], ["get_blob", "get_blob().download_as_bytes"])

    def test_wrong_generation_before_read(self):
        with self.assertRaisesRegex(AssertionError, "input pin generation"):
            self.load(generation=8)
        self.bucket.get_blob.return_value.download_as_bytes.assert_not_called()

    def test_wrong_digest_or_mode(self):
        for bad in ({"digest": "0" * 64}, {"mode": "other"}):
            with self.subTest(bad=bad), self.assertRaises(AssertionError):
                self.load(**bad)
            self.assertEqual(len(self.bucket.mock_calls), 2)
