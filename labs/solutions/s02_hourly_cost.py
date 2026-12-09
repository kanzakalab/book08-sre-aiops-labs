"""Chapter 2, Exercise 3: cost per question by hour instead of by day."""
from collections import defaultdict

from solutions import common  # noqa: F401
from ch02 import slos


def breaches(seed: int = 7) -> dict:
    res = slos.month(seed)
    hours, days = defaultdict(lambda: [0.0, 0]), defaultdict(lambda: [0.0, 0])
    for r in res.requests:
        for key, d in ((r.minute // 60, hours), (r.minute // slos.DAY, days)):
            d[key][0] += r.cost
            d[key][1] += 1
    over = lambda d: sum(1 for c, n in d.values() if n >= 20 and c / n > slos.COST_TARGET)
    return {"hours": len(hours), "hours over": over(hours), "days": len(days), "days over": over(days)}


if __name__ == "__main__":
    print(breaches())
