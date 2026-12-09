"""Chapter 2: SLIs and SLOs for PolicyDesk, error budgets over 28 days, and a text dashboard.

Run: python3 labs/ch02/slos.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

DAY = 1440
THIN = 0.1   # keep one request in ten; ratios and utilisation are unchanged


# Each SLI is (is this request eligible, is it good). Requests refused at the gateway count against
# availability: the user asked and got nothing.
def availability(r):
    return True, r.status == 200


def first_token(r, threshold_ms=2000):
    return r.ok, r.ttft_ms <= threshold_ms


def streaming(r, min_tps=12.0):
    return r.ok and r.backend != "cache", r.tps >= min_tps


def judged_quality(r):
    return r.judged, r.judge_says_correct


SLOS = {
    "availability": {"sli": availability, "target": 0.995,
                     "says": "answered without an error or refusal"},
    "first token": {"sli": first_token, "target": 0.95,
                    "says": "first token within 2 seconds"},
    "streaming": {"sli": streaming, "target": 0.95,
                  "says": "at least 12 tokens a second once started"},
    "quality": {"sli": judged_quality, "target": 0.80,
                "says": "judged right by the online judge (calibrated target)"},
}
COST_TARGET = 0.20    # taka per question, averaged per day (a placeholder price)


def calibrated(measured: float, agreement: float = sim.JUDGE_AGREES) -> float:
    """Correct a judged rate for the judge's own error: m = t*a + (1-t)*(1-a), solved for t."""
    return round((measured - (1 - agreement)) / (2 * agreement - 1), 4)


def judged_target(true_target: float, agreement: float = sim.JUDGE_AGREES) -> float:
    """The judged rate that corresponds to a true rate: what the SLO must be set to on judged data."""
    return round(true_target * agreement + (1 - true_target) * (1 - agreement), 4)


def sli(requests, fn) -> tuple:
    """(good, eligible) for one SLI over some requests."""
    good = eligible = 0
    for r in requests:
        e, g = fn(r)
        if e:
            eligible += 1
            good += g
    return good, eligible


# A month with five incidents, on days 3, 9, 15, 20, and 24, each in working hours.
def at(day, hh, mm=0):
    return day * DAY + hh * 60 + mm


INCIDENTS = {
    "GPU lost, fallback rate-limited": [sim.Fault("gpu_loss", at(3, 12), at(3, 13, 30), factor=0.5),
                                        sim.Fault("rate_limit", at(3, 12), at(3, 13, 30), "provider-a", 40)],
    "stale index": [sim.Fault("stale_index", at(9, 14, 20), at(9, 15), factor=0.55)],
    "prompt bloat": [sim.Fault("cost_spike", at(15, 10), at(15, 16), factor=1.6)],
    "model slowdown": [sim.Fault("slow", at(20, 11), at(20, 13), "cage", 3.0)],
    "bad prompt release": [sim.Fault("bad_prompt", at(24, 10), at(24, 13), "p8", 0.7)],
}


@functools.lru_cache(maxsize=None)
def month(seed: int = 7, with_incidents: bool = True):
    faults = [f for fs in INCIDENTS.values() for f in fs] if with_incidents else []
    return sim.run(28 * DAY, start=0, seed=seed, faults=faults, thin=THIN)


def report(result) -> dict:
    """Each SLO's value over the window, its budget, and how much of the budget is spent."""
    out = {}
    for name, slo in SLOS.items():
        good, n = sli(result.requests, slo["sli"])
        value = good / n
        allowed = (1 - slo["target"]) * n
        spent = (n - good) / allowed
        out[name] = {"value": round(value, 4), "target": slo["target"], "budget_spent": round(spent, 3),
                     "met": value >= slo["target"]}
    days = {}
    for r in result.requests:
        d = days.setdefault(r.minute // DAY, [0.0, 0])
        d[0] += r.cost
        d[1] += 1
    daily = [c / n for c, n in days.values()]
    out["cost"] = {"value": round(max(daily), 3), "target": COST_TARGET,
                   "days_over": sum(1 for c in daily if c > COST_TARGET), "met": max(daily) <= COST_TARGET}
    return out


def attribution(result, slo_name: str) -> dict:
    """Share of an SLO's spent budget that fell inside each incident's minutes, and outside all of them."""
    fn = SLOS[slo_name]["sli"]
    windows = {k: [(f.start, f.end) for f in v] for k, v in INCIDENTS.items()}
    bad = {k: 0 for k in windows}
    bad["background"] = 0
    for r in result.requests:
        e, g = fn(r)
        if not e or g:
            continue
        for k, ws in windows.items():
            if any(a <= r.minute < b + 30 for a, b in ws):    # half an hour of recovery counts too
                bad[k] += 1
                break
        else:
            bad["background"] += 1
    total = sum(bad.values())
    return {k: round(v / total, 3) for k, v in bad.items()}


def daily_values(result, slo_name: str) -> list:
    fn = SLOS[slo_name]["sli"]
    days = {}
    for r in result.requests:
        e, g = fn(r)
        if e:
            d = days.setdefault(r.minute // DAY, [0, 0])
            d[0] += g
            d[1] += 1
    return [round(g / n, 4) for g, n in (days[k] for k in sorted(days))]


def bar(value: float, target: float, width: int = 20) -> str:
    """A bar for the dashboard: the share of the error budget left, from full to empty."""
    left = max(0.0, 1 - value)
    filled = int(round(left * width))
    return "[" + "#" * filled + "." * (width - filled) + "]"


def dashboard(result) -> str:
    rep = report(result)
    lines = ["SLO            target   28-day    budget left",
             "-------------  -------  --------  ------------------------"]
    for name in SLOS:
        x = rep[name]
        lines.append(f"{name:13s}  {x['target']:7.3f}  {x['value']:8.4f}  {bar(x['budget_spent'], 1)} "
                     f"{'OK' if x['met'] else 'BREACHED'}")
    c = rep["cost"]
    lines.append(f"{'cost/question':13s}  {c['target']:7.2f}  {c['value']:8.3f}  worst day; "
                 f"{c['days_over']} day(s) over {'OK' if c['met'] else 'BREACHED'}")
    return "\n".join(lines)


def target_from_baseline(seed: int = 7, headroom: float = 0.5) -> dict:
    """Set each target so that a healthy month spends `headroom` of its budget on background alone."""
    base = report(month(seed, with_incidents=False))
    return {k: round(1 - (1 - v["value"]) / headroom, 4) for k, v in base.items() if k != "cost"}


def quality_budget_at(target: float, seed: int = 7) -> dict:
    """How much of the quality budget a month spends at a given judged target, and how much of that is
    background rather than incidents."""
    good, n = sli(month(seed).requests, judged_quality)
    spent = (n - good) / ((1 - target) * n)
    bg = attribution(month(seed), "quality")["background"]
    return {"target": target, "spent": round(spent, 3), "background_share_of_budget": round(spent * bg, 3)}


if __name__ == "__main__":
    m = month()
    print(dashboard(m))
    print()
    for name in ("availability", "quality"):
        print(f"what spent the {name} budget:", attribution(m, name))
    print("daily quality:", daily_values(m, "quality")[:10], "...")
    print("judged 0.865 means true", calibrated(0.865), "; a true target of 0.88 is judged", judged_target(0.88))
    print("targets from a healthy month at 50% headroom:", target_from_baseline())
    print("quality budget at judged 0.84 and 0.80:", quality_budget_at(0.84), quality_budget_at(0.80))
