"""Chapter 8, Exercise 4: the fixed game day on twenty seeds."""
from collections import Counter

from solutions import common  # noqa: F401
from ch08 import chaos


def robustness(seeds=range(1, 21), router: str = "game-day fixes") -> dict:
    held = Counter()
    for s in seeds:
        res = chaos.run(router, s)
        for e in chaos.EXPERIMENTS:
            held[e["name"]] += chaos.check(res, e)["held"]
    return dict(held)


if __name__ == "__main__":
    for name, n in robustness().items():
        print(f"{name:<42} held on {n} of 20 seeds")
