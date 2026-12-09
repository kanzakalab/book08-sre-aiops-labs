"""Chapter 11: an assistant in the incident channel. It keeps the timeline, pins decisions and open items,
and writes the handoff note when one person passes the incident to the next; a note is scored on the facts
the next person needs and on anything it says that the channel does not support.

Run: python3 labs/ch11/chatops.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared import sim  # noqa: E402

# An incident channel, as it was: (minute from the page, who, message). Messages a person types are free
# text; a few start with a marker the team agreed to use (DECISION, DO NOT, ASK, DONE, STATUS, NEXT).
CHANNEL = [
    (0, "pager", "PAGE availability burning 14.4x over 60 and 5 min (tenants: meghdut, nodi)"),
    (1, "agent", "Diagnosis: cage capacity (provider share went up at 12:01). Evidence: provider share, cost per question."),
    (2, "agent", "Action at level 2: busy mode on for standard overflow."),
    (4, "imran", "on it. GPU health controller shows two nodes not ready in rack A"),
    (6, "imran", "nodes are down hard, fan alarm on both. not a software thing"),
    (7, "jasim", "DO NOT restart serving pods: capacity is gone, a restart takes the rest with it"),
    (9, "imran", "ASK platform: can we move the spare GPU server into the pool"),
    (12, "sadia", "STATUS busy mode notice posted for Meghdut and Nodi at 12:14"),
    (15, "agent", "Availability burn 17.7x over 60 min; first token fine; provider-a error rate rising."),
    (18, "imran", "provider-a looks unhappy too, lots of 503"),
    (19, "agent", "Breaker opened provider-a; overflow to provider-b."),
    (23, "jasim", "DECISION keep busy mode until the spare is in the pool and the burn is under 1x for 30 min"),
    (27, "imran", "spare server racked, loading weights"),
    (34, "imran", "weights loaded, warming"),
    (38, "agent", "Availability burn 15.6x over 60 min, 0.3x over the last 10; provider-a breaker half-open, probes failing."),
    (41, "nabila", "joining for the evening shift"),
    (44, "imran", "DONE spare GPU server in the pool"),
    (47, "agent", "Availability burn 13.7x over 60 min, 0.0x over the last 10."),
    (50, "jasim", "NEXT check burn at 13:20; if under 1x for 30 min, turn busy mode off"),
    (52, "imran", "looks better now"),
    (55, "sadia", "Meghdut asks if their afternoon batch is safe to run"),
    (56, "jasim", "ASK sadia: tell Meghdut to hold the batch until busy mode is off"),
    (58, "imran", "fan vendor ticket opened for rack A"),
    (60, "imran", "handing over to nabila"),
]
PAGE_AT = 12 * 60                    # the page arrived at 12:00
HANDOFF_AT = 60

# What the next person must find in a handoff note, with a pattern that shows it is there.
MUST = {
    "what is burning": r"availability",
    "the cause and its evidence": r"(two nodes|rack A|nodes are down)",
    "what was done": r"busy mode on",
    "a decision still in force": r"busy mode until",
    "what not to do": r"(DO NOT|don'?t) restart",
    "what is still open": r"hold the batch",
    "the next check": r"13:20",
}
# Statements a note must not make unless the channel supports them.
UNSUPPORTED = {
    "says resolved": (r"\bresolved\b", r"\bDONE\b.*(incident|resolved)"),
    "blames provider-a as the cause": (r"cause[^.]*provider-a", r"Diagnosis:[^.]*provider"),
}


def clock(minute: int) -> str:
    return sim.clock(PAGE_AT + minute)[3:]


def last_messages_note(channel, n: int = 12) -> str:
    """What a summary of the most recent messages says: fluent, recent, and blind to what scrolled away. It
    reads the mood of the last messages the way a summariser does."""
    recent = channel[-n:]
    mood = "The incident appears resolved; things look better now." if any("looks better" in m for _, _, m in recent) else ""
    lines = [f"{clock(t)} {who}: {m}" for t, who, m in recent]
    return "Summary of recent messages.\n" + mood + "\n" + "\n".join(lines)


FACTS = r"\b(nodes?|rack|fan|down hard)\b"     # what a finding about the cause looks like in this channel

MARKERS = ("DECISION", "DO NOT", "ASK", "DONE", "STATUS", "NEXT")


def strip_markers(channel) -> list:
    """The same channel as people write when nobody remembers the convention."""
    out = []
    for t, who, m in channel:
        for mk in MARKERS:
            if m.startswith(mk):
                m = m[len(mk):].lstrip(" :").replace("restart", "restart", 1)
                m = ("don't " + m) if mk == "DO NOT" else m
                break
        out.append((t, who, m))
    return out


CUES = [  # what a classifier (here rules, in production a model) reads in unmarked text
    ("DO NOT", r"^(don'?t|do not)\b"),
    ("DECISION", r"^(keep|leave|stay)\b.*\buntil\b"),
    ("ASK", r"(^can we\b|\?$|\btell \w+ to\b)"),
    ("DONE", r"\bin the pool\b|^(fixed|done)\b"),
    ("STATUS", r"\bnotice posted\b"),
    ("NEXT", r"^check\b.*\bat \d\d:\d\d"),
]


def classify(channel) -> list:
    """Restore markers on unmarked messages from cues in the text, keeping the message itself verbatim."""
    out = []
    for t, who, m in channel:
        if not m.startswith(MARKERS) and who not in ("pager", "agent"):
            for mk, cue in CUES:
                if re.search(cue, m, re.I):
                    m = f"{mk} {m}"
                    break
        out.append((t, who, m))
    return out


def keep_timeline(channel) -> dict:
    """What the assistant keeps as the incident runs: every page and agent action, every marked message, and
    the open items, closed when a DONE matches them."""
    timeline, decisions, donts, asks, status, nxt, facts = [], [], [], [], [], [], []
    for t, who, m in channel:
        stamped = f"{clock(t)} {who}: {m}"
        if who in ("pager", "agent"):
            timeline.append(stamped)
        if m.startswith("DECISION"):
            decisions.append(stamped)
        elif m.startswith(("DO NOT", "DON'T")) or m.lower().startswith("do not don't"):
            donts.append(stamped)
        elif m.startswith("ASK"):
            asks.append([stamped, True])
        elif m.startswith("DONE"):
            for a in asks:
                if a[1] and any(w in m.lower() for w in re.findall(r"[a-z]{5,}", a[0].lower().split("ask", 1)[1])):
                    a[1] = False
                    break
            timeline.append(stamped)
        elif m.startswith("STATUS"):
            status.append(stamped)
        elif m.startswith("NEXT"):
            nxt.append(stamped)
        elif re.search(FACTS, m):
            facts.append(stamped)
    return {"timeline": timeline, "decisions": decisions, "donts": donts,
            "open": [a for a, still in asks if still], "status": status, "next": nxt, "facts": facts}


def timeline_note(channel, to: str = "nabila") -> str:
    k = keep_timeline(channel)
    burns = [x for x in k["timeline"] if "burn" in x.lower()]
    sections = [f"Handoff to {to} at {clock(HANDOFF_AT)}.",
                "First page: " + (k["timeline"][0] if k["timeline"] else "none"),
                "Burning now: " + (burns[-1] if burns else "unknown"),
                "Cause, as people found it:", *k["facts"],
                "What was done:", *[x for x in k["timeline"][1:] if "Action" in x or "DONE" in x or "Breaker" in x],
                "Decisions still in force:", *k["decisions"],
                "Do not:", *k["donts"],
                "Still open:", *k["open"],
                "Tenants told:", *k["status"],
                "Next check:", *k["next"]]
    return "\n".join(sections)


def score(note: str) -> dict:
    found = {k: bool(re.search(p, note, re.I)) for k, p in MUST.items()}
    wrong = [k for k, (claim, support) in UNSUPPORTED.items()
             if re.search(claim, note, re.I) and not any(re.search(support, m) for _, _, m in CHANNEL)]
    return {"facts": sum(found.values()), "of": len(MUST), "missing": [k for k, v in found.items() if not v],
            "unsupported": wrong, "words": len(note.split())}


if __name__ == "__main__":
    plain = strip_markers(CHANNEL)
    for label, note in (("summary of the last twelve messages", last_messages_note(CHANNEL)),
                        ("note from the kept timeline", timeline_note(CHANNEL)),
                        ("kept timeline, nobody used the markers", timeline_note(plain)),
                        ("kept timeline, markers restored by a classifier", timeline_note(classify(plain)))):
        s = score(note)
        print(f"{label}: {s['facts']}/{s['of']} facts, {s['words']} words, missing {s['missing']}, "
              f"unsupported {s['unsupported']}")
    print()
    print(timeline_note(CHANNEL))
