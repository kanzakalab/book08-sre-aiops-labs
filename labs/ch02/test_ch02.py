import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch02 import slos as s  # noqa: E402


class TestSLIs(unittest.TestCase):
    def test_refusals_count_against_availability(self):
        r = s.sim.Request(0, "nodi", "standard", "t")
        r.status = 429
        self.assertEqual(s.availability(r), (True, False))

    def test_cache_hits_do_not_count_for_streaming(self):
        r = s.sim.Request(0, "nodi", "standard", "t", backend="cache", tps=400)
        self.assertFalse(s.streaming(r)[0])

    def test_judge_calibration_round_trip(self):
        self.assertEqual(s.calibrated(0.865), 0.9056)
        self.assertEqual(s.judged_target(0.88), 0.842)


class TestMonth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rep = s.report(s.month())

    def test_every_slo_met_except_cost(self):
        met = {k: v["met"] for k, v in self.rep.items()}
        self.assertEqual(met, {"availability": True, "first token": True, "streaming": True,
                               "quality": True, "cost": False})

    def test_fallback_day_breaches_cost(self):
        self.assertEqual(self.rep["cost"]["days_over"], 1)
        self.assertEqual(self.rep["cost"]["value"], 0.25)

    def test_two_incidents_spent_most_of_availability(self):
        a = s.attribution(s.month(), "availability")
        self.assertGreater(a["GPU lost, fallback rate-limited"] + a["model slowdown"], 0.8)

    def test_background_spends_quality_budget(self):
        self.assertGreater(s.attribution(s.month(), "quality")["background"], 0.9)

    def test_tighter_quality_target_leaves_little(self):
        self.assertEqual(s.quality_budget_at(0.84)["spent"], 0.865)
        self.assertEqual(s.quality_budget_at(0.80)["spent"], 0.692)

    def test_baseline_targets_are_unusable_for_clean_signals(self):
        t = s.target_from_baseline()
        self.assertEqual(t["streaming"], 1.0)
        self.assertLess(t["quality"], 0.75)

    def test_dashboard_shows_breach(self):
        d = s.dashboard(s.month())
        self.assertIn("BREACHED", d.splitlines()[-1])
        self.assertEqual(d.count("OK"), 4)


if __name__ == "__main__":
    unittest.main()
