"""A seeded, minute-by-minute simulator of PolicyDesk's shared-cage serving path.

Every lab in the book runs against this module, so every number it prints can be repeated. Requests
arrive per tenant with a daily shape; a router chooses a backend for each; each minute's load on a
backend sets its queueing delay and, past capacity, its timeouts; faults injected for a span of minutes
change what a backend does. The result holds every request, per-minute metrics, log lines, and sampled
traces. Times are minutes from midnight of day 0 (Dhaka time); 540 is 09:00.
"""
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field

# Peak arrivals per minute at the daily maximum, and each tenant's priority class.
TENANTS = {
    "support": {"peak": 10.0, "priority": "staff"},
    "meghdut": {"peak": 32.0, "priority": "standard"},
    "nodi": {"peak": 18.0, "priority": "standard"},
}

# What each backend does when healthy. ttft in ms, tps tokens a second, quality is the probability an
# answer is right, cost in taka per request (placeholders), streams is concurrent capacity, rpm a quota,
# err the background share of requests that fail with a 500 even when nothing is wrong.
BACKENDS = {
    "cage": {"ttft": 420, "tps": 35.0, "quality": 0.90, "cost": 0.15, "streams": 12, "rpm": None, "err": 0.0004},
    "small": {"ttft": 260, "tps": 60.0, "quality": 0.78, "cost": 0.05, "streams": 8, "rpm": None, "err": 0.0004},
    "provider-a": {"ttft": 800, "tps": 60.0, "quality": 0.91, "cost": 2.40, "streams": 200, "rpm": 600, "err": 0.001},
    "provider-b": {"ttft": 950, "tps": 50.0, "quality": 0.88, "cost": 2.00, "streams": 200, "rpm": 300, "err": 0.002},
    "cache": {"ttft": 45, "tps": 400.0, "quality": 0.93, "cost": 0.01, "streams": 10_000, "rpm": None, "err": 0.0},
}

OUT_TOKENS = 240          # mean answer length in tokens
CACHE_HIT = 0.18          # share of questions answerable from the semantic cache (Book 1's measured rate)
TIMEOUT_MS = 30_000       # the gateway gives up on a request after this long
JUDGE_SAMPLE = 0.10       # share of answers the online judge scores
JUDGE_AGREES = 0.95       # how often the judge's verdict matches the truth
TRACE_SAMPLE = 0.05       # share of requests traced


def diurnal(minute: int) -> float:
    """Share of peak traffic at this minute of the day: quiet at night, highest early afternoon."""
    h = (minute % 1440) / 60.0
    return 0.12 + 0.88 * math.exp(-((h - 13.0) / 3.4) ** 2)


def clock(minute: int) -> str:
    """'d0 09:05' for minute 545."""
    d, m = divmod(minute, 1440)
    return f"d{d} {m // 60:02d}:{m % 60:02d}"


@dataclass
class Fault:
    """A fault active from start (inclusive) to end (exclusive), in minutes."""
    kind: str
    start: int
    end: int
    target: str = ""
    factor: float = 1.0

    def active(self, minute: int) -> bool:
        return self.start <= minute < self.end


@dataclass
class Request:
    minute: int
    tenant: str
    priority: str
    trace_id: str
    backend: str = ""
    status: int = 200
    ttft_ms: float = 0.0
    tps: float = 0.0
    out_tokens: int = 0
    correct: bool = True
    judged: bool = False
    judge_says_correct: bool = True
    cost: float = 0.0
    prompt: str = "p8"
    model: str = "open-8b-policydesk@v7"
    retrieve_ms: float = 35.0

    @property
    def ok(self) -> bool:
        return self.status == 200

    @property
    def total_ms(self) -> float:
        return self.ttft_ms + (1000.0 * self.out_tokens / self.tps if self.tps else 0.0)


@dataclass
class Result:
    requests: list = field(default_factory=list)
    minutes: dict = field(default_factory=dict)     # minute -> metrics dict
    logs: list = field(default_factory=list)
    traces: list = field(default_factory=list)


def poisson(rng: random.Random, lam: float) -> int:
    """Arrivals in one minute; normal approximation above 30 keeps it fast."""
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    k, p, limit = 0, 1.0, math.exp(-lam)
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def default_router(req: Request, state: dict) -> str:
    """Cache first, then the cage until it is nearly full, then the providers in order."""
    if state["cache_hit"]:
        return "cache"
    if state["util"].get("cage", 0.0) < 0.9 and state["healthy"].get("cage", True):
        return "cage"
    for b in ("provider-a", "provider-b"):
        if state["healthy"].get(b, True):
            return b
    return "cage"


def percentile(values, q: float) -> float:
    """Nearest-rank percentile; q in 0..100."""
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, min(len(s) - 1, math.ceil(q / 100.0 * len(s)) - 1))
    return s[k]


def run(minutes: int, start: int = 540, seed: int = 7, faults=(), router=None, traffic: float = 1.0,
        prompt: str = "p8", canary=None, tenants=None, backends=None, thin: float = 1.0) -> Result:
    """Simulate `minutes` minutes from minute `start`. `canary` is (share, prompt) sent to a new prompt.
    A router may return "shed" to refuse a request with 429 at the gateway. With `thin` below 1, every
    arrival is routed and counted in the load, but only that share is kept and given an outcome, so long
    windows run faster with the same utilisation and the same ratios."""
    rng = random.Random(seed)
    noise = random.Random(seed + 104729)     # background errors draw from their own stream
    router = router or default_router
    tenants = tenants or TENANTS
    spec = {k: dict(v) for k, v in (backends or BACKENDS).items()}
    res = Result()
    prev = {"util": defaultdict(float), "err": defaultdict(float), "healthy": {}}
    n = 0
    for minute in range(start, start + minutes):
        live = [f for f in faults if f.active(minute)]
        for f in faults:
            if f.start == minute:
                res.logs.append(f"{clock(minute)} level=WARN event=fault_start kind={f.kind} target={f.target}")
            if f.end == minute:
                res.logs.append(f"{clock(minute)} level=INFO event=fault_end kind={f.kind} target={f.target}")
        caps = {b: s["streams"] for b, s in spec.items()}
        for f in live:
            if f.kind == "gpu_loss":
                caps["cage"] = max(1, int(caps["cage"] * (1 - f.factor)))
        # 1. Arrivals, routed with last minute's view of the backends.
        batch = []
        load = defaultdict(float)
        count = defaultdict(int)
        surge = 1.0
        for f in live:
            if f.kind == "surge":
                surge *= f.factor
        for tenant, t in tenants.items():
            for _ in range(poisson(rng, t["peak"] * diurnal(minute) * traffic * surge)):
                keep = thin >= 1.0 or rng.random() < thin
                n += 1
                r = Request(minute, tenant, t["priority"], f"t{seed}-{n:07d}", prompt=prompt)
                if canary and rng.random() < canary[0]:
                    r.prompt = canary[1]
                state = {"minute": minute, "util": prev["util"], "err": prev["err"], "healthy": prev["healthy"],
                         "ttft": prev.get("ttft", {}),
                         "cache_hit": rng.random() < CACHE_HIT, "faults": live}
                r.backend = router(r, state)
                # 2. Load per backend this minute sets queueing delay and overflow; every arrival counts.
                if r.backend != "shed":
                    s = spec[r.backend]
                    load[r.backend] += (s["ttft"] / 1000.0 + OUT_TOKENS / s["tps"]) / 60.0
                    count[r.backend] += 1
                if keep:
                    batch.append(r)
        util = {b: load[b] / caps[b] for b in load}
        # 3. Outcomes.
        for r in batch:
            if r.backend == "shed":
                r.status, r.correct = 429, False
                continue
            s = spec[r.backend]
            ttft, tps, q, out = s["ttft"], s["tps"], s["quality"], OUT_TOKENS
            u = util[r.backend]
            ttft *= 1.0 / max(0.05, 1.0 - min(u, 0.95))
            for f in live:
                hit = f.target in ("", r.backend)
                if f.kind == "outage" and hit:
                    r.status = 503
                elif f.kind == "slow" and hit:
                    ttft *= f.factor
                    tps /= f.factor
                elif f.kind == "slow_tokens" and hit:
                    tps /= f.factor
                elif f.kind == "cold_start" and f.target == r.backend:
                    ttft += f.factor
                elif f.kind == "stale_index" and r.backend != "cache":
                    q *= f.factor
                elif f.kind == "bad_prompt" and r.prompt == f.target:
                    q *= f.factor
                elif f.kind == "cost_spike":
                    out = int(out * f.factor)
                elif f.kind == "prompt_cost" and r.prompt == f.target:
                    out = int(out * f.factor)
                elif f.kind == "slow_retrieval" and r.backend != "cache":
                    r.retrieve_ms += f.factor
                    ttft += f.factor
                elif f.kind == "retriever_down" and r.backend != "cache":
                    q *= f.factor
                elif f.kind == "rate_limit" and f.target == r.backend:
                    if count[r.backend] > f.factor and rng.random() > f.factor / count[r.backend]:
                        r.status = 429
            if s["rpm"] and count[r.backend] > s["rpm"] and rng.random() > s["rpm"] / count[r.backend]:
                r.status = 429
            if r.status == 200 and u > 1.0 and rng.random() > 1.0 / u:
                r.status = 504
            r.out_tokens = max(20, int(rng.gauss(out, out * 0.25)))
            r.ttft_ms = ttft * rng.uniform(0.8, 1.25)
            r.tps = tps * rng.uniform(0.85, 1.15)
            if r.status == 200 and r.total_ms > TIMEOUT_MS:
                r.status = 504
            if r.status != 200:
                r.correct, r.out_tokens = False, 0
                r.ttft_ms = min(r.ttft_ms, TIMEOUT_MS)
            else:
                r.correct = rng.random() < q
            r.cost = s["cost"] * (r.out_tokens / OUT_TOKENS if r.status == 200 else 0.0)
            if r.status == 200 and rng.random() < JUDGE_SAMPLE:
                r.judged = True
                agree = rng.random() < JUDGE_AGREES
                r.judge_says_correct = r.correct if agree else not r.correct
            if r.status == 200 and noise.random() < s.get("err", 0.0):
                r.status, r.correct, r.judged, r.out_tokens, r.cost = 500, False, False, 0, 0.0
            if r.status != 200:
                res.logs.append(f"{clock(minute)} level=ERROR backend={r.backend} status={r.status} "
                                f"tenant={r.tenant} trace={r.trace_id}")
            if rng.random() < TRACE_SAMPLE:
                res.traces.append(trace_of(r))
        res.requests.extend(batch)
        res.minutes[minute] = metrics_of(batch, util)
        errs = defaultdict(int)
        tot = defaultdict(int)
        for r in batch:
            tot[r.backend] += 1
            errs[r.backend] += r.status >= 500 or r.status == 429
        firsts = defaultdict(list)
        for r in batch:
            if r.ok:
                firsts[r.backend].append(r.ttft_ms)
        prev = {"util": defaultdict(float, util),
                "err": defaultdict(float, {b: errs[b] / tot[b] for b in tot}),
                "healthy": {b: not (tot[b] >= 3 and errs[b] / tot[b] > 0.5) for b in tot},
                "ttft": {b: percentile(v, 50) for b, v in firsts.items()}}
    return res


def trace_of(r: Request) -> dict:
    """A sampled trace: one span per stage, durations in ms."""
    spans = [("gateway", 4.0)]
    if r.backend == "cache":
        spans.append(("cache.lookup", r.ttft_ms))
    else:
        spans += [("cache.lookup", 6.0), ("retrieve", r.retrieve_ms),
                  (f"generate:{r.backend}", max(1.0, r.ttft_ms - r.retrieve_ms))]
        if r.ok:
            spans.append(("stream", r.total_ms - r.ttft_ms))
    return {"trace": r.trace_id, "minute": r.minute, "tenant": r.tenant, "status": r.status,
            "tokens": r.out_tokens, "ttft_ms": round(r.ttft_ms, 1), "spans": spans}


def metrics_of(batch, util) -> dict:
    """The per-minute series a metrics system would scrape."""
    served = [r for r in batch if r.ok]
    judged = [r for r in served if r.judged]
    by_status = defaultdict(int)
    for r in batch:
        by_status[r.status] += 1
    return {
        "requests": len(batch),
        "ok": len(served),
        "status": dict(by_status),
        "ttft_p50": percentile([r.ttft_ms for r in served], 50),
        "ttft_p95": percentile([r.ttft_ms for r in served], 95),
        "tps_p50": percentile([r.tps for r in served], 50),
        "judged": len(judged),
        "judged_good": sum(r.judge_says_correct for r in judged),
        "correct": sum(r.correct for r in served),
        "cost": round(sum(r.cost for r in batch), 2),
        "util": {b: round(u, 3) for b, u in util.items()},
        "backends": {b: sum(1 for r in batch if r.backend == b) for b in set(r.backend for r in batch)},
    }
