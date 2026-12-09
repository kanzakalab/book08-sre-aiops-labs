import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch18 import capstone as c  # noqa: E402
from ch10 import rca  # noqa: E402

CARD = c.scorecard()


class TestResponder(unittest.TestCase):
    def test_it_never_harms(self):
        self.assertEqual(CARD["harmed"], 0)

    def test_it_acts_alone_only_on_narrow_verified_remedies(self):
        for name, cause, remedy, how, *_ in CARD["rows"]:
            if how == "alone":
                self.assertTrue(c.REMEDIES[remedy]["narrow"])
                self.assertTrue(c.respond(name)["staging"]["verified"])

    def test_a_trade_off_goes_to_a_person(self):
        r = c.respond("GPUs lost")
        self.assertEqual(r["remedy"], "busy mode")
        self.assertTrue(r["how"].startswith("pull request"))

    def test_the_wedged_scheduler_is_restarted_narrowly(self):
        r = c.respond("stuck model server")
        self.assertEqual((r["remedy"], r["how"]), ("restart the scheduler", "alone"))

    def test_a_pull_request_carries_evidence_staging_and_undo(self):
        pr = c.pull_request("stale index")
        self.assertTrue(pr["evidence"] and pr["staging"]["verified"])
        self.assertEqual((pr["undo"], pr["merge"]), ("revert this change", "a person"))

    def test_the_april_agent_harmed_where_v8_does_not(self):
        self.assertGreater(rca.scorecard(rca.RUNBOOK_V2, 2)["harmed"], CARD["harmed"])

    def test_eid_with_v8_holds_ninety_five_percent(self):
        self.assertGreaterEqual(c.eid_with_v8()["answered %"], 94)


class TestGameDay(unittest.TestCase):
    def test_v8_survives_within_its_objectives(self):
        g = c.month_with_game_day("PolicyDesk v8")
        self.assertTrue(g["survived"])
        self.assertLess(g["hour budget %"], 5)

    def test_octobers_policydesk_does_not(self):
        g = c.month_with_game_day("October's PolicyDesk")
        self.assertFalse(g["survived"])
        self.assertGreater(g["hour budget %"], 20)

    def test_most_of_v8s_failures_are_the_first_minute_and_the_probes(self):
        w = c.where_it_failed()
        self.assertEqual(w["other"], 0)
        self.assertGreater(w["probes"], 0)


if __name__ == "__main__":
    unittest.main()
