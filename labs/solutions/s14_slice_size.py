"""Chapter 14, Lab step 2: how large the Bangla slice must be to see v2's regression."""
from solutions import common  # noqa: F401
from ch14 import registry


def flagged(sizes=(400, 800, 1600, 3200), seeds=range(1, 11)) -> dict:
    saved, out = dict(registry.GOLDEN), {}
    try:
        for n in sizes:
            registry.GOLDEN["bn"] = n
            out[n] = sum(registry.compare("small-3b v1", "small-3b v2", seed=s)["bn"]["regression"] for s in seeds)
    finally:
        registry.GOLDEN.clear()
        registry.GOLDEN.update(saved)
    return out


if __name__ == "__main__":
    for n, k in flagged().items():
        print(f"{n:>5} Bangla questions: regression flagged on {k} of 10 seeds")
