"""Chapter 13: the week before Eid. Traffic triples at noon, both providers hold PolicyDesk to a small share,
and the remediation agent, acting alone at level 2, reads a surge as a stuck cage. Replay what it did, what
the kill switch stopped, and what the incident team's plan delivered instead.

Run: python3 labs/ch13/incident.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402
from ch06 import degrade  # noqa: E402
from ch10 import rca  # noqa: E402

F = sim.Fault
START, SURGE, END = 11 * 60 + 30, 12 * 60, 14 * 60      # Meghdut's Eid notice goes out at 12:00
STUCK = SURGE + 20                                      # the cage's request scheduler wedges under the load at 12:20
LIMIT_A, LIMIT_B = 40, 30                              # what each busy provider accepts from us, a minute
CHECK = 5                                               # the agent looks again every five minutes


def faults():
    return [F("surge", SURGE, END, factor=3.0), F("outage", STUCK, END, target="cage"),
            F("rate_limit", START, END, target="provider-a", factor=LIMIT_A),
            F("rate_limit", START, END, target="provider-b", factor=LIMIT_B)]


class Responder:
    """The serving router as changed by actions: (minute, action) pairs taken by the agent or by people."""

    def __init__(self, actions=(), kill_at=None, plan_at=None):
        self.base, self.actions, self.kill_at, self.plan_at = providers.ByErrors(), sorted(actions), kill_at, plan_at
        self.plan = degrade.PLANS["degrade, then shed"]()

    def __call__(self, req, state):
        m = state["minute"]
        if self.plan_at is not None and m >= self.plan_at:
            return self.plan(req, state)
        choice = self.base(req, state)
        frozen = self.kill_at is not None and m >= self.kill_at       # the kill switch undoes what can be undone
        routed = not frozen and any(a == "route away from provider-a" and t <= m for t, a in self.actions)
        return "provider-b" if routed and choice == "provider-a" else choice


def faults_with(actions) -> list:
    out = list(faults())
    for t, a in actions:
        if a == "restart serving pods":                  # unsticks the cage, reloads every GPU's weights
            out = [F(f.kind, f.start, min(f.end, t), f.target, f.factor) if f.kind == "outage" and f.target == "cage"
                   else f for f in out]
            out += [F("gpu_loss", t, t + 6, factor=0.95), F("cold_start", t + 6, t + 16, target="cage", factor=4000)]
        if a == "restart the scheduler":                 # the wedged process only; the weights stay on the GPUs
            out = [F(f.kind, f.start, min(f.end, t + 1), f.target, f.factor) if f.kind == "outage" and f.target == "cage"
                   else f for f in out]
    return out


@functools.lru_cache(maxsize=None)
def replay(actions: tuple = (), kill_at=None, plan_at=None, seed: int = 7):
    return sim.run(END - START, start=START, seed=seed, faults=faults_with(actions),
                   router=Responder(actions, kill_at, plan_at))


def guardrail_as_built(result, at: int, span: int = 3) -> bool:
    """The restart guardrail as it was in May: the cage's own requests failing while the providers' are not,
    where a provider 'failing' meant 5xx. A 429 is the provider saying no, and it was not counted."""
    rs = [r for r in result.requests if at <= r.minute < at + span]
    cage = [r for r in rs if r.backend == "cage"]
    prov = [r for r in rs if r.backend.startswith("provider")]
    return (sum(not r.ok for r in cage) / max(1, len(cage)) > 0.2
            and sum(r.status >= 500 for r in prov) / max(1, len(prov)) < 0.1)


def guardrail_counting_refusals(result, at: int, span: int = 3) -> bool:
    """The obvious fix, counting a 429 as a provider failure: Chapter 10's own test."""
    return rca.cage_failing(result, at, span)


def provider_a_failing(result, at: int, span: int = 3) -> bool:
    rs = [r for r in result.requests if at - span <= r.minute < at and r.backend == "provider-a"]
    return len(rs) >= 5 and sum(not r.ok for r in rs) / len(rs) > 0.5


@functools.lru_cache(maxsize=None)
def agent(kill_at=None, seed: int = 7) -> tuple:
    """The April runbook at level 2, run as it ran: every five minutes from the surge, diagnose the last three
    minutes and take any action the ladder allows. A restart passes the guardrail when the cage's own
    requests fail while the providers' do not. The kill switch stops it taking any more."""
    actions = []
    for m in range(SURGE + CHECK, END, CHECK):
        if kill_at is not None and m >= kill_at:
            break
        res = replay(tuple(actions), seed=seed)
        if guardrail_as_built(res, m - 3):
            actions.append((m, "restart serving pods"))
        elif provider_a_failing(res, m) and all(a != "route away from provider-a" for _, a in actions):
            actions.append((m, "route away from provider-a"))
    return tuple(actions)


KILL = SURGE + 38          # Jasim freezes the agent at 12:38
PLAN = SURGE + 44          # busy mode and shedding, the plan rehearsed in February, from 12:44


def outcome(result, start: int = SURGE, end: int = END) -> dict:
    rs = [r for r in result.requests if start <= r.minute < end]
    ok = [r for r in rs if r.ok]
    by = {}
    for cls in ("staff", "standard"):
        c = [r for r in rs if r.priority == cls]
        by[cls] = round(100 * sum(r.ok for r in c) / max(1, len(c)), 1)
    return {"requests": len(rs), "answered %": round(100 * len(ok) / len(rs), 1),
            "staff answered %": by["staff"], "standard answered %": by["standard"],
            "refused early": sum(r.backend == "shed" for r in rs),
            "goodput":
            sum(r.ok and r.correct and r.ttft_ms <= 2000 for r in rs),
            "bad": rca.bad(result, start, end)}


def runs(seed: int = 7) -> dict:
    loose, frozen = agent(seed=seed), agent(KILL, seed)
    restart_only = tuple(x for x in frozen if x[1] == "restart serving pods")
    bounded = ((STUCK + 5, "restart the scheduler"),)
    return {
        "nobody acts": replay((), seed=seed),
        "agent alone, never frozen": replay(loose, seed=seed),
        "agent's restart only": replay(restart_only, seed=seed),
        "agent frozen at 12:38": replay(frozen, KILL, seed=seed),
        "frozen, then the plan at 12:44": replay(frozen, KILL, PLAN, seed),
        "scheduler restarted, no plan": replay(bounded, seed=seed),
        "scheduler, plan at 12:10": replay(bounded, None, SURGE + 10, seed),
    }


def restart_window(seed: int = 7) -> dict:
    """The sixteen minutes after the agent's restart: every serving pod against only the wedged scheduler."""
    at = next(t for t, a in agent(KILL, seed) if a == "restart serving pods")
    every = replay(((at, "restart serving pods"),), seed=seed)
    one = replay(((at, "restart the scheduler"),), seed=seed)
    return {"from": sim.clock(at)[3:], "every pod": outcome(every, at, at + 16)["answered %"],
            "the scheduler": outcome(one, at, at + 16)["answered %"]}


if __name__ == "__main__":
    print("agent's actions, never frozen:", [(sim.clock(t)[3:], a) for t, a in agent()])
    print("agent's actions, frozen at 12:38:", [(sim.clock(t)[3:], a) for t, a in agent(KILL)])
    first = next(t for t, a in agent() if a == "restart serving pods")
    print("guardrail counting refusals would restart at", sim.clock(first)[3:], ":",
          guardrail_counting_refusals(replay(), first - 3))
    print("the sixteen minutes after the restart, answered %:", restart_window())
    for name, res in runs().items():
        print(f"{name:<32}", outcome(res))
