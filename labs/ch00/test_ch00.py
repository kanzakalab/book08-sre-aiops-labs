import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch00 import primer as p  # noqa: E402
from shared import sim  # noqa: E402


class TestSimulator(unittest.TestCase):
    def test_same_seed_same_run(self):
        a = sim.run(30, seed=11)
        b = sim.run(30, seed=11)
        self.assertEqual([r.ttft_ms for r in a.requests], [r.ttft_ms for r in b.requests])

    def test_healthy_afternoon_has_only_background_errors(self):
        r = sim.run(120, start=720)
        ok = sum(x.ok for x in r.requests) / len(r.requests)
        self.assertTrue(0.999 <= ok < 1.0)


class TestPercentiles(unittest.TestCase):
    def test_mean_describes_nobody(self):
        t = p.tail_story()
        self.assertLess(t["mean"], t["p50"])          # cache hits pull the mean below the median
        self.assertGreater(t["p99"], t["p50"])

    def test_percentiles_do_not_average(self):
        a = p.averaged_p95()
        self.assertLess(a["mean_of_p95s"], a["true_p95"])

    def test_histograms_merge_but_estimate_coarsely(self):
        m = p.merged_histograms()
        self.assertTrue(m["p95_a"] < m["true_p95"] < m["p95_b"])
        self.assertGreater(abs(m["from_histogram"] - m["true_p95"]) / m["true_p95"], 0.1)

    def test_histogram_interpolation(self):
        cum = p.histogram([50, 150, 300, 400, 900], [100, 500, 1000])
        self.assertEqual(cum, [1, 4, 5])
        self.assertAlmostEqual(p.percentile_from_histogram(cum, 50, [100, 500, 1000]), 300.0)


class TestAvailability(unittest.TestCase):
    def test_downtime_budgets(self):
        self.assertEqual([p.downtime_minutes(t) for t in (0.99, 0.999, 0.9995)], [403.2, 40.3, 20.2])

    def test_chain_is_worse_than_its_worst_part(self):
        self.assertLess(p.serial(0.9995, 0.999, 0.998), 0.998)

    def test_redundancy_and_its_common_cause(self):
        self.assertEqual(p.parallel(0.995, 0.995), 0.999975)
        self.assertLess(p.correlated_parallel(0.995, 0.995, 0.999), 0.999)

    def test_retries_help_until_they_hurt(self):
        self.assertEqual(p.retry_success(0.1, 3), 0.999)
        self.assertLess(p.retry_success(0.6, 3), 0.8)
        self.assertGreater(p.retry_load(0.6, 3), 1.9)

    def test_repair_time(self):
        self.assertEqual(p.availability_from_repair(300, 1), 0.996678)


class TestQueues(unittest.TestCase):
    def test_hockey_stick(self):
        self.assertEqual([p.mm1_wait(1.0, u) for u in (0.5, 0.8, 0.9, 0.95)], [2.0, 5.0, 10.0, 20.0])

    def test_simulation_agrees_with_formula(self):
        for u in (0.5, 0.8):
            self.assertAlmostEqual(p.simulate_queue(u), p.mm1_wait(1.0, u), delta=0.1 * p.mm1_wait(1.0, u))

    def test_littles_law_and_fan_out(self):
        self.assertEqual(p.littles_law(0.82, 7.5), 6.15)
        self.assertEqual(p.fan_out_slow(0.01, 20), 0.1821)


class TestBudgetsAndSamples(unittest.TestCase):
    def test_burn_rate(self):
        self.assertEqual(p.burn_rate(0.05, 0.99), 5.0)
        self.assertEqual(p.hours_to_exhaustion(5.0), 134.4)

    def test_judge_interval_holds_the_truth(self):
        j = p.judged_quality()
        lo, hi = j["interval"]
        self.assertTrue(lo <= j["true_rate"] <= hi)
        self.assertGreater(hi - lo, 0.05)


if __name__ == "__main__":
    unittest.main()
