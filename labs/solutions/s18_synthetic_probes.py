"""Chapter 18, Lab step 2: probe a provider without users' questions."""
import functools

from solutions import common  # noqa: F401
from shared import sim
from ch08 import chaos
from ch14 import registry
from ch18 import capstone


class SyntheticProbes(chaos.CapacityAware):
    """While a provider's breaker is open, a synthetic question tests it each minute after the cooldown; users'
    questions go to it only once a probe has passed."""

    def pick(self, state):
        m = state["minute"]
        for b in self.providers:
            until = self.open_until.get(b, -1)
            if until < 0:                                   # closed: never opened, or a probe has passed
                return b
            if until < m:
                down = any(f.kind == "outage" and f.target == b for f in state["faults"])   # the probe's answer
                self.open_until[b] = m + self.cooldown if down else -1
                if not down:
                    return b
        return "small" if self.open_until.get("provider-b", -1) >= m else "provider-b"


@functools.lru_cache(maxsize=None)
def hour(router: str, seed: int = 7) -> dict:
    make = {"user probes": lambda: chaos.CapacityAware(slow=True), "synthetic probes": lambda: SyntheticProbes(slow=True)}
    faults = [sim.Fault("outage", capstone.GD_START, capstone.GD_END, target="provider-a"),
              sim.Fault("gpu_loss", capstone.GD_START, capstone.GD_END, factor=0.5)]
    res = sim.run(capstone.DAY[1] - capstone.DAY[0], start=capstone.DAY[0], seed=seed, faults=faults,
                  router=make[router](), backends=registry.blended("small-3b v2.1", 0.4))
    h = [r for r in res.requests if capstone.GD_START <= r.minute < capstone.GD_END]
    bad = [r for r in h if not r.ok]
    return {"failed": len(bad), "to provider-a after the first minute":
            sum(r.backend == "provider-a" and r.minute > capstone.GD_START for r in bad),
            "available %": round(100 * (len(h) - len(bad)) / len(h), 2)}


if __name__ == "__main__":
    for k in ("user probes", "synthetic probes"):
        print(f"{k}: {hour(k)}")
