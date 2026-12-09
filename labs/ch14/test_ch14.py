import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch14 import registry as r  # noqa: E402

V1, V2, V21 = "small-3b v1", "small-3b v2", "small-3b v2.1"


class TestRegistry(unittest.TestCase):
    def test_after_eid_the_runbook_had_no_owner_version_gate_or_rollback(self):
        found = r.audit(r.AFTER_EID, r.RUNBOOK_V2)
        for gap in ("no owner", "no pinned version", "no gate", "no rollback target"):
            self.assertIn(f"runbook remediation: {gap}", found)

    def test_the_judge_was_unpinned_and_the_wide_restart_was_flagged(self):
        found = r.audit(r.AFTER_EID, r.RUNBOOK_V2)
        self.assertIn("judge judge: no pinned version", found)
        self.assertTrue(any("is wide" in f for f in found))

    def test_by_june_the_audit_is_clean(self):
        self.assertEqual(r.audit(r.JUNE, r.RUNBOOK_V3), [])

    def test_runbook_v3_is_better_on_the_eid_afternoon(self):
        self.assertLess(r.runbook_on_eid("restart the scheduler"), r.runbook_on_eid("restart serving pods"))


class TestFallbackMigration(unittest.TestCase):
    def test_v2_looks_no_worse_overall_and_the_overall_gate_promotes_it(self):
        self.assertAlmostEqual(r.compare(V1, V2)["all"]["points"], 0.0, delta=1.0)
        self.assertTrue(r.decide_overall_only(V1, V2))

    def test_the_bangla_slice_shows_the_regression(self):
        c = r.compare(V1, V2)
        self.assertTrue(c["bn"]["regression"])
        self.assertGreater(c["en"]["points"], 3)

    def test_changing_the_judge_at_the_same_time_hides_it(self):
        c = r.compare(V1, V2, judge_new="j3")
        self.assertFalse(c["bn"]["regression"])
        self.assertGreater(c["all"]["points"], 5)

    def test_the_eid_replay_scores_v2_lower(self):
        self.assertLess(r.eid_evidence(V2)["goodput"], r.eid_evidence(V1)["goodput"])

    def test_both_pieces_of_evidence_together_reject_v2_on_every_seed(self):
        self.assertTrue(all(not r.decide(V1, V2, s)["promote"] for s in range(1, 6)))

    def test_v2_1_is_promoted(self):
        d = r.decide(V1, V21)
        self.assertTrue(d["promote"])
        self.assertGreater(d["eid goodput"][1], d["eid goodput"][0])


if __name__ == "__main__":
    unittest.main()
