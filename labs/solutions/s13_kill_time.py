"""Chapter 13, Lab step 2: what the minutes before the kill switch cost."""
from solutions import common  # noqa: F401
from shared import sim
from ch13 import incident


def by_freeze(minutes=(26, 31, 38, 50)) -> dict:
    out = {}
    for k in minutes:
        kill = incident.SURGE + k
        acts = incident.agent(kill)
        out[sim.clock(kill)[3:]] = {"actions": len(acts), "bad": incident.outcome(incident.replay(acts, kill))["bad"]}
    return out


if __name__ == "__main__":
    for t, v in by_freeze().items():
        print(f"frozen at {t}: {v}")
