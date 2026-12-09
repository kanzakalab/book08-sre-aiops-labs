"""Chapter 0: the arithmetic underneath reliability, checked against the simulator.

Run: python3 labs/ch00/primer.py
"""
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402


def mean(xs):
    return sum(xs) / len(xs)


def tail_story(seed: int = 7) -> dict:
    """Mean, median, and tail of time to first token over a simulated afternoon."""
    r = sim.run(240, start=720, seed=seed)
    t = [x.ttft_ms for x in r.requests if x.ok]
    return {"n": len(t), "mean": round(mean(t)), "p50": round(sim.percentile(t, 50)),
            "p95": round(sim.percentile(t, 95)), "p99": round(sim.percentile(t, 99))}


def averaged_p95(seed: int = 7) -> dict:
    """The mean of per-minute p95s against the true p95 of all requests: percentiles do not average."""
    r = sim.run(240, start=720, seed=seed, faults=[sim.Fault("slow", 800, 815, "cage", 4.0)])
    per_minute = [m["ttft_p95"] for m in r.minutes.values() if m["ok"]]
    allv = [x.ttft_ms for x in r.requests if x.ok]
    return {"mean_of_p95s": round(mean(per_minute)), "true_p95": round(sim.percentile(allv, 95))}


BUCKETS = [100, 250, 500, 1000, 2500, 5000, 10000, 30000]   # upper bounds in ms, like a histogram metric


def histogram(values, bounds=BUCKETS) -> list:
    """Cumulative counts per upper bound, as a metrics system stores latency."""
    return [sum(1 for v in values if v <= b) for b in bounds]


def percentile_from_histogram(cum, q: float, bounds=BUCKETS) -> float:
    """Estimate a percentile by linear interpolation inside the bucket that holds it."""
    total = cum[-1]
    rank = q / 100.0 * total
    lo_bound, lo_count = 0.0, 0
    for b, c in zip(bounds, cum):
        if c >= rank:
            frac = (rank - lo_count) / (c - lo_count) if c > lo_count else 0.0
            return lo_bound + frac * (b - lo_bound)
        lo_bound, lo_count = b, c
    return float(bounds[-1])


def merged_histograms(seed: int = 7) -> dict:
    """Histograms from two sites merge by adding counts; their p95s cannot be merged."""
    a = [x.ttft_ms for x in sim.run(120, start=720, seed=seed).requests if x.ok]
    b = [x.ttft_ms for x in sim.run(120, start=720, seed=seed + 1,
                                     faults=[sim.Fault("slow", 0, 99999, "cage", 2.5)]).requests if x.ok]
    ha, hb = histogram(a), histogram(b)
    merged = [x + y for x, y in zip(ha, hb)]
    return {"p95_a": round(sim.percentile(a, 95)), "p95_b": round(sim.percentile(b, 95)),
            "true_p95": round(sim.percentile(a + b, 95)),
            "from_histogram": round(percentile_from_histogram(merged, 95))}


def downtime_minutes(target: float, days: int = 28) -> float:
    """Minutes of total outage an availability target allows over a window."""
    return round((1 - target) * days * 24 * 60, 1)


def serial(*avail) -> float:
    """Availability of a chain: every part must work."""
    p = 1.0
    for a in avail:
        p *= a
    return round(p, 6)


def parallel(*avail) -> float:
    """Availability of redundant parts, any one of which suffices, if their failures are independent."""
    q = 1.0
    for a in avail:
        q *= 1 - a
    return round(1 - q, 6)


def correlated_parallel(a: float, b: float, shared: float) -> float:
    """Two redundant parts that also share a common dependency (a region, a library, a bad config)."""
    return round(shared * parallel(a, b), 6)


def retry_success(p_fail: float, attempts: int) -> float:
    """Chance a request eventually succeeds with independent retries."""
    return round(1 - p_fail ** attempts, 6)


def retry_load(p_fail: float, attempts: int) -> float:
    """Expected calls per request: 1 + p + p^2 + ... up to the attempt limit."""
    return round(sum(p_fail ** k for k in range(attempts)), 4)


def mm1_wait(service_s: float, utilisation: float) -> float:
    """Mean time in an M/M/1 system: service time divided by the idle share."""
    return round(service_s / (1 - utilisation), 3)


def simulate_queue(utilisation: float, service_s: float = 1.0, n: int = 40000, seed: int = 3) -> float:
    """Mean time in system for one server with random arrivals and service, to check the formula."""
    rng = random.Random(seed)
    lam = utilisation / service_s
    t = free_at = 0.0
    total = 0.0
    for _ in range(n):
        t += rng.expovariate(lam)
        start = max(t, free_at)
        free_at = start + rng.expovariate(1 / service_s)
        total += free_at - t
    return round(total / n, 3)


def littles_law(arrivals_per_s: float, time_in_system_s: float) -> float:
    """Average number in the system: L = lambda * W."""
    return round(arrivals_per_s * time_in_system_s, 3)


def fan_out_slow(p_slow: float, calls: int) -> float:
    """Chance a request waits on at least one slow call when it makes `calls` in parallel."""
    return round(1 - (1 - p_slow) ** calls, 4)


def burn_rate(error_rate: float, target: float) -> float:
    """How many times faster than allowed the budget is being spent."""
    return round(error_rate / (1 - target), 3)


def hours_to_exhaustion(rate: float, days: int = 28) -> float:
    """At a steady burn rate, how long a full budget lasts."""
    return round(days * 24 / rate, 2)


def availability_from_repair(mtbf_h: float, mttr_h: float) -> float:
    return round(mtbf_h / (mtbf_h + mttr_h), 6)


def wilson(good: int, n: int, z: float = 1.96) -> tuple:
    """A 95% interval for a proportion measured on a sample, such as answers a judge scored."""
    if n == 0:
        return (0.0, 1.0)
    p = good / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - h) / d, 4), round((c + h) / d, 4))


def judged_quality(seed: int = 7) -> dict:
    """Accuracy the online judge reports for one hour, its interval, and the truth it estimates."""
    r = sim.run(60, start=780, seed=seed)
    served = [x for x in r.requests if x.ok]
    judged = [x for x in served if x.judged]
    good = sum(x.judge_says_correct for x in judged)
    return {"judged": len(judged), "judge_rate": round(good / len(judged), 3),
            "interval": wilson(good, len(judged)),
            "true_rate": round(sum(x.correct for x in served) / len(served), 3)}


if __name__ == "__main__":
    print("tail:", tail_story())
    print("averaged p95:", averaged_p95())
    print("merged histograms:", merged_histograms())
    print("downtime minutes in 28 days at 99%, 99.9%, 99.95%:",
          [downtime_minutes(t) for t in (0.99, 0.999, 0.9995)])
    print("chain of gateway, retriever, model:", serial(0.9995, 0.999, 0.998))
    print("two providers, independent:", parallel(0.995, 0.995), "sharing 99.9%:", correlated_parallel(0.995, 0.995, 0.999))
    print("retries at 10% failure, 3 attempts:", retry_success(0.1, 3), "load", retry_load(0.1, 3),
          "at 60% failure:", retry_success(0.6, 3), "load", retry_load(0.6, 3))
    print("M/M/1 time in system at 50/80/90/95%:", [mm1_wait(1.0, u) for u in (0.5, 0.8, 0.9, 0.95)])
    print("simulated at 50/80/90%:", [simulate_queue(u) for u in (0.5, 0.8, 0.9)])
    print("Little: 0.82 model requests/s for 7.5 s =", littles_law(0.82, 7.5), "in flight of 12 streams")
    print("fan-out of 1% slow over 1, 5, 20 calls:", [fan_out_slow(0.01, c) for c in (1, 5, 20)])
    print("burn rate of 5% errors against 99%:", burn_rate(0.05, 0.99), "hours to exhaust:", hours_to_exhaustion(5.0))
    print("availability from MTBF 300 h, MTTR 1 h:", availability_from_repair(300, 1))
    print("judged quality:", judged_quality())
