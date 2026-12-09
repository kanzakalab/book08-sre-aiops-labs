"""Chapter 5: model providers as dependencies. Health that sees slowness as well as errors, quotas sized
for failover, a second provider measured like the first, and what staying up costs.

Run: python3 labs/ch05/providers.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

START, END = 11 * 60 + 30, 14 * 60 + 30          # the run: 11:30 to 14:30 on day 0
INCIDENT = (12 * 60, 14 * 60)                     # the GPU loss: 12:00 to 14:00
PROVIDER_FAULT = (12 * 60 + 30, 13 * 60 + 30)     # the provider's trouble: 12:30 to 13:30
SLOW_MS = 2000                                    # a provider slower than this to start is not healthy


def scenario(kind: str) -> list:
    """Both scenarios lose 60% of the cage's GPUs for two hours at peak; the main provider then either
    goes down or turns three times slower for one of those hours."""
    gpu = sim.Fault("gpu_loss", *INCIDENT, factor=0.6)
    if kind == "outage":
        return [gpu, sim.Fault("outage", *PROVIDER_FAULT, target="provider-a")]
    if kind == "slow":
        return [gpu, sim.Fault("slow", *PROVIDER_FAULT, target="provider-a", factor=3.0)]
    return [gpu]


# --- Routers ------------------------------------------------------------------------------------------------

class Router:
    """Fill the cage to `fill` of what it can serve, estimated from last minute's traffic and utilisation,
    and send the rest to a provider chosen by `pick`. Filling, not all-or-nothing, keeps the cage from
    swinging between idle and overloaded from one minute to the next; leaving headroom keeps its queue
    short enough for a fast first token."""

    providers = ("provider-a", "provider-b")

    def __init__(self, fill: float = 0.75):
        self.fill, self.minute, self.sent, self.allow = fill, None, 0, 10

    def __call__(self, req, state):
        m = state["minute"]
        if m != self.minute:
            u = state["util"].get("cage", 0.0)
            if self.minute is not None and u > 0:
                self.allow = max(1, int(self.sent * self.fill / u))
            self.minute, self.sent = m, 0
            self.watch(state)
        if state["cache_hit"]:
            return "cache"
        if self.sent < self.allow:
            self.sent += 1
            return "cage"
        return self.pick(state)

    def watch(self, state):
        pass

    def pick(self, state):
        return "provider-a"


class OneProvider(Router):
    """The cage, then provider-a, and nothing else."""


class ByErrors(Router):
    """Two providers in order, skipping one whose last minute was mostly errors. It forgets: in a minute a
    provider got no traffic, it looks healthy again."""

    def pick(self, state):
        for b in self.providers:
            if state["healthy"].get(b, True):
                return b
        return "provider-b"


class Breaker(Router):
    """A breaker per provider that remembers. A provider seen failing (mostly errors, or with `slow` a
    median first token over SLOW_MS) stays out for `cooldown` minutes; then, half-open, it gets a few probe
    requests for one minute, and only if they succeed does it get traffic again."""

    def __init__(self, slow: bool = False, cooldown: int = 5, probes: int = 3, **kw):
        super().__init__(**kw)
        self.slow, self.cooldown, self.probes, self.open_until, self.probed = slow, cooldown, probes, {}, {}

    def watch(self, state):
        m = state["minute"]
        for b in self.providers:
            bad = not state["healthy"].get(b, True) or (self.slow and state["ttft"].get(b, 0.0) > SLOW_MS)
            if bad and self.open_until.get(b, -1) < m:
                self.open_until[b] = m + self.cooldown

    def pick(self, state):
        m = state["minute"]
        for b in self.providers:
            until = self.open_until.get(b, -1)
            if until < m - 1:                                  # closed: send traffic
                return b
            if until < m:                                      # half-open: a few probes this minute
                n = self.probed.get((b, m), 0)
                if n < self.probes:
                    self.probed[(b, m)] = n + 1
                    return b
        return "provider-b"


ROUTERS = {"one provider": OneProvider, "two, by errors": ByErrors, "two, breaker": Breaker,
           "two, breaker on slowness": lambda: Breaker(slow=True),
           "slowness breaker, no headroom": lambda: Breaker(slow=True, fill=0.9)}


def backends_with_quota(rpm_b: int) -> dict:
    spec = {k: dict(v) for k, v in sim.BACKENDS.items()}
    spec["provider-b"]["rpm"] = rpm_b
    return spec


@functools.lru_cache(maxsize=None)
def run(kind: str, router: str, rpm_b: int = 300, seed: int = 7):
    return sim.run(END - START, start=START, seed=seed, faults=scenario(kind), router=ROUTERS[router](),
                   backends=backends_with_quota(rpm_b))


# --- What users got, and what it cost ----------------------------------------------------------------------

def outcome(result, start: int = INCIDENT[0], end: int = INCIDENT[1]) -> dict:
    reqs = [r for r in result.requests if start <= r.minute < end]
    ok = [r for r in reqs if r.ok]
    return {
        "available": round(len(ok) / len(reqs), 4),
        "first token under 2 s": round(sum(r.ttft_ms <= 2000 for r in ok) / len(ok), 4),
        "right": round(sum(r.correct for r in ok) / len(ok), 3),
        "taka per question": round(sum(r.cost for r in reqs) / len(reqs), 3),
        "failed": len(reqs) - len(ok),
    }


def month_requests() -> float:
    """Expected requests in 28 days from the tenants' peaks and the daily shape."""
    per_day = sum(t["peak"] for t in sim.TENANTS.values()) * sum(sim.diurnal(m) for m in range(1440))
    return per_day * 28


def budget_share(result, target: float = 0.995) -> float:
    """Share of the 28-day availability budget this run's failures spent."""
    failed = sum(1 for r in result.requests if not r.ok)
    return round(failed / ((1 - target) * month_requests()), 3)


def overflow_rpm(result, start: int = INCIDENT[0], end: int = INCIDENT[1]) -> int:
    """Peak requests a minute that went to the providers: the quota a fallback must have."""
    return max(sum(result.minutes[m]["backends"].get(b, 0) for b in ("provider-a", "provider-b"))
               for m in range(start, end))


def table(kind: str, rows) -> str:
    out = [f"{kind}:"]
    for label, res in rows:
        o = outcome(res)
        out.append(f"  {label:<26} available {o['available']:.2%}  fast {o['first token under 2 s']:.2%}  "
                   f"right {o['right']:.3f}  {o['taka per question']:.3f} taka  budget {budget_share(res):.0%}")
    return "\n".join(out)


def runs(kind: str) -> list:
    return [(name, run(kind, name)) for name in ROUTERS]


@functools.lru_cache(maxsize=None)
def eid(limit_b: int = 0, seed: int = 7):
    """Three times normal traffic, the GPU loss, and provider-a down; optionally provider-b holding its
    customers to `limit_b` requests a minute, as a provider may on a busy regional holiday."""
    faults = scenario("outage")
    if limit_b:
        faults = faults + [sim.Fault("rate_limit", *INCIDENT, target="provider-b", factor=limit_b)]
    return sim.run(END - START, start=START, seed=seed, faults=faults, router=Breaker(slow=True), traffic=3.0)


if __name__ == "__main__":
    print(table("main provider down for an hour", runs("outage")))
    print(table("main provider three times slower for an hour", runs("slow")))
    full = eid()
    print("Eid: peak overflow", overflow_rpm(full), "a minute against provider-b's quota of",
          sim.BACKENDS["provider-b"]["rpm"], "| available", outcome(full)["available"])
    tight = eid(100)
    print("Eid, provider-b holding customers to 100 a minute: available", outcome(tight)["available"],
          "budget", budget_share(tight))
