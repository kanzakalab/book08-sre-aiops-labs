"""Chapter 12, Exercise 4: the counterfactual's spread across seeds."""
from solutions import common  # noqa: F401
from ch10 import rca
from ch12 import postmortem as pm


def spread(seeds=range(1, 11)) -> dict:
    with_, without = [], []
    for s in seeds:
        start = pm.impact_start(s)
        with_.append(rca.bad(pm.record(s), start, pm.CLOSE))
        without.append(rca.bad(pm.without_busy_mode(s), start, pm.CLOSE))
    return {"with busy mode": (min(with_), max(with_)), "without": (min(without), max(without)),
            "saved, every seed": all(a < b for a, b in zip(with_, without))}


if __name__ == "__main__":
    print(spread())
