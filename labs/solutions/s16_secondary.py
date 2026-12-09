"""Chapter 16, Exercise 1: a secondary takes the pager after the primary's night page."""
from collections import Counter

from solutions import common  # noqa: F401
from ch16 import oncall as o


def with_secondary() -> dict:
    """After a night page someone had to act on, the next page in the same week goes to the secondary, the
    next person in the rotation."""
    who = Counter()
    rested = set()
    for w, h, _, act in o.PAGES:
        primary = o.ROTATION[w % len(o.ROTATION)]
        secondary = o.ROTATION[(w + 1) % len(o.ROTATION)]
        if w in rested:
            who[secondary] += 1
            rested.discard(w)
        else:
            who[primary] += 1
        if o.night(h) and act:
            rested.add(w)
    return dict(who)


if __name__ == "__main__":
    print("before:", {k: v["pages"] for k, v in o.load().items()})
    print("after: ", with_secondary())
