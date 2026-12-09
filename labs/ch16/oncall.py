"""Chapter 16: what the on-call rotation costs the people on it, and the toil behind it. Read a quarter's page
log and a two-week toil log, measure load per person, and choose which toil to remove with a fixed number of
engineering hours so that the toil falls by at least 30%.

Run: python3 labs/ch16/oncall.py
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# The rotation from April to June: one primary a week, in this order, thirteen weeks.
ROTATION = ["imran", "sre-1", "nabila", "sre-2", "sre-3"]
WEEKS = 13

# The quarter's pages: (week, hour, what paged, did a person need to act). Week 0 starts in the first week
# of April; week 5 had rack A, week 7 the Tuesday before Eid.
PAGES = [
    (0, 14, "availability burn", True), (0, 2, "first-token burn", False), (1, 11, "quality burn", True),
    (1, 16, "availability burn", False), (2, 13, "availability burn", True), (2, 3, "provider errors", False),
    (3, 15, "first-token burn", True), (4, 1, "availability burn", True), (4, 12, "quality burn", True),
    (5, 12, "availability burn", True), (5, 13, "first-token burn", True), (5, 22, "availability burn", False),
    (5, 4, "provider errors", False), (6, 10, "availability burn", True), (7, 12, "availability burn", True),
    (7, 13, "first-token burn", True), (7, 19, "availability burn", True), (7, 23, "availability burn", True),
    (7, 2, "provider errors", False), (8, 14, "quality burn", True), (9, 10, "first-token burn", False),
    (10, 11, "availability burn", True), (11, 3, "availability burn", True), (12, 15, "quality burn", True),
]
NIGHT = (22, 7)          # 22:00 to 07:00

# Two weeks of toil, logged by everyone on the team: (task, times a week, minutes each, the fix, build hours).
# Toil is manual, repetitive, automatable work that grows with the service and leaves nothing better behind.
TOIL = [
    ("answer tenants asking 'is it down?'", 15, 10, "status page fed by the SLO burn", 12),
    ("re-run a stalled index refresh", 6, 20, "fix the refresh's retry (root cause)", 16),   # the quiet outage
    ("clear weights cache disk on GPU nodes", 3, 25, "cleanup job with a disk alert", 6),
    ("check provider quotas before a tenant campaign", 2, 30, "quota check in the notice rule", 6),
    ("rebuild dashboards after a label change", 1, 60, "dashboards generated from the registry", 10),
    ("rotate provider API keys", 1, 30, "rotation job with a secret manager", 8),
    ("copy burn tickets into the tracker", 8, 6, "alert router files the ticket", 4),
    ("approve the agent's level-1 proposals", 10, 5, "keep: a person must approve", 0),
    ("hand-assemble the weekly reliability report", 1, 90, "report from the SLO store", 8),
]
BUDGET_HOURS = 40         # engineering hours the quarter can spend removing toil


def night(hour: int) -> bool:
    return hour >= NIGHT[0] or hour < NIGHT[1]


def load() -> dict:
    """Per person: weeks on call, pages, night pages, pages nobody needed to act on, and worst week."""
    per = defaultdict(lambda: {"weeks": 0, "pages": 0, "night": 0, "no action": 0, "worst week": 0})
    by_week = Counter(w for w, *_ in PAGES)
    for w in range(WEEKS):
        p = per[ROTATION[w % len(ROTATION)]]
        p["weeks"] += 1
        p["worst week"] = max(p["worst week"], by_week[w])
    for w, h, _, act in PAGES:
        p = per[ROTATION[w % len(ROTATION)]]
        p["pages"] += 1
        p["night"] += night(h)
        p["no action"] += not act
    return dict(per)


def quarter() -> dict:
    n = len(PAGES)
    return {"pages": n, "per week": round(n / WEEKS, 1), "at night": sum(night(h) for _, h, _, _ in PAGES),
            "no action": sum(not a for *_, a in PAGES),
            "no action at night": sum(night(h) and not a for _, h, _, a in PAGES)}


def toil_hours(tasks) -> float:
    return round(sum(n * m for _, n, m, _, _ in tasks) / 60, 1)


ROOT_CAUSES = ["re-run a stalled index refresh"]     # toil whose cause is also a cause of incidents


def choose(tasks, budget: float = BUDGET_HOURS, key: str = "ratio", first=()) -> list:
    """Pick fixes within the budget. 'ratio' takes the most minutes saved a week per build hour first;
    'loudest' takes the most frequent task first, the way a tired team chooses."""
    fixable = [t for t in tasks if t[4] > 0]
    order = sorted(fixable, key=(lambda t: -(t[1] * t[2]) / t[4]) if key == "ratio" else (lambda t: -t[1]))
    order = [t for t in fixable if t[0] in first] + [t for t in order if t[0] not in first]
    chosen, spent = [], 0
    for t in order:
        if spent + t[4] <= budget:
            chosen.append(t)
            spent += t[4]
    return chosen


def cut(tasks, chosen) -> dict:
    before = toil_hours(tasks)
    after = toil_hours([t for t in tasks if t not in chosen])
    return {"before h/week": before, "after h/week": after, "cut %": round(100 * (before - after) / before, 1),
            "build hours": sum(t[4] for t in chosen), "fixes": [t[0] for t in chosen]}


def nights_after_change() -> int:
    """Night pages left if pages nobody needed to act on at night become morning tickets (Chapter 4's rule,
    applied to the alerts it had not yet reached: provider errors and the first-token burn)."""
    return sum(night(h) and a for _, h, _, a in PAGES)


if __name__ == "__main__":
    print("quarter:", quarter())
    for who, v in load().items():
        print(f"  {who:<7}", v)
    print("night pages if no-action pages wait for morning:", nights_after_change())
    print("toil, two-week log:", toil_hours(TOIL), "hours a week")
    short = {"answer tenants asking 'is it down?'": "is it down?", "copy burn tickets into the tracker": "copy tickets",
             "re-run a stalled index refresh": "index refresh", "clear weights cache disk on GPU nodes": "disk cleanup",
             "hand-assemble the weekly reliability report": "weekly report",
             "check provider quotas before a tenant campaign": "quotas"}
    for label, kw in (("loudest first", {"key": "loudest"}), ("best ratio first", {}),
                      ("root causes first, then ratio", {"first": ROOT_CAUSES})):
        c = cut(TOIL, choose(TOIL, **kw))
        print(f"{label}: cut {c['cut %']}%, {c['build hours']} build hours: "
              + ", ".join(short.get(f, f) for f in c["fixes"]))
