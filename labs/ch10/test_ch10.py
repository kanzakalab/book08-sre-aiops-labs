import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch10 import rca  # noqa: E402


def rows(s):
    return {r[0]: r for r in s["rows"]}


class TestDiagnosis(unittest.TestCase):
    def test_the_agent_names_the_cause_in_eight_of_ten(self):
        self.assertEqual(rca.scorecard(rca.RUNBOOK_V2, 2)["right cause"], 8)

    def test_the_guardrail_sees_a_failing_cage_only_when_it_is_failing(self):
        def failing(name):
            d = rca.diagnose(name)
            return rca.cage_failing(rca.run(name), d["seen_at"])
        self.assertTrue(failing("stuck model server"))
        self.assertFalse(failing("traffic surge"))
        self.assertFalse(failing("GPUs lost"))


class TestSeptemberRunbook(unittest.TestCase):
    def setUp(self):
        self.s = rca.scorecard(rca.RUNBOOK_V1, 3)

    def test_acting_alone_on_the_old_runbook_harms_four(self):
        self.assertEqual(self.s["harmed"], 4)
        self.assertTrue(all(r[2] == "restart serving pods" for r in self.s["rows"] if r[6] == "harmed"))

    def test_a_restart_under_load_doubles_what_users_feel(self):
        r = rows(self.s)["traffic surge"]
        self.assertGreater(r[5], 2 * r[4] - 1)

    def test_a_restart_when_gpus_are_lost_makes_it_several_times_worse(self):
        r = rows(self.s)["GPUs lost"]
        self.assertGreater(r[5], 3 * r[4])


class TestAprilRunbook(unittest.TestCase):
    def setUp(self):
        self.s = rca.scorecard(rca.RUNBOOK_V2, 2)

    def test_the_new_runbook_chooses_well_and_helps_most(self):
        self.assertEqual(self.s["right remedy"], 8)
        self.assertGreaterEqual(self.s["helped"], 8)
        self.assertLessEqual(self.s["harmed"], 1)

    def test_a_restart_still_fixes_a_stuck_server(self):
        r = rows(self.s)["stuck model server"]
        self.assertEqual(r[2], "restart serving pods")
        self.assertLess(r[5], 0.3 * r[4])

    def test_busy_mode_for_a_loss_users_barely_felt_costs_more_than_it_saves(self):
        self.assertEqual(rows(self.s)["GPUs lost"][6], "harmed")

    def test_waiting_for_approval_leaves_users_hurt_longer(self):
        one = sum(r[5] for r in rca.scorecard(rca.RUNBOOK_V2, 1)["rows"])
        two = sum(r[5] for r in self.s["rows"])
        self.assertGreater(one, two)

    def test_only_the_restart_cannot_be_undone(self):
        self.assertEqual([k for k, v in rca.ACTIONS.items() if not v["reversible"]], ["restart serving pods"])


if __name__ == "__main__":
    unittest.main()
