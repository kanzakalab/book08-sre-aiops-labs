"""Chapter 17: capacity and cost seen coming. From four months of daily peaks, forecast two weeks ahead when the
cage will run out of headroom and when the month's provider spend will pass its budget, and compare how much
warning three forecasts give: last week's peak, a trend, and a trend with the tenants' calendar.

Run: python3 labs/ch17/capacity.py
"""
import functools
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

HISTORY = 120                     # days of history, April to July
HORIZON = 120                     # days ahead the truth runs, August to November
LEAD = 14                         # the warning the team wants, in days
EID = range(48, 51)               # the Eid days in May: three times normal, not a trend
CALENDAR = {161: (10, 1.45)}      # Meghdut's appraisal season: from day 161, ten days, 45% more (told to Sadia)
GROWTH = 0.15                     # requests a minute added to the daily peak each day (Nodi's branches joining)
CAGE_RPM = 89                     # what the cage serves at 75% fill on e6.1, the spare held back as N+1
PROVIDER_TAKA = 2.40              # per request overflowing to provider-a
BUDGET_TAKA = 30_000              # the month's provider budget
SERVER_LEAD_DAYS = 42             # from order to serving: procurement, delivery, racking, burn-in


@functools.lru_cache(maxsize=None)
def peaks(seed: int = 7) -> tuple:
    """Daily peak requests a minute, history and the truth to come: trend, a weekly shape (Friday and Saturday
    are the Bangladeshi weekend), noise, Eid, and the appraisal season."""
    rng = random.Random(seed)
    out = []
    for d in range(HISTORY + HORIZON):
        weekend = d % 7 in (4, 5)
        v = (55 + GROWTH * d) * (0.55 if weekend else 1.0) + rng.gauss(0, 2.5)
        if d in EID:
            v *= 3.0
        for start, (days, mult) in CALENDAR.items():
            if start <= d < start + days:
                v *= mult
        out.append(round(v, 1))
    return tuple(out)


def naive(history, day: int, calendar=None) -> float:
    """Next fortnight's peak is last week's highest working-day peak."""
    return max(history[day - 7:day])


def fit(history, day: int) -> tuple:
    """A straight line through the last 42 working-day peaks, known events left out: its value at any later
    day, plus twice the scatter around it, so the plan is for a bad day, not an average one."""
    known = {d for s, (n, _) in CALENDAR.items() for d in range(s, s + n)} | set(EID)
    pts = [(d, history[d]) for d in range(day - 42, day) if d % 7 not in (4, 5) and d not in known]
    n = len(pts)
    mx, my = sum(d for d, _ in pts) / n, sum(v for _, v in pts) / n
    slope = sum((d - mx) * (v - my) for d, v in pts) / sum((d - mx) ** 2 for d, _ in pts)
    spread = (sum((v - my - slope * (d - mx)) ** 2 for d, v in pts) / n) ** 0.5
    return lambda x: my + slope * (x - mx) + 2 * spread


def trend(history, day: int, calendar=None) -> float:
    """The fitted line LEAD days ahead."""
    return fit(history, day)(day + LEAD)


def crossing_day(history, day: int) -> int:
    """The day the line reaches the cage's capacity: when new capacity has to be serving."""
    line = fit(history, day)
    return next((x for x in range(day, day + 365) if line(x) > CAGE_RPM), None)


def order_day(seed: int = 7) -> dict:
    """Re-forecast every Sunday; order a server the first week the line reaches capacity within the server's
    lead time plus the fortnight's warning. Does it arrive before the real breach?"""
    s = peaks(seed)
    breach = episodes(seed)["trend"][1]
    for d in range(HISTORY, len(s), 7):
        x = crossing_day(s, d)
        if x is not None and x - d <= SERVER_LEAD_DAYS + LEAD:
            return {"ordered": d, "forecast crossing": x, "arrives": d + SERVER_LEAD_DAYS, "real breach": breach,
                    "spare days": breach - (d + SERVER_LEAD_DAYS)}
    return {}


def with_calendar(history, day: int, calendar=CALENDAR) -> float:
    """The trend, times any event the tenants have announced inside the next fortnight."""
    base = trend(history, day)
    mult = max([m for s, (n, m) in calendar.items() if day <= s + n and s <= day + LEAD] or [1.0])
    return base * mult


FORECASTS = {"last week's peak": naive, "trend": trend, "trend and calendar": with_calendar}


def episodes(seed: int = 7) -> dict:
    """The first real breach of the cage's capacity in each episode: the announced event, and the first one
    after it, which is the trend's."""
    s = peaks(seed)
    start, (n, _) = next(iter(CALENDAR.items()))
    event = next((d for d in range(start, start + n) if s[d] > CAGE_RPM), None)
    after = next((d for d in range(start + n, len(s)) if s[d] > CAGE_RPM), None)
    return {"event": (HISTORY, event), "trend": (start + n + 7, after)}   # a week after, so no forecast still sees the event


def warning(name: str, seed: int = 7) -> dict:
    """Walk forward a day at a time, forecasting with only what was known that day; the warning is the days
    between the first forecast over capacity and the real breach, per episode."""
    s, f, out = peaks(seed), FORECASTS[name], {}
    for ep, (since, breach) in episodes(seed).items():
        warned = next((d for d in range(since, breach + 1) if f(s, d) > CAGE_RPM), None)
        out[ep] = breach - warned if warned is not None else 0
    return out


def overflow_per_day(peak: float) -> float:
    """Requests a day above the cage's capacity, from the daily shape: what goes to the providers."""
    return sum(max(0.0, peak * sim.diurnal(m) * (1 - sim.CACHE_HIT) - CAGE_RPM) for m in range(1440))


def event_spend(seed: int = 7) -> dict:
    """The appraisal season's provider spend: forecast a fortnight before it from the trend and the calendar,
    and as it turned out."""
    s = peaks(seed)
    start, (n, mult) = next(iter(CALENDAR.items()))
    day = start - LEAD
    est = sum(overflow_per_day(trend(s, day) * mult) for d in range(start, start + n) if d % 7 not in (4, 5))
    real = sum(overflow_per_day(s[d]) for d in range(start, start + n))
    return {"forecast taka": round(est * PROVIDER_TAKA), "actual taka": round(real * PROVIDER_TAKA),
            "budget taka": BUDGET_TAKA}


if __name__ == "__main__":
    s = peaks()
    print("history: first week peak", max(s[:7]), "| last week peak", max(s[HISTORY - 7:HISTORY]),
          "| capacity", CAGE_RPM, "| episodes", episodes())
    for name in FORECASTS:
        print(f"{name:<20} days of warning:", warning(name))
    print("appraisal season at the providers:", event_spend())
    print("on the last day of July, the trend reaches capacity on day", crossing_day(s, HISTORY),
          "| it really did on day", episodes()["trend"][1], "| a GPU server takes", SERVER_LEAD_DAYS, "days to arrive")
    print("re-forecast weekly, order inside lead time plus a fortnight:", order_day())
