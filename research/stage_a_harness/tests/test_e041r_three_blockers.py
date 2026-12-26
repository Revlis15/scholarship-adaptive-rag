"""E041R three-blocker closure (independent acceptance 14/12, blocker 2): the commit marker's project identity comes from the
verified owner-signed deployment binding, never from a process environment variable (Cloud Run Jobs do not set
GOOGLE_CLOUD_PROJECT; the exact effective template allows no extra variable to supply it). Synthetic fixtures only.

Run: python -m unittest tests.test_e041r_three_blockers -v  (cwd = research/stage_a_harness, PYTHONPATH = <worktree>/src;<harness>)
"""

from __future__ import annotations

import json
import sys
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import test_e041r_acceptance as TA  # noqa: E402


class MarkerProjectFromBinding(TA.PublicationAcceptance):
    def signed(self, project):
        now = datetime.now(UTC)
        return {"issued_at": (now - timedelta(hours=1)).isoformat(), "expires_at": (now + timedelta(hours=1)).isoformat(),
                "job": {"project": project}}

    def marker(self, pub):
        return json.loads(self.w.bucket.get_blob(pub["marker"]["object"]).download_as_bytes())

    def test_marker_project_is_the_signed_binding_project(self):
        ok, pub, writes, n = self.go_with(self.runner(), binding=self.signed("syn-project"),
                                          extra_env={"GOOGLE_CLOUD_PROJECT": "syn-other-project"})
        self.assertTrue(ok)
        self.assertEqual(pub["status"], "COMMITTED")
        self.assertEqual(self.marker(pub)["project"], "syn-project")

    def test_marker_project_without_environment_variable(self):
        ok, pub, writes, n = self.go_with(self.runner(), binding=self.signed("syn-project"))
        self.assertTrue(ok)
        self.assertEqual(self.marker(pub)["project"], "syn-project")

    def test_marker_project_unset_without_binding(self):
        """Without a verified binding the marker names no project; evaluator V4 then rejects it (marker WRONG_EXECUTION)."""
        ok, pub, writes, n = self.go_with(self.runner(), binding=None, extra_env={"GOOGLE_CLOUD_PROJECT": "syn-project"})
        self.assertEqual(pub["status"], "COMMITTED")
        self.assertIsNone(self.marker(pub)["project"])


# inherited acceptance cases run in test_e041r_acceptance; do not run them twice here
for _name in [n for n in dir(TA.PublicationAcceptance) if n.startswith("test_")]:
    if _name not in MarkerProjectFromBinding.__dict__:
        setattr(MarkerProjectFromBinding, _name, None)


if __name__ == "__main__":
    unittest.main()
