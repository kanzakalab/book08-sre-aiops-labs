import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch17 import capacity as c  # noqa: E402


class TestWarning(unittest.TestCase):
    def test_history_is_under_capacity_and_growing(self):
        s = c.peaks()
        self.assertLess(max(s[c.HISTORY - 7:c.HISTORY]), c.CAGE_RPM)
        self.assertGreater(max(s[c.HISTORY - 7:c.HISTORY]), max(s[:7]) + 10)

    def test_last_weeks_peak_never_warns(self):
        self.assertEqual(c.warning("last week's peak"), {"event": 0, "trend": 0})

    def test_the_trend_warns_of_growth_but_not_of_an_event(self):
        w = c.warning("trend")
        self.assertEqual(w["event"], 0)
        self.assertGreaterEqual(w["trend"], c.LEAD)

    def test_the_calendar_gives_a_fortnight_before_the_event(self):
        self.assertGreaterEqual(c.warning("trend and calendar")["event"], c.LEAD)

    def test_the_trend_warning_holds_on_other_seeds(self):
        for seed in range(1, 6):
            self.assertGreaterEqual(c.warning("trend and calendar", seed)["trend"], c.LEAD)


class TestPlanning(unittest.TestCase):
    def test_one_long_projection_can_be_three_weeks_late(self):
        s = c.peaks()
        self.assertGreater(c.crossing_day(s, c.HISTORY) - c.episodes()["trend"][1], 14)

    def test_weekly_reforecasts_get_the_server_in_before_the_breach(self):
        for seed in range(1, 11):
            self.assertGreater(c.order_day(seed)["spare days"], 0)

    def test_a_fortnight_is_less_than_a_servers_lead_time(self):
        self.assertLess(c.LEAD, c.SERVER_LEAD_DAYS)

    def test_the_event_spend_is_forecast_pessimistically_and_within_budget(self):
        e = c.event_spend()
        self.assertGreater(e["forecast taka"], e["actual taka"])
        self.assertLess(e["forecast taka"], e["budget taka"])

    def test_no_overflow_below_capacity(self):
        self.assertEqual(c.overflow_per_day(60), 0.0)


if __name__ == "__main__":
    unittest.main()
