"""Ready list, gates and board checks, computed on the normalized task shape (ADR-0006).

Tasks come from the configured board backend (board_backend.py).
Usage: ravdo ready [--lane X] [--brief] [--warnings].
The backend's advisory warnings print as one count line; --warnings prints each one.
Exits 1 on a duplicate roadmap id (archived tasks included), an open task without criteria, a task
without a milestone the backend knows, or a problem the backend's validate reports.
"""

import sys

from . import board_backend, open_questions, records
from .config import Project
from .taskshape import number, roadmap_id  # noqa: F401  (roadmap_id is part of this module's API)

PRIO = {"high": 0, "medium": 1, "low": 2}


def load(project: Project, *, include_drafts: bool = False) -> dict[str, dict]:
    """Task id (upper case) -> normalized task, archived ones flagged, from the backend."""
    args = ["--drafts"] if include_drafts else []
    found = board_backend.for_root(project).call("list", *args)["tasks"]
    return {t["id"].upper(): t for t in found}


def milestones(project: Project) -> set[str]:
    """The milestone ids the backend knows."""
    return {m["id"] for m in board_backend.for_root(project).call("milestones")["milestones"]}


def validate(project: Project, *, list_warnings: bool = False) -> list[str]:
    """Problems only the backend can see (files it cannot read, states it cannot map)."""
    found = board_backend.for_root(project).call("validate")
    _warnings(found, list_warnings)
    return found["problems"]


def _warnings(found: dict, list_warnings: bool) -> None:
    """The backend's advisory warnings: how many there are, or each one when listed."""
    warnings = list(found.get("warnings", []))
    if list_warnings:
        for warning in warnings:
            print(f"board warning: {warning}", file=sys.stderr)
    elif warnings:
        print(
            f"board warnings: {len(warnings)} advisory (list them: .ravdo/ravdo ready --warnings)",
            file=sys.stderr,
        )


def snapshot(
    project: Project, *, list_warnings: bool = False
) -> tuple[dict[str, dict], set[str], list[str]]:
    """Tasks, milestone ids and backend problems in one backend call
    (one process for a subprocess backend).

    The `snapshot` verb is optional: a backend without it makes three calls instead.
    """
    backend = board_backend.for_root(project)
    try:
        found = backend.call("snapshot")
        tasks = {t["id"].upper(): t for t in found["tasks"]}
        result = tasks, {m["id"] for m in found["milestones"]}, found["problems"]
        _warnings(found, list_warnings)
        return result
    except (board_backend.BackendError, KeyError, TypeError):
        tasks, known = load(project), milestones(project)
        return tasks, known, validate(project, list_warnings=list_warnings)


DECISION = "needs-decision"  # waits on the human; listed apart from ready work
DEBT = "review-debt"  # default label: Done, but something only a human can judge is unchecked
GATE_DEBT = 3  # default: this many debts make a human gate due


def decisions(tasks: dict[str, dict]) -> list[dict]:
    return _by_id(
        t for t in tasks.values() if t.get("status") != "Done" and DECISION in t["labels"]
    )


def debt(tasks: dict[str, dict], label: str = DEBT) -> list[dict]:
    return _by_id(t for t in tasks.values() if t.get("status") == "Done" and label in t["labels"])


def gate_due(tasks: dict[str, dict], label: str = DEBT, threshold: int = GATE_DEBT) -> bool:
    return len(debt(tasks, label)) >= threshold


def _by_id(ts) -> list[dict]:
    return sorted(ts, key=lambda t: number(t["id"]))


def brief_line(t: dict) -> str:
    """id, title, labels on one line; a task with unanswered open questions says so."""
    asking = len(open_questions.unanswered(t.get("body")))
    note = f"  [{asking} open question{'s' * (asking != 1)}]" if asking else ""
    return f"{t['id']}  {t['title']}  {','.join(t['labels']) or '-'}{note}"


def lanes(t: dict) -> list[str]:
    found = [lab[5:] for lab in t["labels"] if lab.startswith("lane-")]
    return found or ([t["lane"]] if t.get("lane") else [])


def duplicate_roadmap_ids(tasks: dict[str, dict]) -> dict[str, list[str]]:
    """Roadmap id -> task ids sharing it, over every task (Done and archived included)."""
    by: dict[str, list[str]] = {}
    for t in _by_id(tasks.values()):
        rid = roadmap_id(t.get("title", ""))
        if rid:
            by.setdefault(rid, []).append(t["id"])
    return {k: v for k, v in by.items() if len(v) > 1}


def missing_criteria(tasks: dict[str, dict]) -> list[dict]:
    return _by_id(
        t
        for t in tasks.values()
        if t.get("status") != "Done" and not t.get("archived") and not t.get("criteria", True)
    )


def bad_milestones(tasks: dict[str, dict], known: set[str] | None = None) -> list[dict]:
    """Tasks with no milestone, or (given `known`) one that is not a milestone file."""
    return _by_id(
        t
        for t in tasks.values()
        if not t.get("archived")
        and (not t.get("milestone") or (known is not None and t["milestone"] not in known))
    )


def problems(tasks: dict[str, dict], known_milestones: set[str] | None = None) -> list[str]:
    out = [
        f"roadmap id {rid} is used by {', '.join(ids)}"
        for rid, ids in sorted(duplicate_roadmap_ids(tasks).items())
    ]
    out += [f"{t['id']} is open without acceptance criteria" for t in missing_criteria(tasks)]
    out += [
        f"{t['id']} has no milestone"
        if not t.get("milestone")
        else f"{t['id']} has unknown milestone {t['milestone']}"
        for t in bad_milestones(tasks, known_milestones)
    ]
    return out


def ready(tasks: dict[str, dict], lane: str | None = None) -> list[dict]:
    out = []
    for t in tasks.values():
        if t.get("status") != "To Do" or t.get("archived"):
            continue
        if any(tasks.get(d.upper(), {}).get("status") != "Done" for d in t["dependencies"]):
            continue
        if lane and lane not in lanes(t):
            continue
        if DECISION in t["labels"]:
            continue
        out.append(t)
    return sorted(out, key=lambda t: (PRIO.get(t.get("priority") or "low", 3), number(t["id"])))


def main(argv: list[str], project: Project, label: str = DEBT, threshold: int = GATE_DEBT) -> int:
    lane = argv[argv.index("--lane") + 1] if "--lane" in argv else None
    everything, known, backend_problems = snapshot(project, list_warnings="--warnings" in argv)
    tasks = {k: t for k, t in everything.items() if not t.get("archived")}
    rows = ready(tasks, lane)
    if "--brief" in argv:
        for t in rows:
            print(brief_line(t))
        bad = problems(everything, known) + backend_problems
        for line in bad:
            print(f"board problem: {line}")
        return 1 if bad else 0
    for t in rows:
        print(f"{t['id']:>6}  {t.get('priority') or '-':<6} {','.join(lanes(t)):<14} {t['title']}")
        for q in open_questions.unanswered(t.get("body")):
            print(f"{'':>8}open question: {q['text']}")
    progress = [t for t in tasks.values() if t.get("status") == "In Progress"]
    for t in progress:
        print(f"{t['id']:>6}  (in progress) {t['title']}")
    pending_decisions = decisions(tasks)
    for t in pending_decisions:
        print(f"{t['id']:>6}  (needs your decision) {t['title']}")
    if pending_decisions:
        print(
            "possible fork gate (needs-decision): " + ", ".join(t["id"] for t in pending_decisions)
        )
    waiting = records.proposed(project)
    for record in waiting:
        location = f" — {record['path']}" if record.get("path") else ""
        print(f"{record['id']} (waiting on the human) {record['title']}{location}")
    if waiting:
        print("possible fork gate (proposed records): " + ", ".join(r["id"] for r in waiting))
    owed = debt(tasks, label)
    if owed:
        due = "HUMAN GATE DUE" if gate_due(tasks, label, threshold) else f"gate at {threshold}"
        print(f"{label} {len(owed)} ({due}): " + ", ".join(t["id"] for t in owed))
    asking = [t for t in rows if open_questions.unanswered(t.get("body"))]
    print(
        f"{len(rows)} ready, {len(progress)} in progress, "
        f"{sum(t.get('status') == 'Done' for t in tasks.values())}/{len(tasks)} done"
        + (f", {len(asking)} with open questions (ask before launch)" if asking else "")
    )
    bad = problems(everything, known) + backend_problems
    for line in bad:
        print(f"board problem: {line}")
    return 1 if bad else 0
