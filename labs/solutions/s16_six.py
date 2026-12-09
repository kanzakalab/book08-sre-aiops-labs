"""Chapter 16, Lab step 3: six people, and day and night halves."""
from collections import Counter

from solutions import common  # noqa: F401
from ch16 import oncall as o


def six_people() -> dict:
    rot = o.ROTATION + ["sre-4"]
    pages = Counter(rot[w % len(rot)] for w, *_ in o.PAGES)
    return {"weeks each": round(o.WEEKS / len(rot), 1), "pages": dict(pages)}


def halves() -> dict:
    """Each week split: the primary takes the day, the next person in the rotation takes the night."""
    day, night = Counter(), Counter()
    for w, h, _, _ in o.PAGES:
        if o.night(h):
            night[o.ROTATION[(w + 1) % len(o.ROTATION)]] += 1
        else:
            day[o.ROTATION[w % len(o.ROTATION)]] += 1
    return {"day pages": dict(day), "night pages": dict(night)}


if __name__ == "__main__":
    print("six people:", six_people())
    print("halves:", halves())
