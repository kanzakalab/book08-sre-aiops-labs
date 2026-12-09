"""Chapter 11, Exercise 3: a second channel, the stale index at night, with the patterns unchanged."""
from solutions import common  # noqa: F401
from ch11 import chatops

PAGE = 21 * 60 + 43
CHANNEL = [
    (0, "pager", "PAGE quality burning 1.9x over 30 and 5 min (tenants: meghdut)"),
    (15, "imran", "index refresh at 21:30 loaded Meghdut's old attendance policy over the new one"),
    (27, "agent", "Action at level 1, approved by imran: rebuild index from the 18:00 snapshot."),
    (48, "imran", "DONE index rebuilt, attendance answers checked against the new policy"),
    (57, "imran", "DECISION keep the refresh job paused until the document source is fixed"),
    (58, "imran", "DO NOT restart the refresh job: it will reload the old file again"),
    (67, "imran", "ASK sadia: tell Meghdut which questions got old answers 21:30-22:31 (list in ticket)"),
    (107, "imran", "NEXT check judged right at 07:00 for the morning traffic"),
    (132, "agent", "Quality burn 1.1x over 30 min; judged right recovering."),
]


INDEX_FACTS = r"\b(nodes?|rack|fan|down hard|index refresh|policy)\b"


def note(facts: str = chatops.FACTS) -> str:
    saved = chatops.PAGE_AT, chatops.HANDOFF_AT, chatops.FACTS
    chatops.PAGE_AT, chatops.HANDOFF_AT, chatops.FACTS = PAGE, 139, facts
    try:
        return chatops.timeline_note(CHANNEL, to="sre-2")
    finally:
        chatops.PAGE_AT, chatops.HANDOFF_AT, chatops.FACTS = saved


if __name__ == "__main__":
    print("cause lines with the rack-A patterns:", note().split("Cause, as people found it:")[1].split("What was done")[0].strip() or "none")
    print(note(INDEX_FACTS))
