"""Chapter 15, Lab step 3: two nodes at a time."""
from solutions import common  # noqa: F401
from ch15 import fleet


def two_at_a_time() -> dict:
    fleet.PLANS["two at a time, 14:00"] = (14 * 60, 2, True, False)
    try:
        return {p: fleet.spent(fleet.rollout(p)) for p in ("all at once, 14:00", "two at a time, 14:00",
                                                            "one at a time, 14:00")}
    finally:
        del fleet.PLANS["two at a time, 14:00"]


if __name__ == "__main__":
    for p, v in two_at_a_time().items():
        print(f"{p:<22} {v}")
