"""Chapter 6, Exercise 4: what each plan spent of the month's budgets."""
from solutions import common  # noqa: F401
from ch05 import providers
from ch06 import degrade


def spent(plan: str) -> dict:
    res = degrade.run(plan)
    month = providers.month_requests()
    ok = [r for r in res.requests if r.ok]
    failed = len(res.requests) - len(ok)
    slow = sum(r.ttft_ms > 2000 for r in ok)
    return {"availability budget %": round(100 * failed / (0.005 * month), 1),
            "first-token budget %": round(100 * slow / (0.05 * month), 1)}


if __name__ == "__main__":
    for p in degrade.PLANS:
        print(f"{p:<24} {spent(p)}")
