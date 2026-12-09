"""Chapter 0, Exercise 2: a retry budget."""
from solutions import common  # noqa: F401
from ch00 import primer


def retry_load_budgeted(p_fail: float, attempts: int, budget: float = 0.10) -> float:
    """Expected calls per request when retries may be at most `budget` of first attempts: once retries would
    pass the budget, the extra are refused, so the load is capped at 1 + budget."""
    retries = primer.retry_load(p_fail, attempts) - 1
    return round(1 + min(retries, budget), 4)


def run() -> dict:
    out = {}
    for p in (0.01, 0.10, 0.60):
        out[p] = {"no budget": primer.retry_load(p, 3), "budget": retry_load_budgeted(p, 3)}
    return out


if __name__ == "__main__":
    for p, v in run().items():
        print(f"failure {p:.0%}: {v}")
