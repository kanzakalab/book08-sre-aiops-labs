"""Chapter 14, Lab step 3: a gate for the judge, on right and wrong answers separately."""
import random

from solutions import common  # noqa: F401
from ch14 import registry


def judge_gate(judge: str, per_class: int = 1000, floor: float = 0.90, seed: int = 7) -> dict:
    rng = random.Random(f"gate-{judge}-{seed}")
    j = registry.JUDGES[judge]
    out = {}
    for truth in (True, False):
        agree = 0
        for _ in range(per_class):
            says = truth if rng.random() < j["agrees"] else not truth
            if not truth and rng.random() < j["lenient"]:
                says = True
            agree += says == truth
        out["on right answers" if truth else "on wrong answers"] = round(agree / per_class, 3)
    out["passes"] = all(v >= floor for v in out.values())
    return out


if __name__ == "__main__":
    for j in registry.JUDGES:
        print(j, judge_gate(j))
