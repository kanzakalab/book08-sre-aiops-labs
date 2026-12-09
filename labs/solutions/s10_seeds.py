"""Chapter 10, Exercise 4: the April runbook at level 2 on ten seeds."""
from collections import Counter

from solutions import common  # noqa: F401
from ch10 import rca


def earned(seeds=range(1, 11)) -> dict:
    helped, harmed = Counter(), Counter()
    for s in seeds:
        for name, cause, remedy, acted, none, bad, effect in rca.scorecard(rca.RUNBOOK_V2, 2, s)["rows"]:
            helped[(remedy, name)] += effect == "helped"
            harmed[(remedy, name)] += effect == "harmed"
    return {k: (helped[k], harmed[k]) for k in sorted(helped, key=str)}


if __name__ == "__main__":
    for (remedy, name), (h, x) in earned().items():
        print(f"{str(remedy):<26} {name:<28} helped {h:>2}/10  harmed {x:>2}/10")
