import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch13 import incident as i  # noqa: E402

RUNS = {k: i.outcome(v) for k, v in i.runs().items()}


class TestWhatTheAgentDid(unittest.TestCase):
    def test_it_restarted_every_pod_then_routed_to_the_refusing_provider(self):
        self.assertEqual([a for _, a in i.agent()], ["restart serving pods", "route away from provider-a"])

    def test_its_guardrail_passed_because_refusals_were_not_errors(self):
        at = i.agent()[0][0]
        self.assertTrue(i.guardrail_as_built(i.replay(), at - 3))
        self.assertFalse(i.guardrail_counting_refusals(i.replay(), at - 3))

    def test_restarting_every_pod_cost_more_than_restarting_the_scheduler(self):
        w = i.restart_window()
        self.assertGreater(w["the scheduler"] - w["every pod"], 10)

    def test_routing_to_the_refusing_provider_made_it_worse(self):
        self.assertGreater(RUNS["agent alone, never frozen"]["bad"], RUNS["agent's restart only"]["bad"] + 400)


class TestTheResponse(unittest.TestCase):
    def test_the_kill_switch_undid_the_route(self):
        self.assertLess(RUNS["agent frozen at 12:38"]["bad"], RUNS["agent alone, never frozen"]["bad"])

    def test_the_plan_more_than_halved_what_users_felt(self):
        self.assertLess(RUNS["frozen, then the plan at 12:44"]["bad"], 0.6 * RUNS["agent frozen at 12:38"]["bad"])

    def test_the_plan_refused_a_few_early_instead_of_many_late(self):
        r = RUNS["frozen, then the plan at 12:44"]
        self.assertGreater(r["refused early"], 0)
        self.assertGreater(r["answered %"], RUNS["agent frozen at 12:38"]["answered %"] + 5)

    def test_staff_kept_their_reserve(self):
        self.assertGreater(RUNS["frozen, then the plan at 12:44"]["staff answered %"], 90)

    def test_a_narrow_remedy_and_an_early_plan_would_have_held_ninety_five_percent(self):
        self.assertGreaterEqual(RUNS["scheduler, plan at 12:10"]["answered %"], 94)

    def test_doing_nothing_was_worst(self):
        self.assertEqual(max(RUNS, key=lambda k: RUNS[k]["bad"]), "nobody acts")


if __name__ == "__main__":
    unittest.main()
