import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solutions import (s00_retry_budget, s02_hourly_cost, s05_backoff, s06_slow_growth, s08_seeds,  # noqa: E402
                       s10_seeds, s11_reminder, s12_spread, s12_times, s13_kill_time, s14_slice_size,
                       s15_small_bug, s16_secondary, s17_no_margin, s18_synthetic_probes)
from solutions import (s00_interval, s02_tenants, s03_slow_traces, s05_last_resort, s06_budgets,  # noqa: E402
                       s11_owners, s13_seeds, s14_judge_gate, s15_two_at_once, s16_six, s18_wrong_dx,
                       s18_busy_b, s11_midnight)
from ch11 import chatops  # noqa: E402
from ch12 import postmortem as pm  # noqa: E402
from ch16 import oncall  # noqa: E402


class TestFoundations(unittest.TestCase):
    def test_a_retry_budget_caps_the_load(self):
        r = s00_retry_budget.run()
        self.assertEqual(r[0.6]["budget"], 1.1)
        self.assertGreater(r[0.6]["no budget"], 1.9)

    def test_hourly_cost_breaches_more_often_than_daily(self):
        b = s02_hourly_cost.breaches()
        self.assertGreater(b["hours over"], b["days over"])


class TestResilience(unittest.TestCase):
    def test_a_doubling_cooldown_fails_fewer(self):
        self.assertLess(s05_backoff.failures("doubling"), s05_backoff.failures("fixed"))

    def test_growing_by_one_wastes_fewer_requests(self):
        c = s06_slow_growth.compare()
        self.assertLess(c[1]["waited and failed"], c[5]["waited and failed"] / 2)

    def test_the_double_fault_hypothesis_rarely_holds(self):
        r = s08_seeds.robustness()
        self.assertEqual(r["provider-a down"], 20)
        self.assertLessEqual(r["provider-a down while provider-b is slow"], 2)


class TestAIOps(unittest.TestCase):
    def test_busy_mode_on_lost_gpus_has_not_earned_level_two(self):
        e = s10_seeds.earned()
        self.assertGreater(e[("busy mode", "GPUs lost")][1], 0)
        self.assertEqual(e[("restart serving pods", "stuck model server")], (10, 0))

    def test_a_missed_check_is_reminded_once_due(self):
        self.assertEqual(s11_reminder.reminders(chatops.CHANNEL, 70), [])
        self.assertEqual(len(s11_reminder.reminders(chatops.CHANNEL, 81)), 1)

    def test_a_changed_time_is_caught(self):
        self.assertEqual(s12_times.stray_times(pm.draft()), [])
        self.assertEqual(s12_times.stray_times(pm.draft().replace("busy mode at 12:02", "busy mode at 12:20")),
                         ["12:20"])

    def test_busy_mode_saved_on_every_seed(self):
        self.assertTrue(s12_spread.spread()["saved, every seed"])


class TestOperations(unittest.TestCase):
    def test_freezing_before_the_route_avoids_it(self):
        f = s13_kill_time.by_freeze()
        self.assertLess(f["12:26"]["bad"], f["12:38"]["bad"])
        self.assertLess(f["12:38"]["bad"], f["12:50"]["bad"])

    def test_a_larger_slice_flags_more_often(self):
        f = s14_slice_size.flagged()
        self.assertEqual(f[3200], 10)
        self.assertLess(f[400], f[3200])

    def test_a_one_percent_bug_passes_the_canary(self):
        self.assertEqual(s15_small_bug.canary_for(0.01)["decision"], "promote")

    def test_the_secondary_moves_pages_without_changing_the_total(self):
        self.assertEqual(sum(s16_secondary.with_secondary().values()), len(oncall.PAGES))

    def test_without_the_margin_servers_arrive_late(self):
        self.assertEqual(s17_no_margin.late_servers(True), 0)
        self.assertGreater(s17_no_margin.late_servers(False), 3)

    def test_synthetic_probes_stop_user_failures(self):
        h = s18_synthetic_probes.hour("synthetic probes")
        self.assertEqual(h["to provider-a after the first minute"], 0)
        self.assertGreaterEqual(h["available %"], 99)



class TestMore(unittest.TestCase):
    def test_a_two_point_interval_needs_more_answers_than_an_hour_has(self):
        n = s00_interval.needed()
        self.assertGreater(s00_interval.share_of_afternoon(n)["share to judge"], 1)

    def test_every_tenant_overspent_on_day_three(self):
        self.assertTrue(all(v["day's budget spent"] > 1 for v in s02_tenants.day_by_tenant().values()))

    def test_slow_traces_name_the_same_stage(self):
        c = s03_slow_traces.compare()
        self.assertEqual(next(iter(c["random 5%"]["slowest"])), next(iter(c["slow kept + 1%"]["slowest"])))

    def test_a_last_resort_keeps_answering(self):
        a, b = s05_last_resort.both_down("breaker"), s05_last_resort.both_down("breaker, last resort")
        self.assertGreater(b["available %"], a["available %"] + 10)
        self.assertLess(b["right %"], a["right %"])

    def test_degrading_spends_the_least_of_both_budgets(self):
        d = s06_budgets.spent("degrade, then shed")
        self.assertLess(d["availability budget %"], s06_budgets.spent("no plan")["availability budget %"])
        self.assertEqual(d["first-token budget %"], 0.0)

    def test_open_items_have_owners(self):
        self.assertIn("sadia", s11_owners.by_owner(chatops.CHANNEL))

    def test_narrow_and_early_is_best_on_every_seed(self):
        self.assertTrue(all(v["narrow + early best"] for v in s13_seeds.check().values()))

    def test_the_judge_gate_fails_j3(self):
        self.assertTrue(s14_judge_gate.judge_gate("j2")["passes"])
        self.assertFalse(s14_judge_gate.judge_gate("j3")["passes"])

    def test_two_at_a_time_falls_between(self):
        r = s15_two_at_once.two_at_a_time()
        cost = [r[p]["provider cost, taka"] for p in r]
        self.assertEqual(cost, sorted(cost, reverse=True))

    def test_six_people_still_share_unevenly(self):
        pages = s16_six.six_people()["pages"]
        self.assertGreaterEqual(max(pages.values()), 3 * min(pages.values()))

    def test_a_wrong_diagnosis_with_a_narrow_remedy_does_no_harm(self):
        w = s18_wrong_dx.wrong()
        self.assertTrue(w["staging verified"])
        self.assertLessEqual(w["bad with"], w["bad without"])

    def test_the_rack_a_patterns_miss_an_index_cause_until_extended(self):
        self.assertIn("Cause, as people found it:\nWhat was done", s11_midnight.note())
        n = s11_midnight.note(s11_midnight.INDEX_FACTS)
        self.assertIn("old attendance policy", n.split("What was done")[0])
        self.assertEqual(chatops.score(n)["unsupported"], [])

    def test_provider_b_quota_does_not_bind_in_the_game_day(self):
        self.assertEqual(s18_busy_b.game_day_busy_b()["available %"], 98.97)


if __name__ == "__main__":
    unittest.main()
