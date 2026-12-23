"""`ravdo resume [--json] [--write]`: what a fresh session needs after a /clear, in one screen.

Sections: in-progress tasks with their latest note, handoffs (and whether each ends in
HANDOFF COMPLETE), the last commits, worktrees, the last `check` result and due gates. The text is
capped at MAX_LINES; each list is capped (CAPS) and `more` counts what was left out. `--json`
prints the same data (version 1). `--write` also saves the text to reports/resume.md.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

from . import board, board_backend, check, worker_state
from .config import Config

MAX_LINES = 40
WIDTH = 110
CAPS = {"in_progress": 6, "handoffs": 6, "commits": 5, "worktrees": 6}
RESULT = check.CHECK_LOGS / "result.json"
USAGE = "usage: ravdo resume [--json] [--write]"
MARKER = "HANDOFF COMPLETE"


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


def handoffs(root: Path) -> list[dict]:
    """reports/*handoff*.md in this checkout and every worktree, open ones first, then newest."""
    seen: dict[str, tuple[float, bool]] = {}
    for base in dict.fromkeys([root, *paths_of_worktrees(root)]):
        for path in (base / "reports").glob("*handoff*.md"):
            lines = path.read_text(encoding="utf-8", errors="replace").rstrip().splitlines()
            stamp = path.stat().st_mtime
            if path.name not in seen or stamp > seen[path.name][0]:
                seen[path.name] = (stamp, bool(lines) and lines[-1].strip() == MARKER)
    ordered = sorted(seen.items(), key=lambda kv: (kv[1][1], -kv[1][0], kv[0]))  # open ones first
    return [{"name": name, "complete": done} for name, (_, done) in ordered]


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
    try:
        everything, _, _ = board.snapshot(root)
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
    return {
        "version": 1,
        "in_progress": cap(progress, "in_progress", more),
        "handoffs": cap(handoffs(root), "handoffs", more),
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
