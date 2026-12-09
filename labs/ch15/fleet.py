"""Chapter 15: upgrading the inference engine on every GPU in the cage. A canary node finds what a benchmark
did not; then compare upgrade plans by the error budget each spends: all at once, one node at a time with
and without a readiness gate, at the peak or at dawn, with and without the spare server.

Run: python3 labs/ch15/fleet.py
"""
import functools
import math
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402

F = sim.Fault
NODES = 4                       # GPU servers in the cage, three streams each
LOAD, WARM = 6, 10              # minutes to load the weights onto a node, then to warm it
AVAIL, FAST = 0.995, 0.95       # the availability and first-token objectives (Chapter 2)

# The engine versions: speed per stream, and the share of requests that fail with a 500 on the new engine
# when a node is busy (a scheduler bug under preemption, found by the canary).
ENGINES = {"e5": {"tps": 35.0, "busy_err": 0.0},
           "e6": {"tps": 42.0, "busy_err": 0.02},
           "e6.1": {"tps": 42.0, "busy_err": 0.0}}


# --- The canary -----------------------------------------------------------------------------------------

def canary_backends(new: str) -> dict:
    """The cage split into three old nodes and one new one, as two backends."""
    spec = {k: dict(v) for k, v in sim.BACKENDS.items()}
    per = spec["cage"]["streams"] // NODES
    spec["cage"]["streams"] = per * (NODES - 1)
    spec["cage-new"] = dict(spec["cage"], streams=per, tps=ENGINES[new]["tps"])
    return spec


class CanaryRouter(providers.ByErrors):
    """Chapter 5's router; a quarter of what it sends to the cage goes to the canary node, by request id."""

    def __init__(self, new: str):
        super().__init__()
        self.err = ENGINES[new]["busy_err"]

    def __call__(self, req, state):
        b = super().__call__(req, state)
        if b == "cage" and zlib.crc32(req.trace_id.encode()) % NODES == 0:
            return "cage-new"
        return b


@functools.lru_cache(maxsize=None)
def canary(new: str, start: int = 9 * 60, minutes: int = 300, seed: int = 7):
    res = sim.run(minutes, start=start, seed=seed, router=CanaryRouter(new), backends=canary_backends(new))
    rng = __import__("random").Random(seed + 5)
    err = ENGINES[new]["busy_err"]
    for r in res.requests:                    # the new engine's bug: a 500 now and then when the node is busy
        if r.backend == "cage-new" and r.ok and res.minutes[r.minute]["util"].get("cage-new", 0) > 0.5 \
                and rng.random() < err:
            r.status, r.correct = 500, False
    return res


def canary_verdict(res, z: float = 3.0, min_requests: int = 200) -> dict:
    """Walk the canary minute by minute: compare the new node's error rate with the old nodes'. Roll back when
    the new node is worse by z standard errors on at least min_requests requests."""
    n = {"cage": [0, 0], "cage-new": [0, 0]}
    for m in sorted(res.minutes):
        for r in res.requests:
            if r.minute == m and r.backend in n:
                n[r.backend][0] += 1
                n[r.backend][1] += not r.ok
        (no, eo), (nn, en) = n["cage"], n["cage-new"]
        if nn >= min_requests:
            p = (eo + en) / (no + nn)
            se = math.sqrt(max(p * (1 - p), 1e-9) * (1 / no + 1 / nn))
            if (en / nn - eo / no) / se >= z:
                return {"decision": "roll back", "after": sim.clock(m)[3:], "new errors": en, "new requests": nn}
    return {"decision": "promote", "after": sim.clock(max(res.minutes))[3:], "new errors": n["cage-new"][1],
            "new requests": n["cage-new"][0]}


def benchmark(new: str) -> dict:
    """What the vendor's benchmark measures: tokens a second on an idle node. It cannot see the bug."""
    return {"tokens a second": ENGINES[new]["tps"], "errors at idle": 0.0}


# --- The rollout ----------------------------------------------------------------------------------------

def plan_faults(start: int, nodes_at_once: int, ready_gate: bool) -> list:
    """Upgrade the cage in waves of `nodes_at_once` nodes from `start`. A node being upgraded serves nothing
    while its weights load; then it warms. With a readiness gate, it gets no traffic until warm; without,
    it takes its share of traffic cold, and every request it serves waits on the warm-up."""
    out, t = [], start
    for _ in range(math.ceil(NODES / nodes_at_once)):
        share = nodes_at_once / NODES
        if ready_gate:
            out.append(F("gpu_loss", t, t + LOAD + WARM, factor=min(0.999, share)))
        else:
            out.append(F("gpu_loss", t, t + LOAD, factor=min(0.999, share)))
            out.append(F("cold_start", t + LOAD, t + LOAD + WARM, target="cage", factor=4000 * share))
        t += LOAD + WARM
    return out


PLANS = {
    "all at once, 14:00": (14 * 60, NODES, True, False),
    "one at a time, 14:00, no readiness gate": (14 * 60, 1, False, False),
    "one at a time, 14:00": (14 * 60, 1, True, False),
    "one at a time, 06:00": (6 * 60, 1, True, False),
    "one at a time, 14:00, spare server first": (14 * 60, 1, True, True),
}


@functools.lru_cache(maxsize=None)
def rollout(plan: str, busy: bool = False, seed: int = 7):
    start, k, gate, spare = PLANS[plan]
    spec = {k_: dict(v) for k_, v in sim.BACKENDS.items()}
    if spare:                                   # the spare server from rack A joins first, so capacity never drops
        spec["cage"]["streams"] += spec["cage"]["streams"] // NODES
    span = math.ceil(NODES / k) * (LOAD + WARM)
    faults = plan_faults(start, k, gate)
    if busy:                                    # providers holding us to Eid-week quotas (Chapter 13)
        faults += [F("rate_limit", 0, 2880, target="provider-a", factor=40),
                   F("rate_limit", 0, 2880, target="provider-b", factor=30)]
    return sim.run(span + 30, start=start - 10, seed=seed, faults=faults,
                   router=providers.ByErrors(), backends=spec)


def spent(result) -> dict:
    """Share of the 28-day availability and first-token budgets the rollout's window spent."""
    month = providers.month_requests()
    failed = sum(not r.ok for r in result.requests)
    slow = sum(r.ok and r.ttft_ms > 2000 for r in result.requests)
    return {"availability budget %": round(100 * failed / ((1 - AVAIL) * month), 2),
            "first-token budget %": round(100 * slow / ((1 - FAST) * month), 2),
            "provider cost, taka": round(sum(r.cost for r in result.requests if r.backend.startswith("provider")))}


def capacity_after(new: str) -> float:
    """How many more requests a minute the cage serves at the same headroom with the new engine."""
    return round(ENGINES[new]["tps"] / ENGINES["e5"]["tps"] - 1, 3)


if __name__ == "__main__":
    print("benchmark e6:", benchmark("e6"))
    for e in ("e6", "e6.1"):
        print(f"canary {e}:", canary_verdict(canary(e)))
    for busy in (False, True):
        print("providers busy:" if busy else "providers normal:")
        for p in PLANS:
            print(f"  {p:<42}", spent(rollout(p, busy)))
    print("capacity gained by e6.1:", capacity_after("e6.1"))
