"""Chapter 3, Exercise 3: keep every slow trace, plus a small random share."""
import random

from solutions import common  # noqa: F401
from shared import sim
from ch03 import observe


def compare(seed: int = 7) -> dict:
    res = sim.run(60, start=13 * 60, seed=seed, faults=[sim.Fault("slow_retrieval", 13 * 60, 14 * 60, factor=1800)])
    rng = random.Random(seed)
    kept = [sim.trace_of(r) for r in res.requests if r.ttft_ms > 2000 or rng.random() < 0.01]
    return {"random 5%": {"traces": len(res.traces), "slowest": observe.slowest_stage(res.traces)},
            "slow kept + 1%": {"traces": len(kept), "slowest": observe.slowest_stage(kept)}}


if __name__ == "__main__":
    for k, v in compare().items():
        print(f"{k}: {v['traces']} traces, {v['slowest']}")
