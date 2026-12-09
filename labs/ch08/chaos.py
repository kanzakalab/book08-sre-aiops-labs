"""Chapter 8: a game day. Five failures injected into one working day, each with a hypothesis written in
advance and an abort condition; the routing of Chapter 5 and the alerts of Chapter 4 run as they would in
production, and the day's findings come from the hypotheses that fail.

Run: python3 labs/ch08/chaos.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch04 import alerting  # noqa: E402
from ch05 import providers  # noqa: E402

START, END = 9 * 60, 17 * 60


def at(hh, mm=0):
    return hh * 60 + mm


# Each experiment: the faults, its window, and the hypothesis written before the day.
EXPERIMENTS = [
    {"name": "provider-a down", "window": (at(10), at(10, 30)),
     "faults": [sim.Fault("outage", at(10), at(10, 30), target="provider-a")],
     "hypothesis": "availability stays at or above 99% and first tokens at or above 95%"},
    {"name": "half the GPUs lost", "window": (at(11), at(11, 40)),
     "faults": [sim.Fault("gpu_loss", at(11), at(11, 40), factor=0.5)],
     "hypothesis": "availability stays at or above 99% and first tokens at or above 95%"},
    {"name": "stale index", "window": (at(12, 30), at(13)),
     "faults": [sim.Fault("stale_index", at(12, 30), at(13), factor=0.55)],
     "hypothesis": "a quality page within 20 minutes"},
    {"name": "provider-a down while provider-b is slow", "window": (at(14), at(14, 30)),
     "faults": [sim.Fault("gpu_loss", at(14), at(14, 30), factor=0.5),
                sim.Fault("outage", at(14), at(14, 30), target="provider-a"),
                sim.Fault("slow", at(14), at(14, 30), target="provider-b", factor=3.0)],
     "hypothesis": "availability stays at or above 99% and first tokens at or above 95%"},
    {"name": "prompt grows", "window": (at(15), at(17)),
     "faults": [sim.Fault("cost_spike", at(15), at(17), factor=2.2)],
     "hypothesis": "a cost ticket within 90 minutes"},
]


class LastResort(providers.Breaker):
    """Chapter 5's breaker, with the smaller model as the last resort when both providers are out."""

    def pick(self, state):
        choice = super().pick(state)
        if choice == "provider-b" and self.open_until.get("provider-b", -1) >= state["minute"]:
            return "small"
        return choice


class CapacityAware(LastResort):
    """Also listens to the cluster: when servers are reported lost, cut the cage's share at once, from the
    allowance learned while healthy, instead of learning it a minute later from an overloaded queue; and
    while capacity is reduced, keep more headroom (fill to `reduced_fill`)."""

    def __init__(self, reduced_fill: float = 0.65, **kw):
        super().__init__(**kw)
        self.healthy_allow, self.normal_fill, self.reduced_fill = None, self.fill, reduced_fill

    def watch(self, state):
        lost = max((f.factor for f in state["faults"] if f.kind == "gpu_loss"), default=0.0)
        self.fill = self.reduced_fill if lost else self.normal_fill
        super().watch(state)
        if lost == 0.0:
            self.healthy_allow = max(self.healthy_allow or 0, self.allow)
        elif self.healthy_allow:
            self.allow = min(self.allow, int(self.healthy_allow * (1 - lost)))


ROUTERS = {"chapter 5 breaker": lambda: providers.Breaker(slow=True),
           "with a last resort": lambda: LastResort(slow=True),
           "capacity events, same headroom": lambda: CapacityAware(slow=True, reduced_fill=0.75),
           "game-day fixes": lambda: CapacityAware(slow=True)}


@functools.lru_cache(maxsize=None)
def run(router: str = "chapter 5 breaker", seed: int = 7):
    faults = [f for e in EXPERIMENTS for f in e["faults"]]
    return sim.run(END - START, start=START, seed=seed, faults=faults, router=ROUTERS[router]())


def window_outcome(result, start: int, end: int) -> dict:
    reqs = [r for r in result.requests if start <= r.minute < end]
    ok = [r for r in reqs if r.ok]
    return {"available": round(len(ok) / len(reqs), 4),
            "fast": round(sum(r.ttft_ms <= 2000 for r in ok) / len(ok), 4),
            "right": round(sum(r.correct for r in ok) / len(ok), 3)}


def notes(result):
    return alerting.notifications(alerting.burn_alerts(result, START, END))


def first_alert(result, start: int, kind: str, severity: str):
    for minute, rule, sev in notes(result):
        if minute >= start and kind in rule and sev == severity:
            return minute - start
    return None


def abort_minute(result, start: int, end: int, floor: float = 0.95, span: int = 5):
    """The first minute at which availability over the last `span` minutes fell below `floor`: the point
    the game day's stop rule would have ended the experiment."""
    for m in range(start + span, end + 1):
        reqs = [r for r in result.requests if m - span <= r.minute < m]
        if reqs and sum(r.ok for r in reqs) / len(reqs) < floor:
            return m - start
    return None


def check(result, e) -> dict:
    a, b = e["window"]
    o = window_outcome(result, a, b)
    if "quality page" in e["hypothesis"]:
        t = first_alert(result, a, "quality", "page")
        held, evidence = t is not None and t <= 20, f"quality page after {t} min"
    elif "cost ticket" in e["hypothesis"]:
        t = first_alert(result, a, "cost", "ticket")
        held, evidence = t is not None and t <= 90, f"cost ticket after {t} min"
    else:
        held = o["available"] >= 0.99 and o["fast"] >= 0.95
        evidence = f"available {o['available']:.2%}, fast {o['fast']:.2%}"
    return {"held": held, "evidence": evidence, "abort_after": abort_minute(result, a, b), **o}


def report(router: str) -> list:
    res = run(router)
    return [(e["name"], e["hypothesis"], check(res, e)) for e in EXPERIMENTS]


def day(router: str) -> dict:
    return window_outcome(run(router), START, END)


if __name__ == "__main__":
    for router in ROUTERS:
        print(f"game day, {router}:")
        for name, hyp, c in report(router):
            stop = "" if c["abort_after"] is None else f"  STOP RULE after {c['abort_after']} min"
            print(f"  {'held ' if c['held'] else 'BROKE'}  {name:<42} {c['evidence']}{stop}")
        d = day(router)
        print(f"  whole day: available {d['available']:.2%}, fast {d['fast']:.2%}, right {d['right']}")
