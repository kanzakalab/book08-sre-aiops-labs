"""Chapter 18, Exercise 1: the game day with provider-b also holding PolicyDesk to thirty a minute."""
from solutions import common  # noqa: F401
from shared import sim
from ch14 import registry
from ch18 import capstone


def game_day_busy_b(seed: int = 7) -> dict:
    faults = [sim.Fault("outage", capstone.GD_START, capstone.GD_END, target="provider-a"),
              sim.Fault("gpu_loss", capstone.GD_START, capstone.GD_END, factor=0.5),
              sim.Fault("rate_limit", 0, 2880, target="provider-b", factor=30)]
    res = sim.run(capstone.DAY[1] - capstone.DAY[0], start=capstone.DAY[0], seed=seed, faults=faults,
                  router=capstone.STACKS["PolicyDesk v8"](), backends=registry.blended("small-3b v2.1", 0.4))
    h = [r for r in res.requests if capstone.GD_START <= r.minute < capstone.GD_END]
    ok = [r for r in h if r.ok]
    month = capstone.providers.month_requests()
    return {"available %": round(100 * len(ok) / len(h), 2),
            "fast %": round(100 * sum(r.ttft_ms <= 2000 for r in ok) / len(ok), 1),
            "budget %": round(100 * (len(h) - len(ok)) / (0.005 * month), 1),
            "served by small": sum(r.backend == "small" for r in ok)}


if __name__ == "__main__":
    print(game_day_busy_b())
