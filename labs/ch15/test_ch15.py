import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch15 import fleet as f  # noqa: E402


def spent(plan, busy=False):
    return f.spent(f.rollout(plan, busy))


class TestCanary(unittest.TestCase):
    def test_the_benchmark_cannot_see_the_bug(self):
        self.assertEqual(f.benchmark("e6")["errors at idle"], 0.0)
        self.assertGreater(f.benchmark("e6")["tokens a second"], f.ENGINES["e5"]["tps"])

    def test_the_canary_node_rolls_e6_back_before_the_afternoon_peak(self):
        v = f.canary_verdict(f.canary("e6"))
        self.assertEqual(v["decision"], "roll back")
        self.assertLess(v["after"], "13:00")

    def test_the_fixed_engine_passes_a_full_day(self):
        self.assertEqual(f.canary_verdict(f.canary("e6.1"))["decision"], "promote")

    def test_the_fixed_engine_serves_a_fifth_more(self):
        self.assertAlmostEqual(f.capacity_after("e6.1"), 0.2, places=2)


class TestRollout(unittest.TestCase):
    def test_all_at_once_spends_the_most_budget_and_money(self):
        worst = spent("all at once, 14:00")
        for p in f.PLANS:
            if p != "all at once, 14:00":
                self.assertLess(spent(p)["availability budget %"], worst["availability budget %"])
                self.assertLess(spent(p)["provider cost, taka"], worst["provider cost, taka"])

    def test_busy_providers_make_all_at_once_worse(self):
        self.assertGreater(spent("all at once, 14:00", True)["availability budget %"],
                           spent("all at once, 14:00")["availability budget %"])

    def test_a_readiness_gate_keeps_first_tokens_fast(self):
        self.assertGreater(spent("one at a time, 14:00, no readiness gate")["first-token budget %"],
                           20 * max(0.01, spent("one at a time, 14:00")["first-token budget %"]))

    def test_dawn_costs_nothing_in_provider_spend(self):
        self.assertEqual(spent("one at a time, 06:00")["provider cost, taka"], 0)

    def test_the_spare_server_removes_the_slow_tokens(self):
        self.assertEqual(spent("one at a time, 14:00, spare server first")["first-token budget %"], 0.0)

    def test_every_one_at_a_time_plan_spends_under_a_tenth_of_a_percent(self):
        for p in f.PLANS:
            if p.startswith("one at a time") and "no readiness" not in p:
                self.assertLess(spent(p)["availability budget %"], 0.1)


if __name__ == "__main__":
    unittest.main()
