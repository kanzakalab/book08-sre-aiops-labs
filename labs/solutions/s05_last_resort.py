"""Chapter 5, Exercise 3: the small model as the last fallback when both providers are down."""
from solutions import common  # noqa: F401
from shared import sim
from ch05 import providers
from ch08 import chaos

W = (12 * 60, 13 * 60)


def both_down(router: str, seed: int = 7) -> dict:
    make = {"breaker": providers.Breaker, "breaker, last resort": chaos.LastResort}[router]
    faults = [sim.Fault("gpu_loss", *W, factor=0.5), sim.Fault("outage", *W, target="provider-a"),
              sim.Fault("outage", *W, target="provider-b")]
    res = sim.run(90, start=W[0] - 15, seed=seed, faults=faults, router=make())
    rs = [r for r in res.requests if W[0] <= r.minute < W[1]]
    ok = [r for r in rs if r.ok]
    return {"available %": round(100 * len(ok) / len(rs), 1), "right %": round(100 * sum(r.correct for r in ok) / len(ok), 1),
            "served by small": sum(r.backend == "small" for r in ok)}


if __name__ == "__main__":
    for k in ("breaker", "breaker, last resort"):
        print(f"{k}: {both_down(k)}")
