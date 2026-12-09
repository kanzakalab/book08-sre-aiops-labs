"""Chapter 12, Exercise 1: check clock times as well as numbers."""
import re

from solutions import common  # noqa: F401
from ch11 import chatops
from ch12 import postmortem as pm


def allowed_times(seed: int = 7) -> set:
    times = {chatops.clock(t) for t, _, _ in chatops.CHANNEL}
    times |= set(re.findall(pm.TIME, " ".join(m for _, _, m in chatops.CHANNEL)))
    times.add(pm.impact(seed)["from"])
    return times


def stray_times(text: str, seed: int = 7) -> list:
    return sorted(set(re.findall(pm.TIME, text)) - allowed_times(seed))


if __name__ == "__main__":
    d = pm.draft()
    print("draft:", stray_times(d))
    print("one time changed:", stray_times(d.replace("busy mode at 12:02", "busy mode at 12:20")))
