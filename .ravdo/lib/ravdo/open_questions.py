"""Open questions in a task body: asked once, up front, never during a running wave.

A task keeps them under an `## Open questions` heading, one checkbox line per question:
`- [ ]` is unanswered, `- [x]` answered (put the answer after the question) and `- [~]`
deferred by the operator (put the reason after it). Only unanswered ones hold a launch.
"""

import re

SECTION = re.compile(r"^## Open questions[ \t]*\n(.*?)(?=^## |\Z)", re.M | re.S)
ITEM = re.compile(r"^[ \t]*[-*] \[([ xX~])\][ \t]*(.+?)[ \t]*$", re.M)
STATES = {" ": "open", "x": "answered", "~": "deferred"}


def parse(body: str | None) -> list[dict]:
    """Every question in the section as {"state": open|answered|deferred, "text"}."""
    found = SECTION.search(body or "")
    if not found:
        return []
    return [
        {"state": STATES[mark.lower()], "text": text} for mark, text in ITEM.findall(found.group(1))
    ]


def unanswered(body: str | None) -> list[dict]:
    return [q for q in parse(body) if q["state"] == "open"]
