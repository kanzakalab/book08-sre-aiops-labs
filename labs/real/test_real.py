"""Book 8's real-tool track: runs only with POLICYDESK_REAL=1 after run_knee.py, so `make check` stays offline."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

MEASURED = Path(__file__).with_name("measured_knee.json")


@unittest.skipUnless(os.environ.get("POLICYDESK_REAL") == "1" and MEASURED.exists(), "set POLICYDESK_REAL=1 after run_knee.py")
class TestKnee(unittest.TestCase):
    def test_waiting_rises_with_utilisation_and_stays_under_the_mm1_bound_for_near_constant_service(self) -> None:
        r = json.loads(MEASURED.read_text(encoding="utf-8"))
        means = [row["measured_mean_s"] for row in r["levels"]]
        self.assertEqual(means, sorted(means))
        self.assertLess(r["levels"][-1]["measured_mean_s"], r["levels"][-1]["mm1_mean_s"])


if __name__ == "__main__":
    unittest.main()
