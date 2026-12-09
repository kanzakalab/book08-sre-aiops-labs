"""Chapter 5, Exercise 2: a cooldown that doubles each time a provider fails its probes."""
import functools

from solutions import common  # noqa: F401
from shared import sim
from ch05 import providers

OUTAGE = (12 * 60, 14 * 60)


class Backoff(providers.Breaker):
    """Each time a provider is seen failing again after being closed or probed, its cooldown doubles, up to
    `most` minutes; a provider that passes its probes starts again from the base."""

    def __init__(self, most: int = 20, **kw):
        super().__init__(**kw)
        self.base, self.most, self.cool = self.cooldown, most, {}

    def watch(self, state):
        m = state["minute"]
        for b in self.providers:
            bad = not state["healthy"].get(b, True)
            if bad and self.open_until.get(b, -1) < m:
                self.cool[b] = min(self.most, self.cool[b] * 2) if b in self.cool else self.base
                self.open_until[b] = m + self.cool[b]
            elif not bad and self.open_until.get(b, -1) < m - 1:
                self.cool.pop(b, None)


@functools.lru_cache(maxsize=None)
def failures(router: str, seed: int = 7) -> int:
    make = {"fixed": providers.Breaker, "doubling": Backoff}[router]
    faults = [sim.Fault("gpu_loss", *OUTAGE, factor=0.6), sim.Fault("outage", *OUTAGE, target="provider-a")]
    res = sim.run(180, start=11 * 60 + 30, seed=seed, faults=faults, router=make())
    return sum(not r.ok for r in res.requests if OUTAGE[0] <= r.minute < OUTAGE[1])


if __name__ == "__main__":
    print({k: failures(k) for k in ("fixed", "doubling")})
