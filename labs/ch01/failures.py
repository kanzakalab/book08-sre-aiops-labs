"""Chapter 1: how an AI service fails differently, and PolicyDesk's failure modes ranked by impact.

Run: python3 labs/ch01/failures.py
"""
import functools
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402


@functools.lru_cache(maxsize=None)
def _run(minutes: int, start: int, seed: int, fault: str):
    return sim.run(minutes, start=start, seed=seed, faults=[FAULTS[fault]] if fault else [])


def signals(result, start: int, end: int) -> dict:
    """The four things a team could watch, over minutes [start, end): errors, tail latency, judged
    quality, and cost per question."""
    reqs = [r for r in result.requests if start <= r.minute < end]
    ok = [r for r in reqs if r.ok]
    judged = [r for r in ok if r.judged]
    return {
        "error_rate": round(1 - len(ok) / len(reqs), 4),
        "ttft_p95": round(sim.percentile([r.ttft_ms for r in ok], 95)),
        "judged_quality": round(sum(r.judge_says_correct for r in judged) / max(1, len(judged)), 3),
        "cost_per_q": round(sum(r.cost for r in reqs) / len(reqs), 3),
    }


FAULTS = {
    "quiet outage (stale index)": sim.Fault("stale_index", 800, 840, factor=0.55),
    "model slowdown": sim.Fault("slow", 800, 840, "cage", 1.6),
    "prompt bloat (cost)": sim.Fault("cost_spike", 800, 840, factor=1.6),
    "cage outage (fallback serves)": sim.Fault("outage", 800, 840, "cage"),
}


def which_signal_moves(seed: int = 7, threshold: float = 0.25) -> dict:
    """For each fault, which signals moved by more than `threshold` (relative) against a healthy run."""
    base = signals(sim.run(120, start=760, seed=seed), 800, 840)
    out = {}
    for name, fault in FAULTS.items():
        s = signals(sim.run(120, start=760, seed=seed, faults=[fault]), 800, 840)
        moved = []
        for k in base:
            b, v = base[k], s[k]
            if k == "error_rate":
                if v - b > 0.01:
                    moved.append(k)
            elif abs(v - b) / max(b, 1e-9) > threshold:
                moved.append(k)
        out[name] = moved
    return out


def rolling(result, start: int, end: int) -> dict:
    """Error rate and judged quality over minutes [start, end) from the per-minute metrics, as a
    monitoring system would compute them."""
    ms = [result.minutes[m] for m in range(start, end) if m in result.minutes]
    reqs = sum(m["requests"] for m in ms)
    judged = sum(m["judged"] for m in ms)
    return {"error_rate": 1 - sum(m["ok"] for m in ms) / max(1, reqs),
            "judged_quality": sum(m["judged_good"] for m in ms) / max(1, judged)}


def minutes_to_notice(seed: int = 7, floor: float = 0.70, window: int = 30) -> dict:
    """The quiet outage, watched two ways: by error rate (never fires) and by judged quality over a
    rolling window (fires once the window's judged accuracy falls below `floor`)."""
    fault = FAULTS["quiet outage (stale index)"]
    r = _run(120, 760, seed, "quiet outage (stale index)")
    by_errors = None
    by_quality = None
    for m in range(fault.start, fault.end):
        s = rolling(r, m - window + 1, m + 1)
        if by_errors is None and s["error_rate"] > 0.01:
            by_errors = m - fault.start
        if by_quality is None and s["judged_quality"] < floor:
            by_quality = m - fault.start
    return {"by_errors": by_errors, "by_quality": by_quality}


def false_alarms(floor: float = 0.75, window: int = 10, seed: int = 8) -> int:
    """Minutes in a healthy working day (09:00 to 18:00) when the rolling judged quality is below the floor."""
    r = _run(540, 540, seed, "")
    return sum(1 for m in range(540 + window, 1080) if rolling(r, m - window + 1, m + 1)["judged_quality"] < floor)


def tradeoff(floors=(0.70, 0.75, 0.80), windows=(5, 10, 20, 30)) -> list:
    """(floor, window, minutes to notice the quiet outage, false-alarm minutes in a healthy day)."""
    return [(fl, w, minutes_to_notice(floor=fl, window=w)["by_quality"], false_alarms(fl, w))
            for fl in floors for w in windows]


def reproduce_rate(seed: int = 5, questions: int = 2000) -> dict:
    """Why a reported wrong answer often 'cannot be reproduced'. Each question has its own chance of
    being answered right, mostly high, sometimes low; a user reports a wrong answer and an engineer asks
    the same question again."""
    rng = random.Random(seed)
    reports = reproduced = 0
    for _ in range(questions):
        p = 0.98 if rng.random() < 0.8 else rng.uniform(0.3, 0.9)   # easy questions, then hard ones
        if rng.random() > p:              # the user got a wrong answer and reported it
            reports += 1
            if rng.random() > p:          # the engineer's retry is also wrong
                reproduced += 1
    return {"reports": reports, "reproduced": reproduced, "share": round(reproduced / reports, 3)}


# PolicyDesk's failure-mode inventory. Rates are per year, minutes are as the team measured or estimated
# them in October, users is the share of traffic affected while it lasts, harm is a weight for what a bad
# answer costs (a wrong fee or a leaked document weighs more than a slow one).
INVENTORY = [
    # name,                         class,          per_year, detect_min, fix_min, users, harm, seen_by
    ("Stale index after refresh stall", "quality",      6,   40,  20, 1.00, 3, "users"),
    ("Provider outage on fallback",     "dependency",   4,    8,  30, 0.15, 1, "errors"),
    ("Provider slowdown",               "dependency",  12,   25,  45, 0.15, 1, "latency"),
    ("Prompt change lowers accuracy",   "quality",      4,  180,  30, 1.00, 3, "users"),
    ("Model or adapter swap regresses", "quality",      2,   60,  30, 1.00, 3, "nightly eval"),
    ("Retriever down",                  "availability", 3,    3,  25, 1.00, 2, "errors"),
    ("GPU node lost",                   "capacity",     6,    5,  40, 0.50, 1, "latency"),
    ("Traffic surge beyond capacity",   "capacity",     4,   10,  60, 0.60, 1, "latency"),
    ("Token cost spike",                "cost",         5,  720,  60, 1.00, 1, "invoice"),
    ("Runaway agent loop",              "cost",         3,   90,  15, 0.02, 2, "invoice"),
    ("Bangla answers in English",       "quality",      3,  240,  60, 0.40, 2, "users"),
    ("Unsafe or off-policy answer",     "safety",       2,  300,  60, 0.01, 10, "users"),
    ("Document shown to wrong tenant",  "data",         0.2, 600, 120, 0.001, 50, "users"),
]


def impact(row) -> float:
    """Expected bad-answer-minutes a year, weighted by harm: how often, how long, how widely, how badly."""
    _, _, per_year, detect, fix, users, harm, _ = row
    return round(per_year * (detect + fix) * users * harm, 1)


def ranked(rows=INVENTORY) -> list:
    return sorted(((r[0], r[1], impact(r), r[7]) for r in rows), key=lambda x: -x[2])


def never_events(rows=INVENTORY, harm_at_least: int = 10) -> list:
    """Failure modes ranked low by expected impact but whose single occurrence is unacceptable: they get
    their own controls whatever their score."""
    return [r[0] for r in rows if r[6] >= harm_at_least]


def detection_share(rows=INVENTORY) -> float:
    """Share of the total impact spent before anyone noticed."""
    total = sum(impact(r) for r in rows)
    before = sum(r[2] * r[3] * r[5] * r[6] for r in rows)
    return round(before / total, 3)


def found_by_users(rows=INVENTORY) -> float:
    """Share of total impact in failure modes that, in October, only users or invoices revealed."""
    total = sum(impact(r) for r in rows)
    return round(sum(impact(r) for r in rows if r[7] in ("users", "invoice")) / total, 3)


if __name__ == "__main__":
    print("which signal moves:")
    for k, v in which_signal_moves().items():
        print(f"  {k:28s} {v}")
    print("minutes to notice the quiet outage:", minutes_to_notice())
    print("floor, window, minutes to notice, false-alarm minutes:")
    for row in tradeoff():
        print("  ", row)
    print("reproducing a reported wrong answer:", reproduce_rate())
    print("ranked by impact:")
    for name, cls, score, seen in ranked():
        print(f"  {score:9.1f}  {cls:12s} {name:34s} seen by {seen}")
    print("share of impact before detection:", detection_share())
    print("share found only by users or invoices:", found_by_users())
    print("never events:", never_events())
