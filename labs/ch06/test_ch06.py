import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch06 import degrade as d  # noqa: E402


def c(plan):
    return d.by_class(d.run(plan))


class TestNoPlan(unittest.TestCase):
    def test_without_a_plan_staff_fail_and_standard_users_wait(self):
        self.assertLess(c("no plan")["staff"]["answered"], 0.97)
        self.assertLess(c("no plan")["standard"]["fast"], 0.6)

    def test_without_a_plan_users_wait_longest_for_failures(self):
        self.assertGreater(d.wasted_seconds(d.run("no plan")), 3 * d.wasted_seconds(d.run("shed, staff reserved")))


class TestShedding(unittest.TestCase):
    def test_a_refusal_at_the_gate_costs_no_waiting(self):
        shed = [r for r in d.run("shed").requests if r.backend == "shed"]
        self.assertTrue(shed)
        self.assertTrue(all(r.ttft_ms == 0 for r in shed))

    def test_shedding_alone_answers_every_staff_question(self):
        self.assertEqual(c("shed")["staff"]["answered"], 1.0)

    def test_a_reserve_makes_staff_answers_fast(self):
        self.assertGreaterEqual(c("shed, staff reserved")["staff"]["fast"], 0.99)
        self.assertLess(c("shed")["staff"]["fast"], 0.95)

    def test_the_reserve_is_paid_for_by_standard_users(self):
        self.assertLess(c("shed, staff reserved")["standard"]["answered"], c("shed")["standard"]["answered"])


class TestDegradation(unittest.TestCase):
    def test_degrading_before_shedding_answers_nearly_everyone(self):
        v = c("degrade, then shed")
        self.assertEqual(v["staff"]["answered"], 1.0)
        self.assertGreater(v["standard"]["answered"], 0.97)

    def test_degrading_before_shedding_delivers_the_most(self):
        best = max(d.PLANS, key=lambda p: d.goodput(d.run(p)))
        self.assertEqual(best, "degrade, then shed")

    def test_degrading_everyone_early_costs_quality(self):
        early, late = c("degrade everyone early")["standard"]["right"], c("degrade, then shed")["standard"]["right"]
        self.assertGreater(late - early, 0.03)

    def test_degrading_early_wastes_the_least_waiting(self):
        least = min(d.PLANS, key=lambda p: d.wasted_seconds(d.run(p)))
        self.assertEqual(least, "degrade everyone early")


if __name__ == "__main__":
    unittest.main()
