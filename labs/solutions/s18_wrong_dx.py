"""Chapter 18, Lab step 3: a wrong diagnosis, verified in the wrong world."""
from solutions import common  # noqa: F401
from ch10 import rca
from ch18 import capstone


def wrong(name: str = "stale index", cause: str = "retrieval") -> dict:
    real = rca.diagnose

    def lying(n, seed=7):
        d = real(n, seed)
        return {**d, "cause": cause} if n == name else d
    rca.diagnose = lying
    try:
        r = capstone.respond(name)
    finally:
        rca.diagnose = real
    return {"remedy": r["remedy"], "how": r["how"], "staging verified": r["staging"]["verified"],
            "bad without": r["none"], "bad with": r["bad"]}


if __name__ == "__main__":
    print(wrong())
