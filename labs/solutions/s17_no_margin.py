"""Chapter 17, Lab step 2: the forecast without its margin."""
from solutions import common  # noqa: F401
from ch17 import capacity


def late_servers(margin: bool, seeds=range(1, 11)) -> int:
    saved = capacity.fit
    if not margin:
        def fit(history, day):
            line = saved(history, day)
            known = {d for s, (n, _) in capacity.CALENDAR.items() for d in range(s, s + n)} | set(capacity.EID)
            pts = [(d, history[d]) for d in range(day - 42, day) if d % 7 not in (4, 5) and d not in known]
            mx = sum(d for d, _ in pts) / len(pts)
            my = sum(v for _, v in pts) / len(pts)
            slope = sum((d - mx) * (v - my) for d, v in pts) / sum((d - mx) ** 2 for d, _ in pts)
            return lambda x: my + slope * (x - mx)
        capacity.fit = fit
    try:
        return sum(capacity.order_day(s).get("spare days", -1) < 0 for s in seeds)
    finally:
        capacity.fit = saved


if __name__ == "__main__":
    print({"with margin": late_servers(True), "without": late_servers(False)})
