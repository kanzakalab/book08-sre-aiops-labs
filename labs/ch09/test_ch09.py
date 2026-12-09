import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch09 import correlate as c  # noqa: E402


def first(case, **kw):
    return c.correlate(case, **kw)["ranked"][0][0]


class TestCases(unittest.TestCase):
    def test_slow_retrieval_is_named_by_the_stage_that_slowed(self):
        self.assertEqual(first("slow retrieval"), "retrieval")

    def test_lost_gpus_show_as_overflow_not_utilisation(self):
        c_ = c.correlate("GPUs lost")
        self.assertEqual(c_["ranked"][0], ("cage capacity", "provider share went up at d0 12:01"))
        self.assertNotIn("cage utilisation", c_["moved"])

    def test_two_faults_rank_both(self):
        ranked = [x for x, _ in c.correlate("GPUs lost, provider-a down")["ranked"][:2]]
        self.assertEqual(ranked, ["cage capacity", "provider"])

    def test_a_stale_index_is_seen_only_in_quality(self):
        c_ = c.correlate("stale index")
        self.assertEqual(list(c_["moved"]), ["judged right"])
        self.assertEqual(c_["ranked"][0][0], "index content")

    def test_a_change_before_the_movement_is_named_first(self):
        self.assertEqual(first("longer answers"), "prompt release")
        self.assertEqual(first("bad prompt release"), "prompt release")

    def test_quality_moves_late_so_the_look_back_must_be_longer(self):
        self.assertGreater(c.correlate("bad prompt release")["minutes to notice"], 15)
        self.assertEqual(first("bad prompt release", quality_lookback=15), "index content")

    def test_a_fault_the_routing_absorbs_is_no_incident(self):
        self.assertEqual(first("provider-a down, cage healthy"), "no user impact")

    def test_a_healthy_day_proposes_nothing_to_act_on(self):
        self.assertEqual(c.healthy_day()[0][0], "no user impact")


class TestScore(unittest.TestCase):
    def test_right_first_most_of_the_time_and_in_the_top_two_more(self):
        s = c.score()
        self.assertEqual(s["cases"], 70)
        self.assertGreaterEqual(s["right first"], 50)
        self.assertGreaterEqual(s["right in top two"], 60)

    def test_the_top_two_adds_the_two_fault_cases(self):
        s = c.score()
        self.assertGreaterEqual(s["right in top two"] - s["right first"], 8)


if __name__ == "__main__":
    unittest.main()
