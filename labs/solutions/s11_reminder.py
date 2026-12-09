"""Chapter 11, Exercise 1: remind the channel of a NEXT check nobody has done."""
import re

from solutions import common  # noqa: F401
from ch11 import chatops


def reminders(channel, now: int) -> list:
    """For each NEXT with a time, if that time has passed by `now` (minutes from the page) and no later message
    mentions the time or says DONE about the check, post it again with its author."""
    out = []
    for t, who, m in channel:
        hit = re.search(r"\b(\d\d):(\d\d)\b", m) if m.startswith("NEXT") else None
        if not hit:
            continue
        due = int(hit.group(1)) * 60 + int(hit.group(2)) - chatops.PAGE_AT
        later = [x for u, _, x in channel if u > t and (hit.group(0) in x or x.startswith("DONE check"))]
        if due <= now and not later:
            out.append(f"{chatops.clock(now)} assistant: reminder from {who} at {chatops.clock(t)}: {m[5:]}")
    return out


if __name__ == "__main__":
    print("at 13:10:", reminders(chatops.CHANNEL, 70))
    print("at 13:21:", reminders(chatops.CHANNEL, 81))
    done = chatops.CHANNEL + [(82, "nabila", "burn 0.4x over 30 min at 13:20, busy mode off")]
    print("at 13:25, after nabila's check:", reminders(done, 85))
