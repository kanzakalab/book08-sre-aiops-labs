"""Chapter 10: a root-cause and remediation agent on a ladder of autonomy. It takes Chapter 9's ranked
cause, finds the runbook entry, and acts or proposes; every action is simulated for real, so a remediation
can help, do nothing, or make things worse.

Run: python3 labs/ch10/rca.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402
from ch09 import correlate as c9  # noqa: E402

START, MINUTES, ONSET, END = c9.START, c9.MINUTES, c9.ONSET, c9.ONSET + c9.DURATION
F = sim.Fault

# Ten incidents: faults, change-log entries, the cause a person would name, and the remedy that fixes it.
INCIDENTS = {
    "slow retrieval": ([F("slow_retrieval", ONSET, END, factor=1800)], [], "retrieval", "restart retrieval"),
    "bad prompt release": ([F("bad_prompt", ONSET, END, "p8", 0.7)], [(ONSET - 2, "prompt p8 deployed")],
                           "prompt release", "roll back change"),
    "stale index": ([F("stale_index", ONSET, END, factor=0.55)], [], "index content", "rebuild index"),
    "stuck model server": ([F("outage", ONSET, END, target="cage")], [], "cage failing", "restart serving pods"),
    "provider-a slow, GPUs short": ([F("gpu_loss", ONSET, END, factor=0.6),
                                     F("slow", ONSET, END, target="provider-a", factor=3.0)], [],
                                    "provider", "route away from provider-a"),
    "GPUs lost": ([F("gpu_loss", ONSET, END, factor=0.6)], [], "cage capacity", "busy mode"),
    "traffic surge": ([F("surge", ONSET, END, factor=2.5)], [], "cage capacity", "busy mode"),
    "cold start after deploy": ([F("cold_start", ONSET, ONSET + 20, target="cage", factor=2500)],
                                [(ONSET - 1, "model server deployed")], "prompt release", "roll back change"),
    "retrieval slow, GPUs short": ([F("gpu_loss", ONSET, END, factor=0.6),
                                    F("slow_retrieval", ONSET, END, factor=1800)], [], "retrieval",
                                   "restart retrieval"),
    "provider-a down, GPUs short": ([F("gpu_loss", ONSET, END, factor=0.6),
                                     F("outage", ONSET, END, target="provider-a")], [], "provider",
                                    "route away from provider-a"),
}

# What each remedy does, how long it takes, and what is known about undoing it.
ACTIONS = {
    "restart retrieval": {"reversible": True, "blast": "retrieval only"},
    "roll back change": {"reversible": True, "blast": "the changed component"},
    "rebuild index": {"reversible": True, "blast": "answers for 20 minutes"},
    "route away from provider-a": {"reversible": True, "blast": "provider traffic"},
    "busy mode": {"reversible": True, "blast": "standard users' quality"},
    "restart serving pods": {"reversible": False, "blast": "every request the cage serves"},
}

# The September runbook: one remedy per cause, applied as soon as the cause is proposed.
RUNBOOK_V1 = {"retrieval": "restart retrieval", "prompt release": "roll back change",
              "index content": "rebuild index", "provider": "route away from provider-a",
              "cage capacity": "restart serving pods", "cage failing": "restart serving pods"}

# The April runbook: capacity is busy mode; a restart is kept for a cage that is itself failing, and is the
# one action the agent may take alone although it cannot be undone (EXCEPTIONS), because a stuck process is
# the likeliest reason when the cage fails while the providers are healthy.
RUNBOOK_V2 = dict(RUNBOOK_V1, **{"cage capacity": "busy mode"})
EXCEPTIONS = {"restart serving pods": "only when the cage's own requests are failing and provider errors are normal"}

# The autonomy ladder: what each level may do without a person.
LADDER = {
    0: "observe and propose",
    1: "act after a person approves",
    2: "act alone if reversible, verified, and inside its blast radius",
    3: "act alone",
}


class Remediated:
    """The base router, changed from `at` onward by a remedy that changes routing."""

    def __init__(self, action: str, at: int):
        self.base, self.action, self.at = c9.router(), action, at

    def __call__(self, req, state):
        if state["minute"] >= self.at and self.action == "busy mode":
            if not state["cache_hit"] and self.base.sent >= self.base.allow:
                return "small"
        choice = self.base(req, state)
        if state["minute"] >= self.at and self.action == "route away from provider-a" and choice == "provider-a":
            return "provider-b"
        return choice


def faults_after(faults, action: str, at: int) -> list:
    """The incident's faults as changed by a remedy taken at minute `at`."""
    out = []
    for f in faults:
        g = F(f.kind, f.start, f.end, f.target, f.factor)
        if action == "restart retrieval" and f.kind == "slow_retrieval":
            g.end = min(g.end, at + 3)
        if action == "roll back change" and f.kind in ("bad_prompt", "cost_spike", "cold_start"):
            g.end = min(g.end, at + 2)
        if action == "rebuild index" and f.kind == "stale_index":
            g.end = min(g.end, at + 20)
        if action == "restart serving pods" and f.kind == "outage" and f.target == "cage":
            g.end = min(g.end, at)
        out.append(g)
    if action == "restart serving pods":                # the weights are reloaded: nothing, then a cold start
        out += [F("gpu_loss", at, at + 6, factor=0.95), F("cold_start", at + 6, at + 16, target="cage", factor=4000)]
    return out


@functools.lru_cache(maxsize=None)
def run(incident: str, action: str = "", at: int = 0, seed: int = 7):
    faults = INCIDENTS[incident][0]
    if action:
        faults = faults_after(faults, action, at)
    router = Remediated(action, at) if action else c9.router()
    return sim.run(MINUTES, start=START, seed=seed, faults=faults, router=router)


def cost_per_question(result, start: int = ONSET, end: int = END) -> float:
    rs = [r for r in result.requests if start <= r.minute < end]
    return sum(r.cost for r in rs) / max(1, len(rs))


def bad(result, start: int = ONSET, end: int = END) -> int:
    """Requests users felt as bad: failed, first token over two seconds, or judged wrong."""
    return sum((not r.ok) or r.ttft_ms > 2000 or (r.judged and not r.judge_says_correct)
               for r in result.requests if start <= r.minute < end)


def cage_failing(result, at: int, span: int = 3) -> bool:
    """The guardrail's test: in the minutes after the first user-facing signal moved, are most of the cage's
    own requests failing while provider requests are not?"""
    rs = [r for r in result.requests if at <= r.minute < at + span]
    cage = [r for r in rs if r.backend == "cage"]
    prov = [r for r in rs if r.backend.startswith("provider")]
    cage_err = sum(not r.ok for r in cage) / max(1, len(cage))
    prov_err = sum(not r.ok for r in prov) / max(1, len(prov))
    return cage_err > 0.2 and prov_err < 0.1


def diagnose(incident: str, seed: int = 7) -> dict:
    base, noise = c9.baseline(seed)
    res = run(incident, seed=seed)
    moved = c9.onsets(c9.signals(res), base, noise)
    ranked = c9.propose(moved, INCIDENTS[incident][1])
    facing = [t for k, (t, _) in moved.items() if k in c9.USER_FACING]
    seen = min(facing) if facing else None
    cause = ranked[0][0] if ranked else "nothing"
    if seen is not None and cage_failing(res, seen):
        cause, ranked = "cage failing", [("cage failing", "the cage's own requests are failing; providers normal")]
    return {"cause": cause, "evidence": ranked[0][1] if ranked else "", "seen_at": seen}


def respond(incident: str, runbook: dict, level: int, seed: int = 7) -> dict:
    """Diagnose, choose the remedy, and act if the ladder allows; otherwise the remedy waits for a person,
    who acts fifteen minutes later."""
    d = diagnose(incident, seed)
    remedy = runbook.get(d["cause"])
    if d["seen_at"] is None or remedy is None:
        res = run(incident, seed=seed)
        return {**d, "remedy": None, "acted": "nothing to do", "bad": bad(res), "cost": cost_per_question(res)}
    a = ACTIONS[remedy]
    allowed = a["reversible"] or (runbook is RUNBOOK_V2 and remedy in EXCEPTIONS)
    alone = level >= 3 or (level == 2 and allowed)
    at = d["seen_at"] + (2 if alone else 15)
    res = run(incident, remedy, at, seed)
    return {**d, "remedy": remedy, "acted": "alone" if alone else "after approval", "at": at - ONSET,
            "bad": bad(res), "cost": cost_per_question(res)}


def scorecard(runbook: dict, level: int, seed: int = 7) -> dict:
    rows, right_cause, right_remedy, helped, harmed = [], 0, 0, 0, 0
    for name, (_, _, cause, remedy) in INCIDENTS.items():
        r = respond(name, runbook, level, seed)
        plain = run(name, seed=seed)
        none, none_cost = bad(plain), cost_per_question(plain)
        if r["bad"] > 1.1 * none:
            effect = "harmed"
        elif r["bad"] < 0.9 * none or r["cost"] < 0.9 * none_cost:
            effect = "helped"
        else:
            effect = "no change"
        right_cause += r["cause"] == cause
        right_remedy += r["remedy"] == remedy
        helped += effect == "helped"
        harmed += effect == "harmed"
        rows.append((name, r["cause"], r["remedy"], r["acted"], none, r["bad"], effect))
    return {"rows": rows, "right cause": right_cause, "right remedy": right_remedy, "helped": helped,
            "harmed": harmed}


def show(label: str, s: dict) -> str:
    out = [f"{label}: right cause {s['right cause']}/10, right remedy {s['right remedy']}/10, "
           f"helped {s['helped']}, harmed {s['harmed']}"]
    for name, cause, remedy, acted, none, b, effect in s["rows"]:
        out.append(f"  {name:<28} {cause:<15} {str(remedy):<21} bad {none:>4} -> {b:>4}  {effect}")
    return "\n".join(out)


if __name__ == "__main__":
    print(show("September runbook, level 3 (acts alone)", scorecard(RUNBOOK_V1, 3)))
    print(show("April runbook, level 2 (reversible actions alone)", scorecard(RUNBOOK_V2, 2)))
    one = scorecard(RUNBOOK_V2, 1)
    print("April runbook, level 1 (every action after approval): helped", one["helped"], "harmed", one["harmed"],
          "| bad requests in all ten:", sum(r[5] for r in one["rows"]), "against",
          sum(r[5] for r in scorecard(RUNBOOK_V2, 2)["rows"]), "at level 2")
