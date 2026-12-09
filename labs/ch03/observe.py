"""Chapter 3: metrics with bounded cardinality, traces with generative-AI attributes, private prompt logs,
cost telemetry, and one view that says whether PolicyDesk is good, fast, and affordable.

Run: python3 labs/ch03/observe.py
"""
import hashlib
import hmac
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

# --- Metrics and cardinality -------------------------------------------------------------------------

LABEL_VALUES = {
    "tenant": 3, "backend": 5, "status": 5, "model": 2, "prompt": 3, "le": 10,
    "branch": 2400, "user": 18000, "question": 1_000_000,
}


def series_count(labels) -> int:
    """Time series one histogram metric creates: the product of its labels' distinct values."""
    n = 1
    for label in labels:
        n *= LABEL_VALUES[label]
    return n


def cardinality_report() -> dict:
    designs = {
        "tenant, backend, status, le": ["tenant", "backend", "status", "le"],
        "plus model and prompt": ["tenant", "backend", "status", "model", "prompt", "le"],
        "plus branch": ["tenant", "backend", "status", "model", "prompt", "branch", "le"],
        "plus user": ["tenant", "backend", "status", "model", "prompt", "user", "le"],
    }
    return {k: series_count(v) for k, v in designs.items()}


BOUNDS = [250, 500, 1000, 1500, 2000, 2500, 4000, 8000, 15000, 30000]   # ms; dense around the 2 s objective


def ttft_histograms(result) -> dict:
    """Cumulative TTFT histograms by (tenant, backend), as a metrics system would store them."""
    h = defaultdict(lambda: [0] * len(BOUNDS))
    for r in result.requests:
        if not r.ok:
            continue
        for i, b in enumerate(BOUNDS):
            if r.ttft_ms <= b:
                h[(r.tenant, r.backend)][i] += 1
    return dict(h)


def share_under(hists, threshold: int, key=None) -> float:
    """Share of requests under a bucket bound, across all series or one; exact when the bound is a bucket."""
    i = BOUNDS.index(threshold)
    series = [v for k, v in hists.items() if key is None or key(k)]
    return round(sum(v[i] for v in series) / sum(v[-1] for v in series), 4)


# --- Traces ---------------------------------------------------------------------------------------------

PROMPT_TOKENS = 1400   # instructions, retrieved passages, and the question


def otel_spans(trace: dict, model: str = "open-8b-policydesk@v7") -> list:
    """A sampled trace as spans with generative-AI attribute names (the convention's version is pinned in
    VERSIONS.md). Durations are milliseconds; parents are by index."""
    spans = []
    for i, (name, ms) in enumerate(trace["spans"]):
        s = {"name": name, "parent": None if i == 0 else (len(spans) - 1 if name == "stream" else 0),
             "duration_ms": round(ms, 1),
             "attributes": {"policydesk.tenant": trace["tenant"]}}
        if name.startswith("generate:"):
            backend = name.split(":", 1)[1]
            s["name"] = "chat"
            s["attributes"].update({
                "gen_ai.operation.name": "chat",
                "gen_ai.request.model": model if backend == "cage" else backend + "/model",
                "gen_ai.usage.input_tokens": PROMPT_TOKENS,
                "gen_ai.usage.output_tokens": trace["tokens"],
                "policydesk.backend": backend,
                "http.response.status_code": trace["status"],
            })
        spans.append(s)
    return spans


def slowest_stage(traces) -> dict:
    """Which stage before the first token took the most time, across traces whose first token was late."""
    totals = defaultdict(float)
    for t in traces:
        if t["status"] == 200 and t["ttft_ms"] > 2000:
            for name, ms in t["spans"]:
                if name != "stream":
                    totals[name.split(":")[0]] += ms
    total = sum(totals.values()) or 1
    return {k: round(v / total, 3) for k, v in sorted(totals.items(), key=lambda kv: -kv[1])}


# --- Prompt and response logs under privacy rules --------------------------------------------------------

PATTERNS = [                                      # matched after Bangla digits are mapped to Latin
    ("PHONE", re.compile(r"(?:\+?88)?01[3-9]\d{8}\b")),
    ("ACCOUNT", re.compile(r"\b\d{13,16}\b")),
    ("NID", re.compile(r"\b(?:\d{10}|\d{17})\b")),
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")),
]
BN_TO_LATIN = {0x09E6 + d: ord("0") + d for d in range(10)}    # Bangla digits zero to nine


def redact(text: str) -> str:
    """Replace personal identifiers with their kind. Patterns are matched on a copy with Bangla digits
    turned into Latin ones (one character for one, so positions agree), and the spans are cut from the
    original, which keeps every other Bangla digit as the user wrote it."""
    latin = text.translate(BN_TO_LATIN)
    spans = []
    for kind, pat in PATTERNS:
        for m in pat.finditer(latin):
            if not any(a < m.end() and m.start() < b for a, b, _ in spans):
                spans.append((m.start(), m.end(), kind))
    out = text
    for a, b, kind in sorted(spans, reverse=True):
        out = out[:a] + f"[{kind}]" + out[b:]
    return out


def pseudonym(user_id: str, key: bytes) -> str:
    """A keyed hash: stable for joining a user's requests, useless without the key. Rotate the key and the
    old pseudonyms can no longer be linked to new ones."""
    return hmac.new(key, user_id.encode(), hashlib.sha256).hexdigest()[:16]


def keep_text(r, rng_value: float, rate: float = 0.01) -> bool:
    """Keep the full (redacted) prompt and answer for a small sample, and for every answer the judge
    scored as wrong, so that bad answers can always be read."""
    return rng_value < rate or (r.judged and not r.judge_says_correct)


def log_volume(result, rate: float = 0.01) -> dict:
    import random
    rng = random.Random(1)
    kept = [r for r in result.requests if r.ok and keep_text(r, rng.random(), rate)]
    wrong = [r for r in result.requests if r.judged and not r.judge_says_correct]
    return {"requests": len(result.requests), "texts_kept": len(kept),
            "share_kept": round(len(kept) / len(result.requests), 4),
            "judged_wrong_all_kept": all(r in kept for r in wrong)}


# --- Cost beside latency, and one view ---------------------------------------------------------------------

def view(result, start: int, end: int, slo_ttft: float = 0.95, floor: float = 0.80, cost_cap: float = 0.20) -> dict:
    """Is it good, fast, and affordable, over minutes [start, end)? One row, then the diagnostic split by
    backend that says why."""
    reqs = [r for r in result.requests if start <= r.minute < end]
    ok = [r for r in reqs if r.ok]
    judged = [r for r in ok if r.judged]
    good = sum(r.judge_says_correct for r in judged) / max(1, len(judged))
    fast = sum(r.ttft_ms <= 2000 for r in ok) / max(1, len(ok))
    cost = sum(r.cost for r in reqs) / max(1, len(reqs))
    avail = len(ok) / max(1, len(reqs))
    by_backend = defaultdict(lambda: [0, 0.0])
    for r in reqs:
        by_backend[r.backend][0] += 1
        by_backend[r.backend][1] += r.cost
    return {
        "available": (round(avail, 4), avail >= 0.995),
        "good": (round(good, 3), good >= floor),
        "fast": (round(fast, 4), fast >= slo_ttft),
        "affordable": (round(cost, 3), cost <= cost_cap),
        "why": {b: {"share": round(n / len(reqs), 3), "cost_share": round(c / max(1e-9, cost * len(reqs)), 3)}
                for b, (n, c) in sorted(by_backend.items())},
    }


def render(v: dict) -> str:
    mark = {True: "ok ", False: "BAD"}
    head = "  ".join(f"{k}:{mark[v[k][1]]} {v[k][0]}" for k in ("available", "good", "fast", "affordable"))
    why = ", ".join(f"{b} {x['share']:.0%} of traffic / {x['cost_share']:.0%} of cost" for b, x in v["why"].items())
    return head + "\n  why: " + why


if __name__ == "__main__":
    print("series per histogram metric:", cardinality_report())
    calm = sim.run(240, start=660, seed=7)
    h = ttft_histograms(calm)
    print("series stored:", len(h), "share under 2 s:", share_under(h, 2000),
          "meghdut only:", share_under(h, 2000, key=lambda k: k[0] == "meghdut"))
    print("one trace as spans:")
    for s in otel_spans(calm.traces[3]):
        print("  ", s)
    slow = sim.run(120, start=720, seed=7, faults=[sim.Fault("slow_retrieval", 720, 840, factor=1800)])
    print("first token under 2 s with slow retrieval:", share_under(ttft_histograms(slow), 2000))
    print("where slow requests spent their time:", slowest_stage(slow.traces))
    msg = "Customer 01712345678, account 1234567890123, asks about card fee"
    msg_bn = "\u0997\u09cd\u09b0\u09be\u09b9\u0995 " + "".join(chr(0x09E6 + int(d)) for d in "01712345678")
    print("redacted:", redact(msg))
    print("redacted Bangla digits:", redact(msg_bn).encode("unicode_escape").decode())
    print("pseudonym:", pseudonym("branch-0412/staff-17", b"rotate-me-monthly"))
    print("logs:", log_volume(calm))
    gpu = sim.run(180, start=660, seed=7, faults=[sim.Fault("gpu_loss", 720, 780, factor=0.6)])
    print("healthy hour:\n ", render(view(gpu, 660, 720)))
    print("GPU lost:\n ", render(view(gpu, 720, 780)))
