import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch05 import providers as p  # noqa: E402


class TestOutage(unittest.TestCase):
    def setUp(self):
        self.o = {n: p.outcome(p.run("outage", n)) for n in p.ROUTERS}

    def test_one_provider_loses_a_fifth_of_requests(self):
        self.assertLess(self.o["one provider"]["available"], 0.80)

    def test_a_router_that_forgets_does_worse_than_one_that_remembers(self):
        self.assertLess(self.o["two, by errors"]["available"], 0.90)
        self.assertGreater(self.o["two, breaker"]["available"], 0.99)

    def test_the_breaker_spends_little_of_the_month(self):
        self.assertLessEqual(p.budget_share(p.run("outage", "two, breaker")), 0.02)
        self.assertGreater(p.budget_share(p.run("outage", "one provider")), 0.30)

    def test_staying_up_costs_more(self):
        self.assertGreater(self.o["two, breaker"]["taka per question"], self.o["one provider"]["taka per question"])


class TestSlow(unittest.TestCase):
    def setUp(self):
        self.o = {n: p.outcome(p.run("slow", n)) for n in p.ROUTERS}

    def test_a_slow_provider_is_invisible_to_errors(self):
        self.assertGreater(self.o["two, breaker"]["available"], 0.99)
        self.assertLess(self.o["two, breaker"]["first token under 2 s"], 0.85)

    def test_watching_slowness_restores_the_first_token(self):
        self.assertGreater(self.o["two, breaker on slowness"]["first token under 2 s"], 0.95)

    def test_without_headroom_the_cage_queue_is_slow(self):
        self.assertLess(self.o["slowness breaker, no headroom"]["first token under 2 s"], 0.6)


class TestQuota(unittest.TestCase):
    def test_eid_overflow_fits_the_quota_on_paper(self):
        self.assertLess(p.overflow_rpm(p.eid()), p.sim.BACKENDS["provider-b"]["rpm"])
        self.assertGreater(p.outcome(p.eid())["available"], 0.98)

    def test_a_provider_holding_customers_back_breaks_it(self):
        self.assertLess(p.outcome(p.eid(100))["available"], 0.95)
        self.assertGreater(p.budget_share(p.eid(100)), 0.30)

    def test_month_size(self):
        self.assertEqual(round(p.month_requests()), 824863)


if __name__ == "__main__":
    unittest.main()
