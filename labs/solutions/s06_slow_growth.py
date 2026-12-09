"""Chapter 6, Exercise 2: grow a provider's allowance by one a minute instead of five."""
import functools

from solutions import common  # noqa: F401
from shared import sim
from ch06 import degrade


class Cautious(degrade.Planner):
    """The same planner, testing a provider's limit by `step` more a minute while it accepts everything."""

    def __init__(self, *a, step: int = 1, **kw):
        super().__init__(*a, **kw)
        self.step = step

    def plan(self, state):
        super().plan(state)
        for b in ("provider-a", "provider-b"):
            if state["err"].get(b, 0.0) < 0.05:
                self.allow[b] += self.step - 5


@functools.lru_cache(maxsize=None)
def compare(seed: int = 7) -> dict:
    out = {}
    ladder = {"staff": degrade.ALL + ["small"], "standard": degrade.ALL + ["small"]}
    for step in (5, 1):
        router = Cautious(ladder, reserve=0.25, step=step)
        res = sim.run(degrade.END - degrade.START, start=degrade.START, seed=seed, faults=degrade.faults(),
                      router=router, traffic=degrade.TRAFFIC)
        prov = [r for r in res.requests if r.backend.startswith("provider")]
        out[step] = {"waited and failed": sum(r.status == 429 and r.backend != "shed" for r in res.requests),
                     "sent to providers": len(prov), "goodput": degrade.goodput(res)}
    return out


if __name__ == "__main__":
    print(compare())
