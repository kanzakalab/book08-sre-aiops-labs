import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch16 import oncall as o  # noqa: E402

LOAD = o.load()


class TestLoad(unittest.TestCase):
    def test_the_quarter_had_two_pages_a_week_a_third_at_night(self):
        q = o.quarter()
        self.assertEqual(q["pages"], 24)
        self.assertEqual(q["at night"], 8)

    def test_most_pages_nobody_needed_to_act_on_came_at_night(self):
        q = o.quarter()
        self.assertGreater(q["no action at night"], q["no action"] / 2)

    def test_the_eid_week_fell_to_nabila_and_was_the_worst_week(self):
        self.assertEqual(o.ROTATION[7 % len(o.ROTATION)], "nabila")
        self.assertEqual(LOAD["nabila"]["worst week"], max(v["worst week"] for v in LOAD.values()))

    def test_load_is_uneven_by_luck_not_by_weeks(self):
        weeks = {v["weeks"] for v in LOAD.values()}
        self.assertLessEqual(max(weeks) - min(weeks), 1)
        self.assertGreaterEqual(max(v["pages"] for v in LOAD.values()), 3 * min(v["pages"] for v in LOAD.values()))

    def test_morning_tickets_leave_three_night_pages(self):
        self.assertEqual(o.nights_after_change(), 3)


class TestToil(unittest.TestCase):
    def test_every_choice_cuts_at_least_thirty_percent_within_budget(self):
        for kw in ({"key": "loudest"}, {}, {"first": o.ROOT_CAUSES}):
            c = o.cut(o.TOIL, o.choose(o.TOIL, **kw))
            self.assertGreaterEqual(c["cut %"], 30)
            self.assertLessEqual(c["build hours"], o.BUDGET_HOURS)

    def test_ratio_alone_skips_the_root_cause(self):
        self.assertNotIn("re-run a stalled index refresh", [t[0] for t in o.choose(o.TOIL)])

    def test_root_causes_first_includes_it(self):
        self.assertIn("re-run a stalled index refresh", [t[0] for t in o.choose(o.TOIL, first=o.ROOT_CAUSES)])

    def test_approving_the_agent_is_never_automated(self):
        for kw in ({"key": "loudest"}, {}, {"first": o.ROOT_CAUSES}):
            self.assertNotIn("approve the agent's level-1 proposals", [t[0] for t in o.choose(o.TOIL, **kw)])

    def test_toil_is_measured_in_hours_a_week(self):
        self.assertAlmostEqual(o.toil_hours(o.TOIL), 11.4, places=1)


if __name__ == "__main__":
    unittest.main()
