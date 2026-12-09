"""Chapter 12: postmortem drafts. From the record of the rack-A incident (its channel, the kept timeline, the
agent's actions, and the measured impact), draft a postmortem in seconds; then check any draft three ways:
every number traces to the data, no sentence blames a person, every action item has an owner.

Run: python3 labs/ch12/postmortem.py
"""
import functools
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402
from ch10 import rca  # noqa: E402
from ch11 import chatops  # noqa: E402

PAGE, CLOSE = 12 * 60, 13 * 60 + 50                 # the rack-A incident: paged 12:00, closed 13:50
FAULTS = [sim.Fault("gpu_loss", 11 * 60 + 35, PAGE + 44, factor=0.8),     # two nodes, until the spare at 12:44
          sim.Fault("outage", 11 * 60 + 46, PAGE + 50, target="provider-a")]  # provider-a's own bad afternoon
RUN_START = 10 * 60 + 30


@functools.lru_cache(maxsize=None)
def record(seed: int = 7):
    """The incident as it happened: busy mode from 12:02, as the agent's audit log says."""
    return sim.run(CLOSE - RUN_START + 30, start=RUN_START, seed=seed, faults=FAULTS,
                   router=rca.Remediated("busy mode", PAGE + 2))


@functools.lru_cache(maxsize=None)
def without_busy_mode(seed: int = 7):
    return sim.run(CLOSE - RUN_START + 30, start=RUN_START, seed=seed, faults=FAULTS, router=rca.c9.router())


def impact_start(seed: int = 7) -> int:
    """The first minute from which more than 2% of the next five minutes' requests failed: when users began
    to feel it, read from the record, not from the page."""
    res = record(seed)
    for m in range(RUN_START, CLOSE):
        rs = [r for r in res.requests if m <= r.minute < m + 5]
        if rs and sum(not r.ok for r in rs) / len(rs) > 0.02:
            return m
    return PAGE


def impact(seed: int = 7) -> dict:
    """The numbers a postmortem may state, each computed from the record."""
    res, alt, start = record(seed), without_busy_mode(seed), impact_start(seed)
    reqs = [r for r in res.requests if start <= r.minute < CLOSE]
    ok = [r for r in reqs if r.ok]
    failed = len(reqs) - len(ok)
    return {
        "from": sim.clock(start)[3:],
        "minutes": CLOSE - start,
        "requests": len(reqs),
        "failed": failed,
        "available %": round(100 * len(ok) / len(reqs), 2),
        "fast %": round(100 * sum(r.ttft_ms <= 2000 for r in ok) / len(ok), 1),
        "budget %": round(100 * failed / (0.005 * providers.month_requests()), 1),
        "bad without busy mode": rca.bad(alt, start, CLOSE),
        "bad with busy mode": rca.bad(res, start, CLOSE),
    }


def draft(seed: int = 7) -> str:
    """A draft built only from the record: computed numbers, quoted timeline lines, owners from the channel."""
    i = impact(seed)
    k = chatops.keep_timeline(chatops.CHANNEL)
    lines = [
        "# Postmortem draft: two GPU nodes lost in rack A",
        "## Summary",
        f"For {i['minutes']} minutes from {i['from']}, PolicyDesk answered {i['available %']}% of {i['requests']} requests; "
        f"{i['failed']} failed, spending {i['budget %']}% of the month's availability budget.",
        "## Impact",
        f"- First tokens within two seconds: {i['fast %']}% of answered requests.",
        f"- Requests users felt as bad: {i['bad with busy mode']}; the same hour without busy mode: "
        f"{i['bad without busy mode']}.",
        "## Timeline",
        *[f"- {x}" for x in sorted(k["timeline"] + k["decisions"] + k["donts"] + k["status"] + k["next"])],
        "## What happened (from the record)",
        *[f"- {x}" for x in k["facts"]],
        f"- Requests began failing at {i['from']}; the page arrived at 12:00 and busy mode at 12:02.",
        "## What helped",
        "- Busy mode at 12:02 (agent, level 2).",
        "- The spare GPU server in the pool at 12:44.",
        "## Action items",
        "- Replace the fans on both rack A nodes; owner: imran (vendor ticket opened 12:58).",
        "- Test the restart guardrail with a provider that refuses rather than fails; owner: nabila.",
        "- Confirm with Meghdut when the held batch ran; owner: sadia.",
    ]
    return "\n".join(lines)


NAIVE = """# Postmortem
## Summary
Provider-a went down at noon and took PolicyDesk with it for about 30 minutes, affecting all tenants.
## Root cause
The root cause was the provider-a outage. Imran failed to restart the serving pods promptly, which made the outage longer.
## Impact
Roughly 2,000 requests failed and availability dropped to 90%.
## Action items
- Move off provider-a.
- Make sure on-call engineers restart pods faster.
"""

BLAME = r"\b(failed to|should have|forgot|careless|mistake by|didn't bother)\b"
PEOPLE = r"\b(imran|nabila|jasim|sadia|kolin)\b"


TIME = r"\b\d{1,2}:\d{2}\b"


def allowed_numbers(seed: int = 7) -> set:
    """Numbers a draft may state: those computed from the record, and those people wrote in the channel."""
    nums = {str(v) for v in impact(seed).values()}
    for _, _, m in chatops.CHANNEL:
        nums.update(re.findall(r"\d+(?:\.\d+)?", re.sub(TIME, "", m)))
    return nums


def check(text: str, seed: int = 7) -> dict:
    """Numbers not traceable to the record, sentences that blame a person, and action items without an owner."""
    allowed = allowed_numbers(seed)
    body = [re.sub(TIME, "", ln) for ln in text.splitlines() if not ln.startswith("#")]
    stray = sorted({n.replace(",", "") for ln in body for n in re.findall(r"\d[\d,]*(?:\.\d+)?", ln)
                    if n.replace(",", "") not in allowed})
    blame = [ln.strip() for ln in body if re.search(BLAME, ln, re.I) and re.search(PEOPLE, ln, re.I)]
    actions, in_actions = [], False
    for ln in text.splitlines():
        if ln.startswith("## "):
            in_actions = ln.lower().startswith("## action")
        elif in_actions and ln.startswith("- "):
            actions.append(ln)
    unowned = [a for a in actions if "owner:" not in a]
    return {"untraceable numbers": stray, "blame": blame, "actions": len(actions), "unowned actions": unowned}


def timed_draft(seed: int = 7):
    t0 = time.perf_counter()
    text = draft(seed)
    return text, time.perf_counter() - t0


if __name__ == "__main__":
    print("impact:", impact())
    text, secs = timed_draft()
    print(f"draft written in {secs:.1f} s")
    print("checks on the draft:", check(text))
    print("checks on a free-written postmortem:", check(NAIVE))
    print()
    print(text)
