"""Chapter 0, Exercise 4: judged answers for a two-point interval."""
from solutions import common  # noqa: F401
from shared import sim
from ch00 import primer


def needed(p: float = 0.88, width: float = 0.02) -> int:
    n = 50
    while True:
        lo, hi = primer.wilson(round(p * n), n)
        if hi - lo <= width:
            return n
        n += 50


def share_of_afternoon(n: int, seed: int = 7) -> dict:
    res = sim.run(60, start=13 * 60, seed=seed)
    answered = sum(r.ok and r.backend != "cache" for r in res.requests)
    return {"answered in the hour": answered, "judged needed": n, "share to judge": round(n / answered, 2)}


if __name__ == "__main__":
    n = needed()
    print("judged answers for a two-point interval at 88%:", n)
    print(share_of_afternoon(n))
