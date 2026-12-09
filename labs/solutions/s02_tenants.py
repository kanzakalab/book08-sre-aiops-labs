"""Chapter 2, Exercise 1: which tenant spent the most availability budget on day 3."""
from collections import defaultdict

from solutions import common  # noqa: F401
from ch02 import slos


def day_by_tenant(day: int = 3, seed: int = 7) -> dict:
    n, bad = defaultdict(int), defaultdict(int)
    for r in slos.month(seed).requests:
        if r.minute // slos.DAY == day:
            n[r.tenant] += 1
            bad[r.tenant] += not r.ok
    return {t: {"requests": n[t], "failed": bad[t],
                "availability": round(1 - bad[t] / n[t], 4),
                "day's budget spent": round(bad[t] / (0.005 * n[t]), 1)} for t in sorted(n)}


if __name__ == "__main__":
    for t, v in day_by_tenant().items():
        print(f"{t:<8} {v}")
