"""Chapter 7: releasing prompts and models like code. A canary of a new prompt beside the old one, judged
on quality and cost minute by minute, rolled back or promoted by rule, and what each choice of canary
share and judging rate costs in time and in wrong answers.

Run: python3 labs/ch07/release.py
"""
import functools
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

START, MINUTES = 10 * 60, 6 * 60        # a working day from 10:00
OLD, NEW = "p8", "p9"

CANDIDATES = {                          # what the new prompt really does, unknown to the canary
    "good": [],
    "clearly worse": [sim.Fault("bad_prompt", START, START + MINUTES, NEW, 0.85)],
    "subtly worse": [sim.Fault("bad_prompt", START, START + MINUTES, NEW, 0.96)],
    "more expensive": [sim.Fault("prompt_cost", START, START + MINUTES, NEW, 1.4)],
}

Z_WORSE = 2.33          # one-sided, about 1% chance of rolling back a prompt that is no worse
MIN_DROP = 0.02         # and the drop must be at least two points to matter
COST_LIMIT = 1.15       # roll back a prompt that costs 15% more per answer
MIN_JUDGED = 50         # judged canary answers before any quality decision
PROMOTE_AT = 400        # judged canary answers with no rollback before promotion


@functools.lru_cache(maxsize=None)
def run(candidate: str, share: float, judge_all: bool = True, seed: int = 7):
    """The day with a canary. With `judge_all`, every canary and baseline answer is judged, as PolicyDesk
    does during a release; otherwise the usual one in ten."""
    saved, sim.JUDGE_SAMPLE = sim.JUDGE_SAMPLE, (1.0 if judge_all else sim.JUDGE_SAMPLE)
    try:
        return sim.run(MINUTES, start=START, seed=seed, faults=CANDIDATES[candidate], canary=(share, NEW))
    finally:
        sim.JUDGE_SAMPLE = saved


def z_worse(good_c, n_c, good_b, n_b) -> float:
    """How many standard errors the canary's judged-right rate sits below the baseline's."""
    p_c, p_b = good_c / n_c, good_b / n_b
    pooled = (good_c + good_b) / (n_c + n_b)
    se = math.sqrt(pooled * (1 - pooled) * (1 / n_c + 1 / n_b)) or 1e-9
    return (p_b - p_c) / se


def decide(result, promote_at: int = PROMOTE_AT) -> dict:
    """Walk the day minute by minute and apply the release rule. Returns the decision, when, why, and how
    many wrong answers the canary delivered before it."""
    t = {"c": [0, 0, 0.0, 0, 0], "b": [0, 0, 0.0, 0, 0]}       # judged, judged right, cost, answered, wrong
    by_minute = {}
    for r in result.requests:
        by_minute.setdefault(r.minute, []).append(r)
    for minute in range(START, START + MINUTES):
        for r in by_minute.get(minute, []):
            if not r.ok or r.backend == "cache":
                continue
            k = t["c"] if r.prompt == NEW else t["b"]
            k[3] += 1
            k[2] += r.cost
            k[4] += not r.correct
            if r.judged:
                k[0] += 1
                k[1] += r.judge_says_correct
        c, b = t["c"], t["b"]
        if c[3] >= MIN_JUDGED and c[2] / c[3] > COST_LIMIT * b[2] / max(1, b[3]):
            return {"decision": "roll back", "why": "cost", "after_min": minute - START + 1, "wrong": c[4]}
        if c[0] >= MIN_JUDGED:
            drop = b[1] / b[0] - c[1] / c[0]
            if drop >= MIN_DROP and z_worse(c[1], c[0], b[1], b[0]) >= Z_WORSE:
                return {"decision": "roll back", "why": "quality", "after_min": minute - START + 1, "wrong": c[4]}
        if c[0] >= promote_at:
            return {"decision": "promote", "why": "no regression", "after_min": minute - START + 1, "wrong": c[4]}
    return {"decision": "undecided", "why": "not enough evidence", "after_min": MINUTES, "wrong": t["c"][4]}


def extra_wrong_if_released(candidate: str, minutes: int) -> int:
    """Wrong answers a full release would have added over `minutes`, beyond the old prompt's, using the
    canary's own measured rates scaled to all non-cached traffic."""
    res = run(candidate, 1.0)
    first = [r for r in res.requests if r.ok and r.backend != "cache" and r.minute < START + minutes]
    base = run("good", 0.0)
    same = [r for r in base.requests if r.ok and r.backend != "cache" and r.minute < START + minutes]
    return sum(not r.correct for r in first) - sum(not r.correct for r in same)


def table() -> list:
    rows = []
    for cand in CANDIDATES:
        for share in (0.05, 0.25):
            d = decide(run(cand, share))
            rows.append((cand, share, d))
    return rows


if __name__ == "__main__":
    for cand, share, d in table():
        print(f"{cand:<15} canary {share:>4.0%}: {d['decision']:<10} ({d['why']}) after {d['after_min']:>3} min, "
              f"{d['wrong']} wrong answers from the canary")
    slow = decide(run("clearly worse", 0.05, judge_all=False))
    print("clearly worse, 5% canary, judging one in ten:", slow["decision"], "after", slow["after_min"], "min")
    big = decide(run("subtly worse", 0.25), promote_at=1000), decide(run("good", 0.25), promote_at=1000)
    print("promoting at 1,000 judged answers, 25% canary: subtly worse", big[0]["decision"], "after",
          big[0]["after_min"], "min; good", big[1]["decision"], "after", big[1]["after_min"], "min")
    d = decide(run("clearly worse", 0.05))
    print("a full release of the clearly worse prompt for the same", d["after_min"], "minutes would add",
          extra_wrong_if_released("clearly worse", d["after_min"]), "wrong answers")
