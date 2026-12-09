import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch11 import chatops as c  # noqa: E402

NOTE = c.timeline_note(c.CHANNEL)


class TestSummary(unittest.TestCase):
    def test_a_summary_of_recent_messages_misses_what_scrolled_away(self):
        s = c.score(c.last_messages_note(c.CHANNEL))
        self.assertEqual(s["facts"], 4)
        self.assertIn("what not to do", s["missing"])

    def test_it_reads_the_mood_and_says_resolved(self):
        self.assertEqual(c.score(c.last_messages_note(c.CHANNEL))["unsupported"], ["says resolved"])


class TestTimelineNote(unittest.TestCase):
    def test_the_note_has_every_fact_and_nothing_unsupported(self):
        s = c.score(NOTE)
        self.assertEqual((s["facts"], s["unsupported"]), (7, []))

    def test_every_quoted_line_is_a_message_from_the_channel(self):
        said = {m for _, _, m in c.CHANNEL}
        quoted = re.findall(r"^\d\d:\d\d \w+: (.*)$", NOTE, re.M)
        self.assertTrue(quoted)
        self.assertTrue(all(q in said for q in quoted))

    def test_a_warning_from_minute_seven_survives_to_the_handoff(self):
        self.assertIn("12:07 jasim: DO NOT restart serving pods", NOTE)

    def test_an_ask_is_closed_by_the_matching_done(self):
        k = c.keep_timeline(c.CHANNEL)
        self.assertEqual(len(k["open"]), 1)
        self.assertIn("hold the batch", k["open"][0])

    def test_burning_now_is_the_latest_burn_not_the_page(self):
        self.assertIn("Burning now: 12:47 agent: Availability burn 13.7x over 60 min, 0.0x over the last 10", NOTE)

    def test_the_note_is_short(self):
        self.assertLess(c.score(NOTE)["words"], 250)


class TestConventions(unittest.TestCase):
    def test_without_markers_the_timeline_loses_four_facts(self):
        self.assertEqual(c.score(c.timeline_note(c.strip_markers(c.CHANNEL)))["facts"], 3)

    def test_a_classifier_restores_them_without_changing_any_message(self):
        restored = c.classify(c.strip_markers(c.CHANNEL))
        self.assertEqual(c.score(c.timeline_note(restored))["facts"], 7)
        plain = c.strip_markers(c.CHANNEL)
        for (_, _, a), (_, _, b) in zip(plain, restored):
            self.assertTrue(b.endswith(a))


if __name__ == "__main__":
    unittest.main()
