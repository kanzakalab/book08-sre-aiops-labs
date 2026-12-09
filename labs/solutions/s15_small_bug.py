"""Chapter 15, Lab step 2: bugs smaller than the canary can see."""
from solutions import common  # noqa: F401
from ch15 import fleet


def canary_for(rate: float) -> dict:
    saved = fleet.ENGINES["e6"]["busy_err"]
    try:
        fleet.ENGINES["e6"]["busy_err"] = rate
        fleet.canary.cache_clear()
        return fleet.canary_verdict(fleet.canary("e6"))
    finally:
        fleet.ENGINES["e6"]["busy_err"] = saved
        fleet.canary.cache_clear()


if __name__ == "__main__":
    for rate in (0.02, 0.01, 0.005, 0.001):
        print(f"busy error rate {rate}: {canary_for(rate)}")
