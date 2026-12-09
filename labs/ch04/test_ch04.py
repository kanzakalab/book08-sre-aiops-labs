import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch04 import alerting as a  # noqa: E402
from ch02 import slos  # noqa: E402


class TestMechanics(unittest.TestCase):
    def test_window_totals_match_a_direct_sum(self):
        counts = {m: [1, m % 2, 1, 0, 1, m % 3 == 0, 0.5] for m in range(100)}
        w = a.Window(counts, 0, 100)
        direct = [sum(counts[m][i] for m in range(40, 70)) for i in range(7)]
        self.assertEqual(w.total(70, 30), direct)

    def test_a_rule_that_keeps_firing_is_one_notification(self):
        fired = [(m, "r", "page") for m in range(100, 160)] + [(m, "r", "page") for m in range(200, 210)]
        self.assertEqual([n[0] for n in a.notifications(fired, quiet=30)], [100, 200])

    def test_nearby_notifications_group_into_one_thread(self):
        notes = [(100, "x", "page"), (130, "y", "page"), (400, "x", "page")]
        self.assertEqual(len(a.grouped(notes, gap=60)), 2)


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = a.summary()

    def test_september_pages_often_and_misses_three(self):
        old = self.s["september"]
        self.assertEqual(old["pages"], 21)
        self.assertEqual(old["missed"], ["stale index", "prompt bloat", "bad prompt release"])
        self.assertGreater(old["stray pages"], old["pages"] // 2)

    def test_burn_rates_miss_nothing(self):
        self.assertEqual(self.s["burn rate"]["missed"], [])

    def test_burn_rates_at_least_halve_the_pages_with_none_stray(self):
        new, old = self.s["burn rate"], self.s["september"]
        self.assertLessEqual(new["pages"] * 2, old["pages"])
        self.assertEqual(new["stray pages"], 0)
        self.assertEqual(new["night pages"], 0)

    def test_cost_is_a_ticket_not_a_page(self):
        notes = a.notifications(a.burn_alerts(a.month(7), 0, 28 * a.DAY))
        r = a.replay(notes)
        self.assertEqual(r["incidents"]["prompt bloat"]["as"], "ticket")

    def test_quality_pages_on_the_stale_index_within_twenty_minutes(self):
        self.assertLessEqual(self.s["burn rate"]["detect"]["stale index"], 20)

    def test_eight_pages_form_four_threads(self):
        self.assertEqual(self.s["burn rate"]["pages"], 8)
        self.assertEqual(self.s["burn rate"]["threads"], 4)


class TestEvidence(unittest.TestCase):
    def test_quality_alerts_need_ten_times_the_default_judged_sample(self):
        thin, full = a.judged_per_minute(slos.month(7)), a.judged_per_minute(a.month(7))
        self.assertGreater(full, 8 * thin)


if __name__ == "__main__":
    unittest.main()
