import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch12 import postmortem as p  # noqa: E402
from ch11 import chatops  # noqa: E402

DRAFT = p.draft()


class TestDraft(unittest.TestCase):
    def test_the_draft_passes_all_three_checks(self):
        self.assertEqual(p.check(DRAFT), {"untraceable numbers": [], "blame": [], "actions": 3, "unowned actions": []})

    def test_it_has_every_section(self):
        for s in ("Summary", "Impact", "Timeline", "What happened", "What helped", "Action items"):
            self.assertIn(f"## {s}", DRAFT)

    def test_its_timeline_quotes_the_channel_in_time_order(self):
        lines = re.findall(r"^- (\d\d:\d\d) \w+: (.*)$", DRAFT, re.M)
        said = {m for _, _, m in chatops.CHANNEL}
        self.assertTrue(all(m in said for _, m in lines))
        times = [t for t, _ in lines if "rack A" not in _]
        self.assertEqual(times[:12], sorted(times[:12]))

    def test_it_is_written_in_seconds(self):
        self.assertLess(p.timed_draft()[1], 10.0)


class TestImpact(unittest.TestCase):
    def test_the_numbers_come_from_the_record(self):
        i = p.impact()
        self.assertEqual((i["failed"], i["budget %"]), (284, 6.9))

    def test_users_felt_it_before_the_page(self):
        self.assertGreaterEqual(p.PAGE - p.impact_start(), 15)

    def test_busy_mode_cut_what_users_felt_by_more_than_half(self):
        i = p.impact()
        self.assertLess(2 * i["bad with busy mode"], i["bad without busy mode"])


class TestChecks(unittest.TestCase):
    def test_a_free_written_postmortem_fails_all_three(self):
        c = p.check(p.NAIVE)
        self.assertEqual(c["untraceable numbers"], ["2000", "90"])
        self.assertEqual(len(c["blame"]), 1)
        self.assertEqual(len(c["unowned actions"]), 2)

    def test_one_changed_number_is_caught(self):
        self.assertEqual(p.check(DRAFT.replace("284 failed", "300 failed"))["untraceable numbers"], ["300"])

    def test_naming_a_person_without_blame_is_allowed(self):
        self.assertEqual(p.check("## What helped\n- imran racked the spare server.")["blame"], [])


if __name__ == "__main__":
    unittest.main()
