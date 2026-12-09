"""Chapter 0 on real tools: time in system against utilisation, on a real model server.

Open-loop Poisson arrivals at a share of the server's measured capacity (the server handles one request at a
time), each level for a fixed span. Measured mean time in system is compared with the two textbook queues:
M/M/1 (random service times, Chapter 0's formula) and M/D/1 (constant service times).

Each request carries a different number so that no prompt cache answers it, and capacity comes from a warmed
median. Run it on an otherwise idle machine: other work on the same CPU or GPU changes the service time mid-run.

    python3 labs/real/run_knee.py      # needs Book 1's compose stack; writes labs/real/measured_knee.json
"""

from __future__ import annotations

import json
import os
import random
import statistics
import threading
import time
import urllib.request
from pathlib import Path

URL = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = os.environ.get("POLICYDESK_CHAT_MODEL", "qwen2.5:3b")
OUT = Path(__file__).with_name("measured_knee.json")
LEVELS, SPAN = (0.5, 0.7, 0.8, 0.9), 90


def call(n: int = 0) -> float:
    body = {"model": MODEL, "prompt": f"Request {n}. Reply with OK.", "stream": False, "keep_alive": "10m",
            "options": {"num_predict": 1, "temperature": 0}}
    req = urllib.request.Request(f"{URL}/api/generate", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=300) as resp:
        resp.read()
    return time.monotonic() - t0


def level(rate: float, seed: int) -> list[float]:
    rng, out, lock, threads = random.Random(seed), [], threading.Lock(), []
    start, due = time.monotonic(), 0.0
    while due < SPAN:
        due += rng.expovariate(rate)
        time.sleep(max(0.0, start + due - time.monotonic()))

        def one(d: float = due, n: int = len(threads)) -> None:
            call(seed * 10_000 + n)
            with lock:
                out.append(time.monotonic() - (start + d))

        th = threading.Thread(target=one)
        th.start()
        threads.append(th)
    for th in threads:
        th.join()
    return out


def main() -> dict:
    for n in range(3):
        call(-1 - n)                                    # load the model; these are not timed
    samples = [call(-100 - n) for n in range(20)]
    s, cv = statistics.median(samples), statistics.pstdev(samples) / statistics.mean(samples)
    rows = []
    for i, u in enumerate(LEVELS):
        times = level(u / s, seed=80 + i)
        rows.append({"utilisation": u, "requests": len(times), "measured_mean_s": round(statistics.mean(times), 2),
                     "measured_p95_s": round(sorted(times)[int(0.95 * (len(times) - 1))], 2),
                     "mm1_mean_s": round(s / (1 - u), 2), "md1_mean_s": round(s + u * s / (2 * (1 - u)), 2)})
        print(json.dumps(rows[-1]), flush=True)
        time.sleep(5)                                   # let the queue drain between levels
    result = {"model": MODEL, "service_mean_s": round(s, 3), "service_cv": round(cv, 3), "span_s": SPAN, "levels": rows}
    OUT.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
