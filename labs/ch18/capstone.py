"""Chapter 18: PolicyDesk v8. A bounded responder that diagnoses, verifies the narrowest remedy in staging,
and acts alone only when the remedy is narrow and verified, otherwise opening a pull request for a person to
merge; and a provider-outage game day at the afternoon peak, judged against the month's objectives.

Run: python3 labs/ch18/capstone.py
"""
import functools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch05 import providers  # noqa: E402
from ch08 import chaos  # noqa: E402
from ch10 import rca  # noqa: E402
from ch13 import incident  # noqa: E402
from ch14 import registry  # noqa: E402

F = sim.Fault
ONSET, END = rca.ONSET, rca.END

# What each remedy is: may it be undone, and how much does it touch.
REMEDIES = {
    "restart retrieval": {"reversible": True, "narrow": True},
    "roll back change": {"reversible": True, "narrow": True},
    "rebuild index": {"reversible": True, "narrow": False},
    "route away from provider-a": {"reversible": True, "narrow": True},
    "busy mode": {"reversible": True, "narrow": False},
    "restart the scheduler": {"reversible": False, "narrow": True},
    "restart serving pods": {"reversible": False, "narrow": False},
}

# Staging cannot see the real fault; it replays the fault the diagnosis names.
CAUSE_MODEL = {
    "retrieval": [F("slow_retrieval", ONSET, END, factor=1800)],
    "prompt release": [F("bad_prompt", ONSET, END, "p8", 0.7)],
    "index content": [F("stale_index", ONSET, END, factor=0.55)],
    "provider": [F("gpu_loss", ONSET, END, factor=0.6), F("outage", ONSET, END, target="provider-a")],
    "cage capacity": [F("gpu_loss", ONSET, END, factor=0.6)],
    "cage failing": [F("outage", ONSET, END, target="cage")],
}


def apply(faults, remedy: str, at: int) -> list:
    """The faults as changed by a remedy: Chapter 10's remedies, plus the narrow restart of runbook v3."""
    if remedy == "restart the scheduler":
        return [F(f.kind, f.start, min(f.end, at + 1), f.target, f.factor)
                if f.kind == "outage" and f.target == "cage" else f for f in faults]
    return rca.faults_after(faults, remedy, at)


@functools.lru_cache(maxsize=None)
def _run(source: str, key: str, remedy: str, at: int, seed: int):
    """Replay an incident (source 'production', its real faults) or a diagnosed cause (source 'staging')."""
    faults = rca.INCIDENTS[key][0] if source == "production" else CAUSE_MODEL[key]
    fs = apply(list(faults), remedy, at) if remedy else list(faults)
    router = rca.Remediated(remedy, at) if remedy else rca.c9.router()
    return sim.run(rca.MINUTES, start=rca.START, seed=seed, faults=fs, router=router)


def staging(cause: str, remedy: str, at: int, seed: int = 7) -> dict:
    """Replay the diagnosed cause with and without the remedy, on another seed than production's."""
    a, b = _run("staging", cause, "", 0, seed + 1000), _run("staging", cause, remedy, at, seed + 1000)
    without, with_ = rca.bad(a), rca.bad(b)
    cheaper = rca.cost_per_question(b) < 0.9 * rca.cost_per_question(a)
    return {"without": without, "with": with_,
            "verified": with_ < 0.9 * without or (with_ <= 1.1 * without and cheaper)}


def respond(name: str, seed: int = 7) -> dict:
    """Diagnose; take runbook v3's remedy; verify it in staging; act alone only if it is narrow and verified,
    otherwise open a pull request a person merges, fifteen minutes later."""
    d = rca.diagnose(name, seed)
    plain = rca.bad(_run("production", name, "", 0, seed))
    remedy = registry.RUNBOOK_V3.get(d["cause"])
    if d["seen_at"] is None or remedy is None:
        return {"cause": d["cause"], "remedy": None, "how": "nothing to do", "bad": plain, "none": plain}
    st = staging(d["cause"], remedy, d["seen_at"] + 2, seed)
    if not st["verified"]:
        return {"cause": d["cause"], "remedy": remedy, "how": "pull request: not verified", "bad": plain,
                "none": plain, "staging": st}
    alone = REMEDIES[remedy]["narrow"]
    at = d["seen_at"] + (2 if alone else 15)
    res = _run("production", name, remedy, at, seed)
    cheaper = rca.cost_per_question(res) < 0.9 * rca.cost_per_question(_run("production", name, "", 0, seed))
    return {"cause": d["cause"], "remedy": remedy, "how": "alone" if alone else "pull request, merged",
            "bad": rca.bad(res), "none": plain, "staging": st, "cheaper": cheaper}


def pull_request(name: str, seed: int = 7) -> dict:
    """What a person sees: the change, the evidence, the staging result, and the undo."""
    r = respond(name, seed)
    d = rca.diagnose(name, seed)
    return {"title": f"{r['remedy']} for {r['cause']}", "evidence": d["evidence"], "staging": r.get("staging"),
            "undo": "revert this change" if r["remedy"] and REMEDIES[r["remedy"]]["reversible"] else "none: say so",
            "merge": "a person"}


def scorecard(seed: int = 7) -> dict:
    rows, helped, harmed, alone, prs = [], 0, 0, 0, 0
    for name in rca.INCIDENTS:
        r = respond(name, seed)
        effect = ("harmed" if r["bad"] > 1.1 * r["none"] else
                  "helped" if r["bad"] < 0.9 * r["none"] or r.get("cheaper") else "no change")
        helped += effect == "helped"
        harmed += effect == "harmed"
        alone += r["how"] == "alone"
        prs += r["how"].startswith("pull request")
        rows.append((name, r["cause"], r["remedy"], r["how"], r["none"], r["bad"], effect))
    return {"rows": rows, "helped": helped, "harmed": harmed, "alone": alone, "pull requests": prs}


def eid_with_v8() -> dict:
    """The Eid afternoon with v8: the surge plan first (the Eid review's rule), the narrow restart alone."""
    t = next(t for t, a in incident.agent() if a == "restart serving pods")
    return incident.outcome(incident.replay(((t, "restart the scheduler"),), None, incident.SURGE + 10))


# --- The game day -----------------------------------------------------------------------------------------

GD_START, GD_END = 13 * 60, 14 * 60          # provider-a down and half the cage lost, an hour at the peak
HOLD = {"fast": 0.95, "budget": 0.05}   # first tokens hold in the hour; the hour spends under 5% of the month's budget
DAY = (9 * 60, 17 * 60)
STACKS = {"October's PolicyDesk": lambda: None,
          "PolicyDesk v8": lambda: chaos.CapacityAware(slow=True)}


@functools.lru_cache(maxsize=None)
def game_day(stack: str, seed: int = 7):
    faults = [F("outage", GD_START, GD_END, target="provider-a"), F("gpu_loss", GD_START, GD_END, factor=0.5)]
    return sim.run(DAY[1] - DAY[0], start=DAY[0], seed=seed, faults=faults, router=STACKS[stack](),
                   backends=registry.blended("small-3b v2.1", 0.4))


@functools.lru_cache(maxsize=None)
def ordinary_day(stack: str, seed: int = 11):
    return sim.run(DAY[1] - DAY[0], start=DAY[0], seed=seed, router=STACKS[stack](),
                   backends=registry.blended("small-3b v2.1", 0.4))


def month_with_game_day(stack: str) -> dict:
    """The month's availability and first-token objectives, with the game day's failures added to 27 ordinary
    days' worth at the ordinary day's rates."""
    g, o = game_day(stack), ordinary_day(stack)
    month = providers.month_requests()
    def rates(res):
        n = len(res.requests)
        ok = [r for r in res.requests if r.ok]
        return n, n - len(ok), sum(r.ttft_ms > 2000 for r in ok)
    gn, gf, gs = rates(g)
    on, of, os_ = rates(o)
    rest = month - gn
    failed = gf + rest * of / on
    slow = gs + rest * os_ / on
    hour = [r for r in g.requests if GD_START <= r.minute < GD_END]
    hour_ok = [r for r in hour if r.ok]
    hour_failed = len(hour) - len(hour_ok)
    held = (sum(r.ttft_ms <= 2000 for r in hour_ok) / len(hour_ok) >= HOLD["fast"]
            and hour_failed / (0.005 * month) <= HOLD["budget"])
    return {"hour available %": round(100 * len(hour_ok) / len(hour), 2),
            "hour fast %": round(100 * sum(r.ttft_ms <= 2000 for r in hour_ok) / len(hour_ok), 1),
            "hour budget %": round(100 * hour_failed / (0.005 * month), 1),
            "hypothesis held": held,
            "month available %": round(100 * (1 - failed / month), 3),
            "month fast %": round(100 * (1 - slow / (month - failed)), 2),
            "within objectives": failed / month <= 0.005 and slow / (month - failed) <= 0.05,
            "survived": held and failed / month <= 0.005 and slow / (month - failed) <= 0.05}


def where_it_failed(stack: str = "PolicyDesk v8") -> dict:
    """The game day's failed requests in the hour: the first minute, and the breaker's half-open probes."""
    hour = [r for r in game_day(stack).requests if GD_START <= r.minute < GD_END and not r.ok]
    first = sum(r.minute == GD_START for r in hour)
    probes = sum(r.minute > GD_START and r.backend == "provider-a" for r in hour)
    return {"failed": len(hour), "first minute": first, "probes": probes, "other": len(hour) - first - probes}


def kill_switch_drill() -> dict:
    """Freeze the responder mid-incident: it takes no action after the freeze and its route is undone."""
    frozen = incident.agent(incident.SURGE + 3)
    return {"actions after freeze": len(frozen), "undo on freeze": "route away from provider-a"}


if __name__ == "__main__":
    s = scorecard()
    print(f"v8 responder: helped {s['helped']}, harmed {s['harmed']}, alone {s['alone']}, "
          f"pull requests {s['pull requests']}")
    for name, cause, remedy, how, none, bad, effect in s["rows"]:
        how = "pull request" if how == "pull request: not verified" else how
        print(f"   {name:<27} {remedy:<22} {how:<21} {none:>4} -> {bad:>4}  {effect}")
    old = rca.scorecard(rca.RUNBOOK_V2, 2)
    print(f"April agent at level 2: helped {old['helped']}, harmed {old['harmed']}")
    e = eid_with_v8()
    print(f"Eid afternoon with v8: answered {e['answered %']}%, staff {e['staff answered %']}%, "
          f"refused early {e['refused early']}, bad {e['bad']}")
    print("pull request for the stale index:", pull_request("stale index"))
    for stack in STACKS:
        print(f"game day, {stack}:", month_with_game_day(stack))
    print("where v8 failed in the hour:", where_it_failed())
    print("kill switch drill:", kill_switch_drill())
