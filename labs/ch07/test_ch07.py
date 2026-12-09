import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch07 import release as r  # noqa: E402


def d(cand, share, **kw):
    return r.decide(r.run(cand, share), **kw)


class TestRule(unittest.TestCase):
    def test_equal_rates_are_not_worse(self):
        self.assertEqual(r.z_worse(90, 100, 900, 1000), 0.0)

    def test_a_clear_drop_is_many_errors_below(self):
        self.assertGreater(r.z_worse(150, 200, 900, 1000), 4.0)


class TestCanary(unittest.TestCase):
    def test_a_good_prompt_is_promoted_faster_with_a_larger_canary(self):
        small, large = d("good", 0.05), d("good", 0.25)
        self.assertEqual((small["decision"], large["decision"]), ("promote", "promote"))
        self.assertLess(large["after_min"], small["after_min"])

    def test_a_clearly_worse_prompt_is_rolled_back_on_quality(self):
        for share in (0.05, 0.25):
            self.assertEqual((d("clearly worse", share)["decision"], d("clearly worse", share)["why"]),
                             ("roll back", "quality"))
        self.assertLess(d("clearly worse", 0.25)["after_min"], 20)

    def test_a_costlier_prompt_is_rolled_back_on_cost_within_the_hour(self):
        v = d("more expensive", 0.05)
        self.assertEqual((v["decision"], v["why"]), ("roll back", "cost"))
        self.assertLess(v["after_min"], 60)

    def test_a_subtle_regression_passes_a_small_promotion_sample(self):
        self.assertEqual(d("subtly worse", 0.25)["decision"], "promote")

    def test_a_larger_sample_catches_it_and_still_promotes_good(self):
        self.assertEqual(d("subtly worse", 0.25, promote_at=1000)["decision"], "roll back")
        self.assertEqual(d("good", 0.25, promote_at=1000)["decision"], "promote")


class TestEvidenceAndBlastRadius(unittest.TestCase):
    def test_judging_one_in_ten_leaves_a_small_canary_undecided(self):
        self.assertEqual(r.decide(r.run("clearly worse", 0.05, judge_all=False))["decision"], "undecided")

    def test_a_canary_delivers_far_fewer_wrong_answers_than_a_release(self):
        v = d("clearly worse", 0.05)
        self.assertGreater(r.extra_wrong_if_released("clearly worse", v["after_min"]), 5 * v["wrong"])

    def test_the_canary_needs_no_more_than_an_hour_at_five_percent(self):
        self.assertLessEqual(d("clearly worse", 0.05)["after_min"], 60)


if __name__ == "__main__":
    unittest.main()
