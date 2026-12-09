"""Chapter 9: telemetry correlation. Find which signals left their normal range and when, read the change log,
and propose a cause with its evidence; measure how often the first proposal is right across seeded faults.

The "assistant" here is a deterministic program standing in for a language model, so every result repeats;
the chapter discusses what a real model adds and what it must not be trusted with.

Run: python3 labs/ch09/correlate.py
"""
import functools
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402

START, MINUTES = 11 * 60, 180          # 11:00 to 14:00
ONSET = 12 * 60                          # every seeded fault starts at 12:00
DURATION = 60

# Each case: the faults, the change-log entries the team's tools record, and the cause a person would name.
CASES = {
    "slow retrieval": ([sim.Fault("slow_retrieval", ONSET, ONSET + DURATION, factor=1800)], [], "retrieval"),
    "GPUs lost": ([sim.Fault("gpu_loss", ONSET, ONSET + DURATION, factor=0.6)], [], "cage capacity"),
    "GPUs lost, provider-a down": ([sim.Fault("gpu_loss", ONSET, ONSET + DURATION, factor=0.6),
                                    sim.Fault("outage", ONSET, ONSET + DURATION, target="provider-a")], [],
                                   "provider"),
    "stale index": ([sim.Fault("stale_index", ONSET, ONSET + DURATION, factor=0.55)], [], "index content"),
    "bad prompt release": ([sim.Fault("bad_prompt", ONSET, ONSET + DURATION, "p8", 0.7)],
                           [(ONSET - 2, "prompt p8 configuration deployed")], "prompt release"),
    "longer answers": ([sim.Fault("cost_spike", ONSET, ONSET + DURATION, factor=1.8)],
                       [(ONSET - 3, "answer-length setting changed")], "prompt release"),
    "provider-a down, cage healthy": ([sim.Fault("outage", ONSET, ONSET + DURATION, target="provider-a")], [],
                                      "no user impact"),
}


# --- Signals --------------------------------------------------------------------------------------------------

def signals(result) -> dict:
    """Per-minute series a team would have on its dashboards, smoothed where they are sparse."""
    by_min = defaultdict(list)
    for r in result.requests:
        by_min[r.minute].append(r)
    tr = defaultdict(list)
    for t in result.traces:
        tr[t["minute"]].append(dict(t["spans"]).get("retrieve"))
    out = defaultdict(dict)
    for m in range(START, START + MINUTES):
        rs = by_min.get(m, [])
        ok = [r for r in rs if r.ok]
        recent = [x for k in range(m - 4, m + 1) for x in by_min.get(k, [])]       # five minutes, for sparse series
        prov = [r for r in recent if r.backend.startswith("provider")]
        prov_ok = [r for r in prov if r.ok]
        out["error rate"][m] = sum(not r.ok for r in rs) / max(1, len(rs))
        out["p95 first token"][m] = sim.percentile([r.ttft_ms for r in ok], 95)
        out["cage utilisation"][m] = result.minutes[m]["util"].get("cage", 0.0)
        out["provider share"][m] = len(prov) / max(1, len(recent))
        out["provider first token"][m] = sim.percentile([r.ttft_ms for r in prov_ok], 50) if prov_ok else 0.0
        out["provider error rate"][m] = sum(not r.ok for r in prov) / len(prov) if prov else 0.0
        out["tokens per answer"][m] = sum(r.out_tokens for r in ok) / max(1, len(ok))
        out["cost per question"][m] = sum(r.cost for r in recent) / max(1, len(recent))
        win = [x for k in range(m - 9, m + 1) for x in by_min.get(k, []) if x.judged]
        out["judged right"][m] = sum(x.judge_says_correct for x in win) / max(1, len(win))
        ret = [x for k in range(m - 4, m + 1) for x in tr.get(k, []) if x is not None]
        out["retrieval ms"][m] = statistics.mean(ret) if ret else 35.0
    return out


def router():
    """Chapter 5's filling router with its error-based health rule: the cage kept at 75%, overflow to the
    providers every afternoon, so last week's baseline includes normal provider traffic."""
    return providers.ByErrors()


@functools.lru_cache(maxsize=None)
def run(case: str, seed: int = 7):
    return sim.run(MINUTES, start=START, seed=seed, faults=CASES[case][0], router=router())


@functools.lru_cache(maxsize=None)
def healthy(seed: int):
    return signals(sim.run(MINUTES, start=START, seed=seed, router=router()))


@functools.lru_cache(maxsize=None)
def baseline(seed: int = 7):
    """Last week at the same minutes (a healthy run with another seed), and how much two healthy weeks
    differ minute by minute: the noise a change has to beat."""
    a, b = healthy(seed + 101), healthy(seed + 202)
    noise = {k: statistics.pstdev([a[k][m] - b[k][m] for m in a[k]]) or 1e-9 for k in a}
    return a, noise


def onsets(sig: dict, base, noise, z: float = 4.0, sustain: int = 3) -> dict:
    """For each signal, the first minute it stayed more than `z` noise widths from last week for `sustain`
    minutes, and in which direction."""
    out = {}
    for k, series in sig.items():
        run_len, first = 0, None
        for m in sorted(series):
            if m < START + 15:                       # the router's first minutes are warm-up, not news
                continue
            d = (series[m] - base[k][m]) / noise[k]
            if abs(d) > z:
                run_len += 1
                first = first if run_len > 1 else m
                if run_len >= sustain:
                    out[k] = (first, "up" if d > 0 else "down")
                    break
            else:
                run_len = 0
    return out


# --- The assistant's proposal ----------------------------------------------------------------------------

RULES = [  # (cause, the signal that names it, the direction)
    ("retrieval", "retrieval ms", "up"),
    ("cage capacity", "cage utilisation", "up"),
    ("cage capacity", "provider share", "up"),     # with a filling router the cage stays at 75%; the overflow grows
    ("prompt release", None, None),           # decided from the change log, below
    ("index content", "judged right", "down"),
    ("prompt release", "tokens per answer", "up"),
    ("provider", "provider first token", "up"),
    ("provider", "provider error rate", "up"),
]


USER_FACING = ("error rate", "p95 first token", "judged right", "cost per question")


def propose(moved: dict, changes: list, before: int = 15, quality_lookback: int = 45) -> list:
    """Ranked causes, each with its evidence. Anchor on when users were first affected (the first user-facing
    signal to move); consider signals that moved from `before` minutes ahead of that to five minutes after,
    earliest first; anything abnormal longer ago is context, not this incident's cause. A change recorded
    shortly before the first movement outranks everything: it is the likeliest cause and the cheapest to undo."""
    facing = [(t, k) for k, (t, _) in moved.items() if k in USER_FACING]
    if not facing:
        return [("no user impact", "no user-facing signal moved")]
    first, first_kind = min(facing)
    lookback = quality_lookback if first_kind == "judged right" else 15    # judged quality moves late
    moved = {k: v for k, v in moved.items() if first - before <= v[0] <= first + 5}
    ranked = []
    for when, what in changes:
        if 0 <= first - when <= lookback:
            ranked.append(("prompt release", f"'{what}' {first - when} min before the first signal moved"))
    by_time = sorted(moved.items(), key=lambda kv: kv[1][0])
    for name, (t, direction) in by_time:
        for cause, signal, want in RULES:
            if signal == name and direction == want and cause not in [c for c, _ in ranked]:
                ranked.append((cause, f"{name} went {direction} at {sim.clock(t)}"))
    return ranked


def correlate(case: str, seed: int = 7, quality_lookback: int = 45) -> dict:
    base, noise = baseline(seed)
    moved = onsets(signals(run(case, seed)), base, noise)
    ranked = propose(moved, CASES[case][1], quality_lookback=quality_lookback)
    truth = CASES[case][2]
    first_seen = min((t for t, _ in moved.values()), default=None)
    return {"moved": moved, "ranked": ranked, "right first": bool(ranked) and ranked[0][0] == truth,
            "right in top two": truth in [c for c, _ in ranked[:2]],
            "minutes to notice": None if first_seen is None else first_seen - ONSET}


def score(seeds=range(1, 11)) -> dict:
    right = top2 = n = 0
    for seed in seeds:
        for case in CASES:
            c = correlate(case, seed)
            n += 1
            right += c["right first"]
            top2 += c["right in top two"]
    return {"cases": n, "right first": right, "right in top two": top2}


def healthy_day(seed: int = 7) -> list:
    """What the assistant proposes on a day with no fault at all: it should be nothing to act on."""
    base, noise = baseline(seed)
    clean = signals(sim.run(MINUTES, start=START, seed=seed, router=router()))
    return propose(onsets(clean, base, noise), [])


if __name__ == "__main__":
    for case in CASES:
        c = correlate(case)
        order = ", ".join(f"{k} {d} {sim.clock(t)[3:]}" for k, (t, d) in sorted(c["moved"].items(), key=lambda kv: kv[1][0]))
        print(f"{case:<20} moved: {order}")
        print(f"{'':<20} proposed: {c['ranked'][0][0] if c['ranked'] else 'nothing'}"
              f" ({c['ranked'][0][1] if c['ranked'] else ''})  {'RIGHT' if c['right first'] else 'WRONG'}")
    print("a healthy day:", healthy_day())
    narrow = correlate("bad prompt release", quality_lookback=15)
    print("bad prompt release with a 15-minute look-back:", narrow["ranked"][0][0])
    print("across ten seeds:", score())
