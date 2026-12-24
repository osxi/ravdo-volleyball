"""Brief views: `ravdo handoff <file>` and `ravdo tasks [--brief]` (`ready --brief` is in board.py).

`handoff` prints the sections a coordinator reads (see worker-contract.md, "Handoff digest"):
Changes (files), the exact check line from Verification, Not verified, Deviations, Follow-ups.
It exits 1 and warns on stderr when HANDOFF COMPLETE is missing or not the last line.
Tasks come from the board backend, never from Backlog.md files.
"""

import re
import sys
from pathlib import Path

from . import board
from .config import Project

MARKER = "HANDOFF COMPLETE"
SECTIONS = ("Changes (files)", "Not verified", "Deviations", "Follow-ups")
CHECK_LINE = re.compile(r"\bchecks passed\b|checks? failed|\bfailed\b", re.I)


def sections(text: str) -> dict[str, str]:
    """Level-2 heading -> body, ignoring headings inside code fences."""
    found: dict[str, list[str]] = {}
    current, fenced = None, False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            current = line[3:].strip()
            found[current] = []
            continue
        if current is not None:
            found[current].append(line)
    return {k: "\n".join(v).strip() for k, v in found.items()}


HANDOFF_HEADINGS = (
    "Changes (files)",
    "Verification",
    "Not verified",
    "Deviations",
    "Follow-ups",
    "CDR candidates",
    "CIR draft",
    "Fresh-start reachability",
    "Commit",
)


def handoff_section(text: str, name: str) -> str | None:
    """Body of the handoff section `name`, up to the next template heading (None if absent).

    Unlike `sections`, a nested `##` heading that is not a handoff template heading (a CIR
    draft's own `## Implementation notes`) stays inside the section. Shared by the record and
    follow-up commands that read a handoff.
    """
    body: list[str] | None = None
    fenced = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            heading = line[3:].strip()
            if body is not None and heading in HANDOFF_HEADINGS:
                break
            if body is None and heading == name:
                body = []
                continue
        if body is not None:
            body.append(line)
    if body is None:
        return None
    return "\n".join(body).strip() or None


def check_line(verification: str) -> str:
    """The line reporting the check result; the whole section when none matches."""
    hits = [ln.strip() for ln in verification.splitlines() if CHECK_LINE.search(ln)]
    return hits[-1] if hits else verification


def marker_problem(text: str) -> str | None:
    lines = text.rstrip().splitlines()
    if lines and lines[-1].strip() == MARKER:
        return None
    if any(ln.strip() == MARKER for ln in lines):
        return f"{MARKER} is not the last line"
    return f"missing {MARKER}"


def handoff_main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: ravdo handoff <file>", file=sys.stderr)
        return 2
    try:
        text = Path(argv[0]).read_text(encoding="utf-8", errors="replace")
    except OSError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    found = sections(text)
    for name in SECTIONS[:1]:
        print(f"{name}: {found.get(name) or '(missing section)'}")
    verification = found.get("Verification")
    print(f"Check: {check_line(verification) if verification else '(missing section)'}")
    for name in SECTIONS[1:]:
        print(f"{name}: {found.get(name) or '(missing section)'}")
    problem = marker_problem(text)
    if problem:
        print(f"warning: {argv[0]}: {problem}", file=sys.stderr)
    return 1 if problem else 0


def tasks_main(argv: list[str], project: Project) -> int:
    """`ravdo tasks [--brief] [--status S] [--lane X]`: open and done tasks, archived left out."""
    opts = dict(zip(argv, argv[1:], strict=False))
    everything, _, _ = board.snapshot(project)
    rows = [
        t
        for t in everything.values()
        if not t.get("archived")
        and (not opts.get("--status") or t.get("status") == opts["--status"])
        and (not opts.get("--lane") or opts["--lane"] in board.lanes(t))
    ]
    for t in sorted(rows, key=lambda t: board.number(t["id"])):
        print(
            board.brief_line(t)
            if "--brief" in argv
            else f"{t['id']:>6}  {t['status']:<12} {t['title']}"
        )
    return 0
