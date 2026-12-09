import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch08 import chaos as c  # noqa: E402


def held(router):
    return {name: chk for name, _, chk in c.report(router)}


class TestFirstGameDay(unittest.TestCase):
    def setUp(self):
        self.h = held("chapter 5 breaker")

    def test_a_single_provider_outage_is_absorbed(self):
        self.assertTrue(self.h["provider-a down"]["held"])
        self.assertIsNone(self.h["provider-a down"]["abort_after"])

    def test_losing_half_the_gpus_breaks_the_first_token_hypothesis(self):
        self.assertFalse(self.h["half the GPUs lost"]["held"])
        self.assertLess(self.h["half the GPUs lost"]["fast"], 0.95)

    def test_the_stale_index_pages_within_twenty_minutes(self):
        self.assertTrue(self.h["stale index"]["held"])

    def test_the_growing_prompt_raises_a_ticket(self):
        self.assertTrue(self.h["prompt grows"]["held"])

    def test_two_faults_at_once_trip_the_stop_rule(self):
        v = self.h["provider-a down while provider-b is slow"]
        self.assertFalse(v["held"])
        self.assertLessEqual(v["abort_after"], 10)


class TestFixes(unittest.TestCase):
    def test_a_last_resort_makes_the_double_fault_faster(self):
        before = held("chapter 5 breaker")["provider-a down while provider-b is slow"]["fast"]
        after = held("with a last resort")["provider-a down while provider-b is slow"]["fast"]
        self.assertGreater(after - before, 0.05)

    def test_capacity_events_and_headroom_fix_the_gpu_loss(self):
        self.assertTrue(held("game-day fixes")["half the GPUs lost"]["held"])

    def test_the_double_fault_stays_fast_but_not_available_enough(self):
        v = held("game-day fixes")["provider-a down while provider-b is slow"]
        self.assertGreaterEqual(v["fast"], 0.95)
        self.assertLess(v["available"], 0.99)

    def test_the_fixed_day_stays_available(self):
        self.assertGreaterEqual(c.day("game-day fixes")["available"], 0.998)

    def test_the_smaller_model_costs_some_quality_over_the_day(self):
        self.assertLess(c.day("game-day fixes")["right"], c.day("chapter 5 breaker")["right"])


if __name__ == "__main__":
    unittest.main()
