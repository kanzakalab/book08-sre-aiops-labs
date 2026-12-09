import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch01 import failures as f  # noqa: E402


class TestSignals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.moves = f.which_signal_moves()

    def test_quiet_outage_moves_only_quality(self):
        self.assertEqual(self.moves["quiet outage (stale index)"], ["judged_quality"])

    def test_slowdown_moves_only_latency(self):
        self.assertEqual(self.moves["model slowdown"], ["ttft_p95"])

    def test_cost_failure_moves_only_cost(self):
        self.assertEqual(self.moves["prompt bloat (cost)"], ["cost_per_q"])

    def test_outage_is_loud_and_fallback_costs_more(self):
        self.assertEqual(self.moves["cage outage (fallback serves)"], ["error_rate", "cost_per_q"])


class TestDetection(unittest.TestCase):
    def test_errors_never_see_the_quiet_outage(self):
        n = f.minutes_to_notice()
        self.assertIsNone(n["by_errors"])
        self.assertEqual(n["by_quality"], 14)

    def test_no_setting_is_fast_and_silent(self):
        rows = f.tradeoff()
        self.assertFalse(any(m <= 5 and fa == 0 for _, _, m, fa in rows))
        self.assertIn((0.7, 30, 14, 0), rows)


class TestNonDeterminism(unittest.TestCase):
    def test_most_reports_do_not_reproduce(self):
        r = f.reproduce_rate()
        self.assertEqual((r["reports"], r["reproduced"]), (188, 89))
        self.assertLess(r["share"], 0.5)


class TestInventory(unittest.TestCase):
    def test_ranking_top_three(self):
        top = [name for name, *_ in f.ranked()[:3]]
        self.assertEqual(top, ["Token cost spike", "Prompt change lowers accuracy", "Stale index after refresh stall"])

    def test_detection_dominates(self):
        self.assertEqual(f.detection_share(), 0.802)
        self.assertEqual(f.found_by_users(), 0.878)

    def test_rare_catastrophes_rank_last_but_are_never_events(self):
        self.assertEqual(f.ranked()[-1][0], "Document shown to wrong tenant")
        self.assertEqual(f.never_events(), ["Unsafe or off-policy answer", "Document shown to wrong tenant"])


if __name__ == "__main__":
    unittest.main()
