"""`ravdo followups <handoff> [--dry-run]`: file a handoff's Follow-ups as board tasks.

Each follow-up is one bullet in the handoff's `## Follow-ups` section:

    - [PRC-040] Title | criterion: One observable result | milestone: m-4 | why: user | type: bug

`why:` is `user` (real user impact) or `security` (the security boundary); any other edge case
is a "Known limitations" line in the owning doc, not a task. `criterion:` may repeat; `labels:`
and `type:` are optional (default type: feature). An item without a roadmap id, a criterion, a
`why:` or a known milestone, or with an unconfigured type, is reported and nothing is filed
(never guessed). The title's roadmap id must be unused, so a
second run refuses instead of filing duplicates. Each task's description names the handoff's
task, read from its `# <task-id>: <title>` heading; without one nothing is filed.
"""

import re
import sys
from pathlib import Path

from . import board, board_backend, brief
from .config import Project
from .taskshape import roadmap_id

KEYS = ("criterion", "milestone", "labels", "type", "why")
WHY = ("user", "security")
# Compatibility default for backends without the optional `types` verb.
TYPES = ("feature", "bug", "chore", "spike", "docs", "human")
HEADING = re.compile(r"^# +([A-Za-z][A-Za-z0-9]*-\d+(?:\.\d+)*)\b", re.M)
BULLET = re.compile(r"^\s*[-*]\s+(.*\S)\s*$")
NONE = re.compile(r"^(none|n/a)\.?$", re.I)


def source_task(text: str) -> str | None:
    """The task id in the handoff's title heading (above the first section), or None."""
    found = HEADING.search(re.split(r"^## ", text, maxsplit=1, flags=re.M)[0])
    return found.group(1) if found else None


def parse(section: str) -> list[tuple[str, dict]]:
    """(line, task payload or {"problems": [...]}) per bullet, in order."""
    items = []
    for line in section.splitlines():
        found = BULLET.match(line)
        if not found:
            continue
        title, *fields = [part.strip() for part in found.group(1).split(" | ")]
        payload: dict = {"title": title, "criteria": [], "labels": [], "problems": []}
        payload["type"] = "feature"
        if roadmap_id(title) is None:
            payload["problems"].append("no roadmap id at the start of the title, e.g. [PRC-040]")
        for field in fields:
            key, _, value = field.partition(":")
            key, value = key.strip().lower(), value.strip()
            if key not in KEYS or not value:
                payload["problems"].append(f"unknown or empty field {field!r}")
            elif key == "criterion":
                payload["criteria"].append(value)
            elif key == "labels":
                payload["labels"] += [x.strip() for x in value.split(",") if x.strip()]
            elif key == "type":
                payload["type"] = value.lower()
            elif key == "why":
                payload["why"] = value.lower()
            else:
                payload["milestone"] = value
        if not payload["criteria"]:
            payload["problems"].append("missing criterion")
        if not payload.get("milestone"):
            payload["problems"].append("missing milestone")
        why = payload.get("why")
        if why not in WHY:
            found_why = "missing why" if why is None else f"unknown why {why}"
            payload["problems"].append(
                f"{found_why} (use user or security; any other edge case is a "
                "'Known limitations' line in the owning doc, not a task)"
            )
        items.append((line.strip(), payload))
    return items


def problems(
    items: list[tuple[str, dict]], known: set[str], used: set[str], types=TYPES
) -> list[str]:
    out, seen = [], set()
    for _, task in items:
        found = list(task["problems"])
        rid = roadmap_id(task["title"])
        if task.get("milestone") and task["milestone"] not in known:
            found.append(f"unknown milestone {task['milestone']} (board has {sorted(known)})")
        if task["type"] not in types:
            found.append(f"unknown type {task['type']} (use one of {', '.join(types)})")
        if rid and (rid in used or rid in seen):
            found.append(f"roadmap id {rid} is already used")
        seen.add(rid)
        out += [f"{task['title']}: {p}" for p in found]
    return out


def main(argv: list[str], project: Project) -> int:
    paths = [a for a in argv if not a.startswith("--")]
    if len(paths) != 1 or set(argv) - {paths[0], "--dry-run"}:
        print("usage: ravdo followups <handoff> [--dry-run]", file=sys.stderr)
        return 2
    try:
        text = Path(paths[0]).read_text(encoding="utf-8")
    except OSError as err:
        print(f"ravdo: cannot read {paths[0]}: {err.strerror}", file=sys.stderr)
        return 1
    section = brief.handoff_section(text, "Follow-ups")
    if section is None:
        print(f"ravdo: {paths[0]} has no non-empty '## Follow-ups' section", file=sys.stderr)
        return 1
    items = parse(section)
    if not items:
        if NONE.match(section.strip()):
            print("followups: none to file")
            return 0
        print(f"ravdo: no follow-up items (bullets) found in {paths[0]}", file=sys.stderr)
        return 1
    tasks = board.load(project, include_drafts=True)
    used = {roadmap_id(t["title"]) for t in tasks.values()}
    backend = board_backend.for_root(project)
    try:
        types = backend.call("types")["types"] if backend.has("types") else TYPES
        if not isinstance(types, (list, tuple)) or not all(isinstance(t, str) for t in types):
            raise board_backend.BackendError("board types must be a list of strings")
    except board_backend.BackendError as err:
        print(f"ravdo: nothing filed: {err}", file=sys.stderr)
        return 1
    found = problems(items, board.milestones(project), used, types)
    source = source_task(text)
    if source is None:
        found.append(f"{paths[0]}: no task id; start the handoff with '# <task-id>: <title>'")
    if found:
        for problem in found:
            print(f"ravdo: {problem}", file=sys.stderr)
        print(f"ravdo: nothing filed: {len(found)} problem(s)", file=sys.stderr)
        return 1
    for _, task in items:
        payload = {k: v for k, v in task.items() if k not in ("problems", "why")}
        payload["body"] = f"Follow-up from {source}."
        if "--dry-run" in argv:
            print(f"would file {task['title']} ({task['milestone']}, {task['type']})")
            continue
        made = backend.call("create", payload=payload)["task"]
        print(f"filed {made['id']}: {made['title']}")
    return 0
