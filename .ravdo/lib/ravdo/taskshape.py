"""The normalized task shape every board backend returns (ADR-0006). Core computes on this only."""

import re

STATUSES = ("To Do", "In Progress", "Done")
PRIORITIES = ("high", "medium", "low")
# Every task carries exactly these keys. lane, milestone, priority and size may be None;
# criteria is a list of {"text", "done"}; archived tasks count only toward roadmap id uniqueness.
FIELDS = (
    "id",
    "title",
    "status",
    "lane",
    "labels",
    "milestone",
    "dependencies",
    "priority",
    "size",
    "criteria",
    "body",
    "archived",
    "draft",
)
VERBS = (
    "capabilities",
    "list",
    "get",
    "create",
    "update-status",
    "validate",
    "milestones",
    "records-sync",
)


def roadmap_id(title: str) -> str | None:
    m = re.match(r"\[([A-Z]+-\d+)\]", title)
    return m.group(1) if m else None


def number(task_id: str) -> int:
    """The trailing number of a task id (RV-12 -> 12), for stable ordering."""
    m = re.search(r"(\d+)$", task_id)
    return int(m.group(1)) if m else 0


def problems(task) -> list[str]:
    """Ways `task` breaks the shape (empty when it conforms)."""
    if not isinstance(task, dict):
        return [f"task is {type(task).__name__}, not an object"]
    out = [f"missing {k}" for k in FIELDS if k not in task]
    out += [f"unexpected {k}" for k in task if k not in FIELDS]
    if out:
        return out
    name = task["id"]
    types = {
        "id": str,
        "title": str,
        "status": str,
        "labels": list,
        "dependencies": list,
        "criteria": list,
        "body": str,
        "archived": bool,
        "draft": bool,
    }
    out += [
        f"{name}: {k} is not {t.__name__}" for k, t in types.items() if not isinstance(task[k], t)
    ]
    out += [
        f"{name}: {k} is not text or null"
        for k in ("lane", "milestone", "size")
        if task[k] is not None and not isinstance(task[k], str)
    ]
    if task["status"] not in STATUSES:
        out.append(f"{name}: status {task['status']!r} is not one of {', '.join(STATUSES)}")
    if task["priority"] not in (*PRIORITIES, None):
        out.append(f"{name}: priority {task['priority']!r} is not high, medium, low or null")
    if isinstance(task["criteria"], list) and not all(
        isinstance(c, dict) and set(c) == {"text", "done"} for c in task["criteria"]
    ):
        out.append(f"{name}: criteria entries must be {{text, done}}")
    return out
