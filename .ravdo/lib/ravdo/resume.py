"""`ravdo resume [--json] [--write]`: what a fresh session needs after a /clear, in one screen.

Sections: the close-out steps still owed with the command for each (owed.py), in-progress tasks
with their latest note, handoffs (and whether each ends in HANDOFF COMPLETE), the last commits,
worktrees, the last `check` result and due gates. The text is capped at MAX_LINES; each list is
capped (CAPS) and `more` counts what was left out. `--json` prints the same data (version 1);
`owed` is null, with `owed_error`, when it cannot be told. `--write` also saves the text to
reports/resume.md.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from . import board, board_backend, check, owed, worker_state
from .config import Config

MAX_LINES = 40
WIDTH = 110
# Every section at its cap, with its "more" line, is exactly MAX_LINES: nothing is cut off the end.
CAPS = {"owed": 6, "in_progress": 4, "handoffs": 3, "commits": 5, "worktrees": 5}
RESULT = check.CHECK_LOGS / "result.json"
USAGE = "usage: ravdo resume [--json] [--write]"


def latest_note(body: str) -> str:
    """The last non-empty line of the task's Implementation Notes (empty when there are none)."""
    m = re.search(
        r"<!-- SECTION:NOTES:BEGIN -->\n(.*?)(?:<!-- SECTION:NOTES:END -->|\Z)", body, re.S
    )
    lines = [ln.strip() for ln in m.group(1).splitlines() if ln.strip()] if m else []
    return lines[-1] if lines else ""


def git(root: Path, *args: str) -> str:
    try:
        done = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        )
    except OSError:
        return ""
    return done.stdout if done.returncode == 0 else ""


def worktrees(root: Path) -> list[dict]:
    found, cur = [], {}
    recorded = {r["worktree"]: r["branch"] for r in worker_state.records(root)}
    for line in git(root, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if cur:
                branch = cur.get("branch") or recorded.get(cur["worktree"], "(detached)")
                found.append({"name": Path(cur["worktree"]).name, "branch": branch})
            cur = {}
            continue
        key, _, value = line.partition(" ")
        cur[key] = value.removeprefix("refs/heads/") if key == "branch" else value
    return found


def paths_of_worktrees(root: Path) -> list[Path]:
    return [
        Path(ln[9:])
        for ln in git(root, "worktree", "list", "--porcelain").splitlines()
        if ln.startswith("worktree ")
    ]


def handoff_files(root: Path) -> list[Path]:
    """reports/*handoff*.md in this checkout and every worktree, the newest file of each name."""
    seen: dict[str, tuple[float, Path]] = {}
    for base in dict.fromkeys([root, *paths_of_worktrees(root)]):
        for path in (base / "reports").glob("*handoff*.md"):
            stamp = path.stat().st_mtime
            if path.name not in seen or stamp > seen[path.name][0]:
                seen[path.name] = (stamp, path)
    return [path for _, path in sorted(seen.values(), key=lambda sp: (-sp[0], sp[1].name))]


def handoffs(files: list[Path]) -> list[dict]:
    """Each handoff and whether it is complete: open ones first, then newest."""
    found = [{"name": path.name, "complete": owed.is_complete(owed.read(path))} for path in files]
    return sorted(found, key=lambda h: h["complete"])


def check_result(root: Path) -> dict | None:
    try:
        data = json.loads((root / RESULT).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def commits(root: Path, count: int) -> list[dict]:
    rows = [
        ln.split("\t", 1) for ln in git(root, "log", f"-{count}", "--format=%h\t%s").splitlines()
    ]
    return [{"hash": r[0], "subject": r[1]} for r in rows if len(r) == 2]


def cap(items: list, key: str, more: dict) -> list:
    more[key] = max(0, len(items) - CAPS[key])
    return items[: CAPS[key]]


def collect(cfg: Config) -> dict:
    root, more = cfg.root, {}
    gates: dict = {
        "due": False,
        "threshold": cfg.get("gates", "threshold"),
        "debt": [],
        "decisions": [],
    }
    progress: list[dict] = []
    files, everything = handoff_files(root), None
    try:
        everything, _, _ = board.snapshot(cfg)
        tasks = {k: t for k, t in everything.items() if not t.get("archived")}
        label, threshold = cfg.get("gates", "debt_label"), gates["threshold"]
        progress = [
            {"id": t["id"], "title": t["title"], "note": latest_note(t.get("body", ""))}
            for t in sorted(tasks.values(), key=lambda t: board.number(t["id"]))
            if t.get("status") == "In Progress"
        ]
        gates["debt"] = [t["id"] for t in board.debt(tasks, label)]
        gates["due"] = board.gate_due(tasks, label, threshold)
        gates["decisions"] = [t["id"] for t in board.decisions(tasks)]
    except (board_backend.BackendError, KeyError, TypeError) as err:
        gates["error"] = str(err)
    unknown = gates.get("error", "")
    try:
        steps = owed.collect(cfg, everything, files) if not unknown else None
    except owed.Unknown as err:
        steps, unknown = None, str(err)
    return {
        "version": 1,
        "owed": steps if steps is None else cap(steps, "owed", more),
        **({"owed_error": unknown} if steps is None else {}),
        "in_progress": cap(progress, "in_progress", more),
        "handoffs": cap(handoffs(files), "handoffs", more),
        "commits": commits(root, CAPS["commits"]),
        "worktrees": cap(worktrees(root), "worktrees", more),
        "check": check_result(root),
        "gates": gates,
        "more": more,
    }


def clip(text: str) -> str:
    return text if len(text) <= WIDTH else text[: WIDTH - 1] + "…"


def render(data: dict) -> str:
    more, out = data["more"], ["ravdo resume"]

    def tail(key: str) -> None:
        if more.get(key):
            out.append(f"  … {more[key]} more")

    if data["owed"] is None:
        out.append(clip(f"Owed: unknown ({data['owed_error']})"))
    elif not data["owed"]:
        out.append("Owed: nothing")
    else:
        out.append("Owed:")
        # Only the reason is clipped: a cut command could not be run.
        out += [f"  {o['task']} {clip(o['reason'])}: {o['command']}" for o in data["owed"]]
        tail("owed")
    out.append("In progress:")
    for t in data["in_progress"]:
        out.append(clip(f"  {t['id']} {t['title']}"))
        if t["note"]:
            out.append(clip(f"      note: {t['note']}"))
    if not data["in_progress"]:
        out.append("  (none)")
    tail("in_progress")
    out.append("Handoffs:")
    for h in data["handoffs"]:
        out.append(f"  {'complete' if h['complete'] else 'OPEN    '} {h['name']}")
    if not data["handoffs"]:
        out.append("  (none)")
    tail("handoffs")
    out.append("Recent commits:")
    out += [clip(f"  {c['hash']} {c['subject']}") for c in data["commits"]]
    out.append("Worktrees:")
    out += [clip(f"  {w['branch']}  ({w['name']})") for w in data["worktrees"]]
    tail("worktrees")
    result = data["check"]
    if result is None:
        out.append("Last check: none recorded")
    elif result.get("passed"):
        out.append(f"Last check: passed{' (full)' if result.get('full') else ''}")
    else:
        out.append(
            clip(
                f"Last check: FAILED {', '.join(result.get('failed', []))} "
                f"(logs in {check.CHECK_LOGS})"
            )
        )
    g = data["gates"]
    if "error" in g:
        out.append(clip(f"Gates: board unavailable: {g['error']}"))
    else:
        due = "DUE" if g["due"] else "not due"
        out.append(f"Gates: human gate {due} ({len(g['debt'])}/{g['threshold']} review-debt)")
        if g["decisions"]:
            out.append(clip(f"  waiting on the human: {', '.join(g['decisions'])}"))
    return "\n".join(out[:MAX_LINES]) + "\n"


def main(cfg: Config, args: list[str]) -> int:
    if any(a not in ("--json", "--write") for a in args):
        print(USAGE, file=sys.stderr)
        return 2
    data = collect(cfg)
    text = json.dumps(data, indent=2) + "\n" if "--json" in args else render(data)
    sys.stdout.write(text)
    if "--write" in args:
        path = cfg.root / "reports" / "resume.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return 0
