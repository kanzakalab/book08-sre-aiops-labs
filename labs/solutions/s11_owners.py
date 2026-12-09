"""Chapter 11, Exercise 2: open items listed by owner."""
import re
from collections import defaultdict

from solutions import common  # noqa: F401
from ch11 import chatops


def by_owner(channel) -> dict:
    out = defaultdict(list)
    for item in chatops.keep_timeline(channel)["open"]:
        m = re.search(r"ASK (\w+):", item)
        out[m.group(1) if m else "unassigned"].append(item)
    return dict(out)


if __name__ == "__main__":
    for owner, items in by_owner(chatops.CHANNEL).items():
        print(owner, items)
