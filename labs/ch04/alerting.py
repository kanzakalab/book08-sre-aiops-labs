"""Chapter 4: alerts on symptoms, not causes; burn rates over two windows; pages and tickets; grouping;
and a replay of Chapter 2's month to show fewer pages that miss no incident.

Run: python3 labs/ch04/alerting.py
"""
import functools
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch02 import slos  # noqa: E402

DAY = slos.DAY


@functools.lru_cache(maxsize=None)
def month(seed: int = 7):
    """Chapter 2's month and incidents, with every kept answer judged. Production judges one answer in ten
    of all traffic; the simulation keeps one request in ten, so judging each kept answer gives an alert the
    same number of judged answers a minute that production has."""
    saved, sim.JUDGE_SAMPLE = sim.JUDGE_SAMPLE, 1.0
    try:
        faults = [f for fs in slos.INCIDENTS.values() for f in fs]
        return sim.run(28 * DAY, start=0, seed=seed, faults=faults, thin=slos.THIN)
    finally:
        sim.JUDGE_SAMPLE = saved


# --- Per-minute counts from the month ---------------------------------------------------------------------

def minute_counts(result) -> dict:
    """For every minute: requests, unavailable, answered, slow first tokens, judged, judged wrong, cost."""
    c = defaultdict(lambda: [0, 0, 0, 0, 0, 0, 0.0])
    for r in result.requests:
        m = c[r.minute]
        m[0] += 1
        m[1] += r.status != 200
        if r.ok:
            m[2] += 1
            m[3] += r.ttft_ms > 2000
            if r.judged:
                m[4] += 1
                m[5] += not r.judge_says_correct
        m[6] += r.cost
    return c


class Window:
    """Prefix sums over minutes, so any window's totals cost two lookups."""

    def __init__(self, counts: dict, start: int, end: int):
        self.start = start
        self.pre = [[0.0] * 7]
        for minute in range(start, end):
            row = counts.get(minute, [0] * 7)
            self.pre.append([a + b for a, b in zip(self.pre[-1], row)])

    def total(self, minute: int, length: int) -> list:
        """Totals over the `length` minutes ending just before `minute`."""
        i = max(0, minute - self.start)
        j = max(0, i - length)
        return [a - b for a, b in zip(self.pre[i], self.pre[j])]


# --- The September alerts: causes and single-minute thresholds --------------------------------------------

def old_alerts(result, start: int, end: int) -> list:
    """(minute, rule) for every minute a September rule was true."""
    fired = []
    for minute in range(start, end):
        m = result.minutes.get(minute)
        if not m or m["requests"] < 3:
            continue
        if m["util"].get("cage", 0.0) > 0.85:
            fired.append((minute, "cage GPU utilisation above 85%"))
        bad = sum(n for s, n in m["status"].items() if s != 200)
        if bad / m["requests"] > 0.02:
            fired.append((minute, "error rate above 2% in a minute"))
        if m["ok"] and m["ttft_p95"] > 3000:
            fired.append((minute, "p95 first token above 3 s in a minute"))
    return fired


# --- Burn-rate alerts on the objectives --------------------------------------------------------------------

# (objective, index of bad, index of eligible, budget, [(long, short, burn, severity)], minimum eligible)
BURN_RULES = [
    ("availability", 1, 0, 1 - 0.995, [(60, 5, 14.4, "page"), (360, 30, 6.0, "page"), (4320, 360, 1.0, "ticket")], 30),
    ("first token", 3, 2, 1 - 0.95, [(60, 5, 14.4, "page"), (360, 30, 6.0, "page"), (4320, 360, 1.0, "ticket")], 30),
    ("quality", 5, 4, 1 - 0.80, [(30, 5, 1.6, "page"), (360, 60, 1.2, "ticket")], 60),
]
COST_CAP = slos.COST_TARGET


def burn_alerts(result, start: int, end: int) -> list:
    """(minute, rule, severity) for every minute a burn-rate rule held on both its windows, plus a cost
    ticket when the last two hours averaged above the daily cap."""
    w = Window(minute_counts(result), start, end)
    fired = []
    for minute in range(start, end):
        for name, bad_i, n_i, budget, pairs, min_n in BURN_RULES:
            for long, short, burn, severity in pairs:
                lt, st = w.total(minute, long), w.total(minute, short)
                if lt[n_i] < min_n or st[n_i] == 0:
                    continue
                if lt[bad_i] / lt[n_i] > burn * budget and st[bad_i] / st[n_i] > burn * budget:
                    fired.append((minute, f"{name} burning {burn}x over {long} and {short} min", severity))
        two = w.total(minute, 120)
        if two[0] >= 30 and two[6] / two[0] > COST_CAP:
            fired.append((minute, "cost per question above the daily cap for two hours", "ticket"))
    return fired


# --- From firings to notifications -------------------------------------------------------------------------

def notifications(fired, quiet: int = 30) -> list:
    """A rule that keeps firing is one notification until it has been quiet for `quiet` minutes.
    Returns (first minute, rule, severity)."""
    last = {}
    out = []
    for f in sorted(fired):
        minute, rule = f[0], f[1]
        severity = f[2] if len(f) > 2 else "page"
        if rule not in last or minute - last[rule] > quiet:
            out.append((minute, rule, severity))
        last[rule] = minute
    return out


def grouped(notes, gap: int = 60) -> list:
    """Notifications within `gap` minutes of the group's last one form one incident thread."""
    groups = []
    for n in sorted(notes):
        if groups and n[0] - groups[-1][-1][0] <= gap:
            groups[-1].append(n)
        else:
            groups.append([n])
    return groups


# --- The replay --------------------------------------------------------------------------------------------

def incident_windows() -> dict:
    return {k: (min(f.start for f in v), max(f.end for f in v)) for k, v in slos.INCIDENTS.items()}


def replay(notes, recovery: int = 30) -> dict:
    """For each incident, the first notification inside it (or within `recovery` minutes after) and how
    long after the start it came; and the notifications that matched no incident."""
    wins = incident_windows()
    caught, matched = {}, set()
    for name, (a, b) in wins.items():
        inside = [n for n in notes if a <= n[0] < b + recovery]
        matched.update(inside)
        first = min(inside) if inside else None
        caught[name] = None if first is None else {"after_min": first[0] - a, "by": first[1], "as": first[2]}
    stray = [n for n in notes if n not in matched]
    return {"incidents": caught, "stray": stray}


def summary(seed: int = 7) -> dict:
    month_ = month(seed)
    end = 28 * DAY
    old = notifications(old_alerts(month_, 0, end), quiet=10)   # September: re-page after ten quiet minutes
    new = notifications(burn_alerts(month_, 0, end))
    new_pages = [n for n in new if n[2] == "page"]
    out = {}
    for label, notes in (("september", old), ("burn rate", new)):
        r = replay(notes)
        pages = [n for n in notes if n[2] == "page"]
        out[label] = {
            "pages": len(pages),
            "tickets": len(notes) - len(pages),
            "stray pages": sum(1 for n in r["stray"] if n[2] == "page"),
            "night pages": sum(1 for n in pages if not 8 * 60 <= n[0] % DAY < 20 * 60),
            "missed": [k for k, v in r["incidents"].items() if v is None],
            "detect": {k: (v["after_min"] if v else None) for k, v in r["incidents"].items()},
        }
    out["burn rate"]["threads"] = len(grouped(new_pages))
    return out


def judged_per_minute(result, start: int = 0, days: int = 28) -> float:
    """Judged answers a minute in working hours (10:00 to 16:00), the evidence a quality alert has."""
    minutes = [d * DAY + m for d in range(days) for m in range(600, 960)]
    judged = sum(result.minutes[m]["judged"] for m in minutes if m in result.minutes)
    return round(judged / len(minutes), 2)


def show_replay(label: str, s: dict) -> str:
    lines = [f"{label}: {s['pages']} pages ({s['night pages']} at night, {s['stray pages']} matching no incident), "
             f"{s['tickets']} tickets"]
    for k, v in s["detect"].items():
        lines.append(f"  {k:<34} " + ("MISSED" if v is None else f"noticed after {v} min"))
    return "\n".join(lines)


if __name__ == "__main__":
    s = summary()
    print(show_replay("september alerts", s["september"]))
    print(show_replay("burn-rate alerts", s["burn rate"]))
    print("burn-rate page threads after grouping:", s["burn rate"]["threads"])
    print("judged answers a minute in working hours: default sample", judged_per_minute(slos.month(7)),
          "| every kept answer judged", judged_per_minute(month(7)))
