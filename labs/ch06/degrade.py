"""Chapter 6: graceful degradation and load shedding. At three times normal traffic, with both providers
holding PolicyDesk to a small share, decide who is served, by what, and who is refused early.

Run: python3 labs/ch06/degrade.py
"""
import functools
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

START, END = 12 * 60, 14 * 60          # two hours at the daily peak
TRAFFIC = 3.0                           # the week before Eid
PROVIDER_LIMIT = 30                     # what each busy provider accepts from PolicyDesk, a minute
FILL = 0.75                             # headroom kept on our own servers (Chapter 5)


def faults():
    return [sim.Fault("rate_limit", START, END, target="provider-a", factor=PROVIDER_LIMIT),
            sim.Fault("rate_limit", START, END, target="provider-b", factor=PROVIDER_LIMIT)]


class Planner:
    """Each minute, estimate what every backend can take (our servers from last minute's utilisation, a
    provider from what it accepted last minute) and hand requests out in an order that depends on who is
    asking. `ladder` maps a priority class to the backends it may use, in order; a class that runs out of
    backends is refused at once with a 429, or, with `shed=False`, sent to the cage anyway. `reserve` keeps
    that share of the cage for staff, who answer customers in person."""

    ours = ("cage", "small")

    def __init__(self, ladder: dict, shed: bool = True, reserve: float = 0.0):
        self.ladder, self.shed, self.reserve = ladder, shed, reserve
        self.minute, self.sent, self.allow = None, defaultdict(int), {}

    def plan(self, state):
        new = {}
        for b in self.ours:
            u = state["util"].get(b, 0.0)
            sent = self.sent.get(b, 0)
            new[b] = max(1, int(sent * FILL / u)) if u > 0 and sent else self.allow.get(b, 20)
        for b in ("provider-a", "provider-b"):
            sent, err = self.sent.get(b, 0), state["err"].get(b, 0.0)
            accepted = int(sent * (1 - err))
            # grow slowly while it accepts everything, fall back to what it accepted when it refuses
            new[b] = accepted + 5 if err < 0.05 else max(2, int(accepted * 0.9))
        self.allow, self.sent = new, defaultdict(int)

    def __call__(self, req, state):
        if state["minute"] != self.minute:
            if self.minute is not None:
                self.plan(state)
            self.minute = state["minute"]
        if state["cache_hit"]:
            return "cache"
        for b in self.ladder[req.priority]:
            limit = self.allow.get(b, 20)
            if req.priority != "staff" and b == "cage":
                limit = int(limit * (1 - self.reserve))       # the last share of the cage is kept for staff
            if self.sent[b] < limit:
                self.sent[b] += 1
                return b
        return "shed" if self.shed else "cage"


ALL = ["cage", "provider-a", "provider-b"]
PLANS = {
    "no plan": lambda: Planner({"staff": ALL, "standard": ALL}, shed=False),
    "shed": lambda: Planner({"staff": ALL, "standard": ALL}),
    "shed, staff reserved": lambda: Planner({"staff": ALL, "standard": ALL}, reserve=0.25),
    "degrade, then shed": lambda: Planner({"staff": ALL + ["small"], "standard": ALL + ["small"]}, reserve=0.25),
    "degrade everyone early": lambda: Planner({"staff": ALL + ["small"], "standard": ["small"] + ALL}, reserve=0.25),
}


@functools.lru_cache(maxsize=None)
def run(plan: str, seed: int = 7):
    return sim.run(END - START, start=START, seed=seed, faults=faults(), router=PLANS[plan](), traffic=TRAFFIC)


def by_class(result) -> dict:
    out = {}
    for cls in ("staff", "standard"):
        reqs = [r for r in result.requests if r.priority == cls]
        ok = [r for r in reqs if r.ok]
        out[cls] = {
            "asked": len(reqs),
            "answered": round(len(ok) / len(reqs), 4),
            "fast": round(sum(r.ttft_ms <= 2000 for r in ok) / max(1, len(ok)), 4),
            "right": round(sum(r.correct for r in ok) / max(1, len(ok)), 3),
            "refused early": sum(r.status == 429 and r.backend == "shed" for r in reqs),
            "waited and failed": sum(r.status in (500, 503, 504) or (r.status == 429 and r.backend != "shed")
                                     for r in reqs),
        }
    return out


def goodput(result) -> int:
    """Questions answered, fast, and right: what the service actually delivered."""
    return sum(r.ok and r.correct and r.ttft_ms <= 2000 for r in result.requests)


def wasted_seconds(result) -> int:
    """Seconds users spent waiting for requests that failed anyway (refusals at the gate cost none)."""
    return int(sum(r.ttft_ms for r in result.requests if not r.ok and r.backend != "shed") / 1000)


def show(plan: str) -> str:
    res = run(plan)
    c = by_class(res)
    parts = [f"{plan}:"]
    for cls, v in c.items():
        parts.append(f"  {cls:<8} answered {v['answered']:.1%}  fast {v['fast']:.1%}  right {v['right']:.3f}  "
                     f"refused early {v['refused early']}  waited and failed {v['waited and failed']}")
    parts.append(f"  goodput {goodput(res)}  seconds spent waiting on failures {wasted_seconds(res)}")
    return "\n".join(parts)


if __name__ == "__main__":
    for p in PLANS:
        print(show(p))
