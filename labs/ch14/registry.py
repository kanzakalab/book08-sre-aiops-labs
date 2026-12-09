"""Chapter 14: models, prompts, judges, runbooks, and agents as versioned things with owners. Audit the
registry PolicyDesk had after Eid, then migrate the fallback model with evidence: a golden set scored by a
pinned judge and broken into slices, and a replay of the Eid afternoon with each candidate in busy mode.

Run: python3 labs/ch14/registry.py
"""
import functools
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402
from ch07 import release  # noqa: E402
from ch13 import incident  # noqa: E402

# --- The registry ---------------------------------------------------------------------------------------
# Every artifact that changes what PolicyDesk says or does: its version, owner, the evaluation that gates a
# change, the judge that evaluation uses, and what a rollback returns to. As it was the week after Eid.
AFTER_EID = [
    {"kind": "model", "name": "open-8b-policydesk", "version": "v7", "owner": "imran",
     "gate": "release gate (14 checks)", "judge": "j2", "rollback": "v6"},
    {"kind": "fallback model", "name": "small-3b", "version": "v1", "owner": "imran",
     "gate": None, "judge": None, "rollback": None},
    {"kind": "prompt", "name": "policydesk", "version": "p9", "owner": "kolin",
     "gate": "judged canary (Chapter 7)", "judge": "j2", "rollback": "p8"},
    {"kind": "judge", "name": "judge", "version": "latest", "owner": "tania",
     "gate": "agreement with annotators", "judge": None, "rollback": None},
    {"kind": "runbook", "name": "remediation", "version": None, "owner": None,
     "gate": None, "judge": None, "rollback": None},
    {"kind": "agent", "name": "responder", "version": None, "owner": "nabila",
     "gate": "ten-incident scorecard", "judge": None, "rollback": None},
]

# The runbook as it was: a remedy per cause, and which remedies are wide (touch everything) or narrow.
RUNBOOK_V2 = {"retrieval": "restart retrieval", "prompt release": "roll back change",
              "index content": "rebuild index", "provider": "route away from provider-a",
              "cage capacity": "busy mode", "cage failing": "restart serving pods"}
RUNBOOK_V3 = dict(RUNBOOK_V2, **{"cage failing": "restart the scheduler"})
WIDE = {"restart serving pods": "restart the scheduler"}     # a wide remedy and its narrow one


def audit(registry, runbook) -> list:
    """What the registry cannot answer: who owns it, which version is live, what gates a change, which judge
    the gate trusts, and what a rollback returns to. Plus any wide remedy the agent may take alone."""
    out = []
    for a in registry:
        where = f"{a['kind']} {a['name']}"
        if not a["version"] or a["version"] == "latest":
            out.append(f"{where}: no pinned version")
        if not a["owner"]:
            out.append(f"{where}: no owner")
        if not a["gate"]:
            out.append(f"{where}: no gate")
        if a["kind"] not in ("judge", "runbook", "agent") and not a["judge"]:
            out.append(f"{where}: gate has no pinned judge")
        if a["kind"] not in ("judge",) and not a["rollback"]:
            out.append(f"{where}: no rollback target")
    for cause, remedy in runbook.items():
        if remedy in WIDE:
            out.append(f"runbook: {cause} -> {remedy} is wide; narrow remedy {WIDE[remedy]} not used")
    return out


JUNE = [dict(a) for a in AFTER_EID]
for a in JUNE:
    a.update({
        "fallback model": {"gate": "golden set by slice + Eid replay", "judge": "j2", "rollback": "v1"},
        "judge": {"version": "j2"},
        "runbook": {"version": "v3", "owner": "imran", "gate": "ten incidents + Eid replay", "rollback": "v2"},
        "agent": {"version": "a4", "rollback": "a3", "gate": "ten incidents + Eid replay + kill switch drill"},
    }.get(a["kind"], {}))

# --- The fallback model migration ----------------------------------------------------------------------
# What each candidate really does: probability of a right answer by question language, and speed. Unknown
# to the people choosing; the golden set and the replay are how they find out.
CANDIDATES = {
    "small-3b v1": {"en": 0.80, "bn": 0.76, "ttft": 260, "tps": 60.0, "cost": 0.05},
    "small-3b v2": {"en": 0.86, "bn": 0.70, "ttft": 240, "tps": 70.0, "cost": 0.04},   # distilled from v7
    "small-3b v2.1": {"en": 0.85, "bn": 0.80, "ttft": 240, "tps": 70.0, "cost": 0.04},  # with Bangla added
}
GOLDEN = {"en": 1200, "bn": 800}         # the golden set's questions by language
EID_BANGLA = 0.7                         # share of Bangla questions on the Eid afternoon
JUDGES = {"j2": {"agrees": 0.95, "lenient": 0.0},
          "j3": {"agrees": 0.95, "lenient": 0.35}}  # j3 also calls 35% of the wrong answers it judges right


def golden(candidate: str, judge: str = "j2", seed: int = 7) -> dict:
    """Score the golden set: each answer is right with the candidate's rate for its language, and the judge
    says right or wrong with its own error. Returns judged-right counts by slice."""
    rng = random.Random(f"{candidate}-{judge}-{seed}")
    q, j, out = CANDIDATES[candidate], JUDGES[judge], {}
    for lang, n in GOLDEN.items():
        right = 0
        for _ in range(n):
            truth = rng.random() < q[lang]
            says = truth if rng.random() < j["agrees"] else not truth
            if not truth and rng.random() < j["lenient"]:
                says = True
            right += says
        out[lang] = (right, n)
    out["all"] = (sum(v[0] for v in out.values()), sum(GOLDEN.values()))
    return out


def compare(old: str, new: str, judge_old: str = "j2", judge_new: str = "j2", seed: int = 7) -> dict:
    """Points of judged-right by slice, new minus old, and whether each slice is a regression by Chapter 7's
    rule: at least two points worse and 2.33 standard errors."""
    a, b = golden(old, judge_old, seed), golden(new, judge_new, seed + 1)
    out = {}
    for s in ("all", "en", "bn"):
        (ga, na), (gb, nb) = a[s], b[s]
        out[s] = {"points": round(100 * (gb / nb - ga / na), 1),
                  "regression": (ga / na - gb / nb) >= release.MIN_DROP and release.z_worse(gb, nb, ga, na) >= release.Z_WORSE}
    return out


def blended(candidate: str, bangla: float) -> dict:
    q = CANDIDATES[candidate]
    spec = {k: dict(v) for k, v in sim.BACKENDS.items()}
    spec["small"].update(quality=bangla * q["bn"] + (1 - bangla) * q["en"], ttft=q["ttft"], tps=q["tps"],
                         cost=q["cost"])
    return spec


@functools.lru_cache(maxsize=None)
def eid_replay(candidate: str, seed: int = 7):
    """The Eid afternoon with the scheduler restarted and the plan from 12:10, busy mode served by the
    candidate: the incident Chapter 13 added to the golden set."""
    actions = ((incident.STUCK + 5, "restart the scheduler"),)
    return sim.run(incident.END - incident.START, start=incident.START, seed=seed,
                   faults=incident.faults_with(actions), router=incident.Responder(actions, None, incident.SURGE + 10),
                   backends=blended(candidate, EID_BANGLA))


def eid_evidence(candidate: str, seed: int = 7) -> dict:
    res = eid_replay(candidate, seed)
    small = [r for r in res.requests if r.backend == "small" and r.ok]
    return {"goodput": sum(r.ok and r.correct and r.ttft_ms <= 2000 for r in res.requests
                           if r.minute >= incident.SURGE),
            "busy-mode answers right %": round(100 * sum(r.correct for r in small) / max(1, len(small)), 1)}


def decide(old: str, new: str, seed: int = 7) -> dict:
    """Promote only if no slice regresses on the golden set and the Eid replay's goodput is not lower."""
    c = compare(old, new, seed=seed)
    regress = [s for s, v in c.items() if v["regression"]]
    g_old, g_new = eid_evidence(old, seed)["goodput"], eid_evidence(new, seed)["goodput"]
    ok = not regress and g_new >= g_old
    return {"promote": ok, "regressed slices": regress, "eid goodput": (g_old, g_new)}


def decide_overall_only(old: str, new: str, seed: int = 7) -> bool:
    """The gate the fallback model would have had if someone had written one in a hurry: the whole golden
    set, one number."""
    return not compare(old, new, seed=seed)["all"]["regression"]


def runbook_on_eid(remedy: str) -> int:
    """Bad requests on the Eid afternoon with the agent's remedy for 'cage failing' and no plan."""
    t = next(t for t, a in incident.agent() if a == "restart serving pods")
    return incident.outcome(incident.replay(((t, remedy),)))["bad"]


if __name__ == "__main__":
    print("audit after Eid:")
    for f in audit(AFTER_EID, RUNBOOK_V2):
        print("  ", f)
    print("audit in June:", audit(JUNE, RUNBOOK_V3))
    print("runbook on the Eid afternoon, bad requests: v2", runbook_on_eid("restart serving pods"),
          "| v3", runbook_on_eid("restart the scheduler"))
    for new in ("small-3b v2", "small-3b v2.1"):
        print(f"{new} against v1, golden set, judge j2:", compare("small-3b v1", new))
    print("small-3b v2 against v1, judge upgraded to j3 at the same time:",
          compare("small-3b v1", "small-3b v2", judge_new="j3"))
    for c in CANDIDATES:
        print(f"{c:<14} Eid replay:", eid_evidence(c))
    for new in ("small-3b v2", "small-3b v2.1"):
        print(f"decide {new}:", decide("small-3b v1", new), "| overall-only gate promotes:",
              decide_overall_only("small-3b v1", new))
    print("v2 rejected on seeds 1-5:", [not decide("small-3b v1", "small-3b v2", s)["promote"] for s in range(1, 6)],
          "| by the slice alone:", [bool(decide("small-3b v1", "small-3b v2", s)["regressed slices"]) for s in range(1, 6)])
