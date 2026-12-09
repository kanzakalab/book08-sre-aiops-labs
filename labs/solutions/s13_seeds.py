"""Chapter 13, Exercise 2: does the conclusion about the plan hold on other seeds?"""
from solutions import common  # noqa: F401
from shared import sim
from ch13 import incident


def check(seeds=(1, 2, 3)) -> dict:
    out = {}
    for s in seeds:
        r = {k: incident.outcome(v)["bad"] for k, v in incident.runs(s).items()}
        out[s] = {"order": [sim.clock(t)[3:] + " " + a for t, a in incident.agent(seed=s)],
                  "plan halves it": r["frozen, then the plan at 12:44"] < 0.6 * r["agent frozen at 12:38"],
                  "narrow + early best": min(r, key=r.get) == "scheduler, plan at 12:10"}
    return out


if __name__ == "__main__":
    for s, v in check().items():
        print(s, v)
