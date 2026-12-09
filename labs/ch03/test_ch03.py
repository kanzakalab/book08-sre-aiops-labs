import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ch03 import observe as o  # noqa: E402
from shared import sim  # noqa: E402


class TestCardinality(unittest.TestCase):
    def test_bounded_labels_stay_small(self):
        c = o.cardinality_report()
        self.assertEqual(c["plus model and prompt"], 4500)

    def test_per_user_label_explodes(self):
        c = o.cardinality_report()
        self.assertGreater(c["plus user"], 10_000 * c["plus model and prompt"])


class TestHistograms(unittest.TestCase):
    def test_share_under_a_bound_is_exact(self):
        r = sim.run(60, start=720, seed=3)
        exact = sum(x.ttft_ms <= 2000 for x in r.requests if x.ok) / sum(x.ok for x in r.requests)
        self.assertAlmostEqual(o.share_under(o.ttft_histograms(r), 2000), round(exact, 4))


class TestTraces(unittest.TestCase):
    def test_spans_carry_genai_attributes(self):
        r = sim.run(60, start=720, seed=7)
        t = next(t for t in r.traces if t["spans"][-1][0] == "stream")
        chat = next(s for s in o.otel_spans(t) if s["name"] == "chat")
        for k in ("gen_ai.operation.name", "gen_ai.request.model", "gen_ai.usage.input_tokens",
                  "gen_ai.usage.output_tokens"):
            self.assertIn(k, chat["attributes"])

    def test_traces_point_at_retrieval(self):
        r = sim.run(120, start=720, seed=7, faults=[sim.Fault("slow_retrieval", 720, 840, factor=1800)])
        s = o.slowest_stage(r.traces)
        self.assertEqual(next(iter(s)), "retrieve")
        self.assertGreater(s["retrieve"], 0.6)


class TestPrivacy(unittest.TestCase):
    def test_redacts_latin_identifiers(self):
        self.assertEqual(o.redact("Customer 01712345678, account 1234567890123, asks about card fee"),
                         "Customer [PHONE], account [ACCOUNT], asks about card fee")

    def test_redacts_bangla_digits_and_keeps_words(self):
        word = "গ্রাহক"
        phone = "".join(chr(0x09E6 + int(d)) for d in "01712345678")
        self.assertEqual(o.redact(word + " " + phone), word + " [PHONE]")

    def test_pseudonyms_are_stable_and_keyed(self):
        a = o.pseudonym("staff-17", b"k1")
        self.assertEqual(a, o.pseudonym("staff-17", b"k1"))
        self.assertNotEqual(a, o.pseudonym("staff-17", b"k2"))

    def test_every_judged_wrong_answer_is_kept(self):
        v = o.log_volume(sim.run(240, start=660, seed=7))
        self.assertTrue(v["judged_wrong_all_kept"])
        self.assertLess(v["share_kept"], 0.03)


class TestView(unittest.TestCase):
    def test_gpu_loss_is_unavailable_slow_and_expensive_but_still_good(self):
        r = sim.run(180, start=660, seed=7, faults=[sim.Fault("gpu_loss", 720, 780, factor=0.6)])
        healthy, lost = o.view(r, 660, 720), o.view(r, 720, 780)
        self.assertTrue(all(healthy[k][1] for k in ("available", "good", "fast", "affordable")))
        self.assertEqual([lost[k][1] for k in ("available", "good", "fast", "affordable")], [False, True, False, False])
        self.assertGreater(lost["why"]["provider-a"]["cost_share"], 0.9)


if __name__ == "__main__":
    unittest.main()
