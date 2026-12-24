"""The close-out steps still owed, for `ravdo resume`: derived each time, never stored.

Four kinds, in this order, each with the command that settles it:

- `unclaimed`   a worker's worktree exists and its task is still To Do
- `handoff`     a worker's handoff is complete and its work is not merged
- `follow-ups`  a complete handoff names follow-ups that are not on the board
- `merged`      the work is on the base branch and the task is not Done; last, because a Done task's
                follow-ups are no longer listed

A task that is Done owes nothing: marking it Done is the coordinator's last step, so the old
handoffs in reports/ stay silent. Whether a worker's agent still runs is not looked at.
"""

import re
import shlex
import subprocess
from pathlib import Path

from . import adapter, board, brief, config, followups, worker_linked, worker_state
from .taskshape import number, roadmap_id
from .telemetry import settings, store
from .worker_state import git

NOTHING = re.compile(r"(none|n/a)\b", re.I)  # a bullet that says there is no follow-up
SHIPPED = re.compile(r"Shipped in code commit ([0-9a-f]{7,64})\b")  # worker_finish.note_commit
COMMIT = re.compile(r"[0-9a-f]{7,64}")
# `worker resume` refuses a claimed task, so a claim made first would be in its way.
UNCLAIMED = "launched, task not claimed (agent never started? `worker resume` instead)"


class Unknown(Exception):
    """What is owed cannot be told; never to be read as nothing owed."""


def step(kind: str, task: str, reason: str, command: str) -> dict:
    return {"kind": kind, "task": task, "reason": reason, "command": command}


def worker_trees(cfg: config.Config) -> list[tuple[str, Path, str]]:
    """(task id, worktree, its HEAD) of every linked worktree on a task branch.

    A sandboxed worker is on a detached HEAD: launch's record names its branch.
    """
    code, text = git(cfg.root, "worktree", "list", "--porcelain")
    if code:
        raise Unknown(f"git cannot list the worktrees: {text}")
    recorded = {Path(r["worktree"]).resolve(): r["branch"] for r in worker_state.records(cfg.root)}
    pattern = re.compile(rf"feat/({re.escape(cfg.prefix)}-\d+)-", re.I)
    out = []
    for block in text.split("\n\n")[1:]:  # git lists the main checkout first
        facts = dict(line.partition(" ")[::2] for line in block.splitlines())
        path = Path(facts.get("worktree", ""))
        branch = facts.get("branch", "").removeprefix("refs/heads/")
        found = pattern.match(recorded.get(path.resolve(), branch))
        if found and path.is_dir():
            out.append((found.group(1).upper(), path, facts.get("HEAD", "")))
    return sorted(out, key=lambda tree: number(tree[0]))


def merges(cfg: config.Config, tasks: dict[str, dict]) -> dict[str, str]:
    """Task id -> the newest commit that brought its work to the base branch, for `tasks`.

    A merge subject names the task. In a project with a separate workflow repository it does not:
    there telemetry and the task's own note hold the commit.
    """
    try:
        base = config.worker_base(cfg)
    except RuntimeError as err:
        raise Unknown(str(err)) from None
    code, text = git(cfg.root, "log", "--first-parent", "--format=%H %s", base, "--")
    if code:
        raise Unknown(f"git cannot read {base}: {text}")
    log = [line.partition(" ")[::2] for line in text.splitlines()]
    subject = settings.load(cfg).merge_re
    try:
        outcomes = store.resolve(cfg).load(store.OUTCOMES)
    except (adapter.AdapterError, OSError, ValueError):
        outcomes = {}  # git and the board still answer for most projects
    found = {}
    for key, task in tasks.items():
        names_it = re.compile(subject.replace("{id}", re.escape(key)), re.I)
        commit = next((c for c, s in log if names_it.search(s)), None)
        if commit is None:
            noted = SHIPPED.findall(task.get("body") or "")
            noted.append(str((outcomes.get(f"{key}:merged") or {}).get("value")))
            commit = next((c for c in noted if COMMIT.fullmatch(c) and on(cfg, c, base)), None)
        if commit:
            found[key] = commit
    return found


def on(cfg: config.Config, commit: str, target: str) -> bool:
    return not git(cfg.root, "merge-base", "--is-ancestor", commit, target)[0]


def landed(cfg: config.Config, head: str, merge: str) -> bool:
    """Whether `merge` brought `head` in. A worker launched after it starts from the base branch,
    so its HEAD is on the base branch too, but not on the side that was merged."""
    side = f"{merge}^2"
    if git(cfg.root, "rev-parse", "--verify", "-q", side)[0]:
        side = merge  # a fast-forward has no second parent
    return on(cfg, head, side)


def is_complete(text: str) -> bool:
    return brief.marker_problem(text) is None


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def name_of(title: str) -> str:
    """A title without its roadmap id, for comparing."""
    return re.sub(r"^\[[^\]]*\]\s*", "", title).strip().casefold()


def unfiled(text: str, source: str, known: list[dict]) -> tuple[list[str], int]:
    """(the handoff's follow-ups that are not on the board, how many it names).

    A roadmap id alone proves nothing: two workers can pick the same free one.
    """
    section = brief.handoff_section(text, "Follow-ups") or ""
    titles = [item["title"] for _, item in followups.parse(section)]
    titles = [title for title in titles if not NOTHING.match(title)]
    names = {name_of(task["title"]) for task in known}
    from_here = re.compile(rf"Follow-up from {re.escape(source)}\b", re.I)
    ids = {roadmap_id(t["title"]) for t in known if from_here.search(t.get("body") or "")}
    left = [
        title
        for title in titles
        if name_of(title) not in names and (roadmap_id(title) or "") not in ids
    ]
    return left, len(titles)


def follow_up_steps(cfg: config.Config, tasks: dict[str, dict], files: list[Path]) -> list[dict]:
    out, known = [], None
    for path in files:
        named = re.match(rf"({re.escape(cfg.prefix)}-\d+)-", path.name, re.I)
        text = read(path)
        source = (named.group(1) if named else followups.source_task(text) or "").upper()
        if source not in tasks or not is_complete(text):
            continue
        if not unfiled(text, source, [])[0]:
            continue
        if known is None:  # drafts too, and only when there is something to compare
            known = list(board.load(cfg, include_drafts=True).values())
        left, count = unfiled(text, source, known)
        if not left:
            continue
        shown = ", ".join(f"[{roadmap_id(t)}]" if roadmap_id(t) else t for t in left)
        # `followups` files a handoff whole or not at all.
        partly = " (first delete the filed bullets there)" if len(left) < count else ""
        where = path.relative_to(cfg.root) if path.is_relative_to(cfg.root) else path
        command = f"{cfg.cli} followups {shlex.quote(str(where))}"
        out.append(step("follow-ups", source, f"follow-ups not filed: {shown}{partly}", command))
    return sorted(out, key=lambda s: number(s["task"]))


def steps(cfg: config.Config, everything: dict[str, dict], files: list[Path]) -> list[dict]:
    """Every owed step. `everything` is the board, `files` the handoffs to read for follow-ups."""
    tasks = {
        key: t
        for key, t in everything.items()
        if t.get("status") != "Done" and not t.get("archived")
    }
    trees = [tree for tree in worker_trees(cfg) if tree[0] in tasks]
    merged = merges(cfg, tasks)
    waiting = [t for t in trees if t[0] not in merged or not landed(cfg, t[2], merged[t[0]])]
    finish = f"{cfg.cli} worker finish"
    unclaimed, handoffs, closing = [], [], []
    for key, path, _head in waiting:
        if tasks[key].get("status") == "To Do":
            claim = f'{cfg.cli} backlog task edit {key} -s "In Progress" -a @{agent_name(key)}'
            unclaimed.append(step("unclaimed", key, UNCLAIMED, claim))
        if is_complete(read(path / "reports" / f"{key.lower()}-handoff.md")):
            reason = "handoff complete, not merged"
            handoffs.append(step("handoff", key, reason, f"{finish} {key}"))
    in_flight, with_tree = {t[0] for t in waiting}, {t[0] for t in trees}
    for key in sorted(merged, key=number):
        if key in in_flight:
            continue
        if key in with_tree or worker_linked.load(cfg, key):
            closing.append(step("merged", key, "merged, not closed out", f"{finish} {key}"))
        else:
            done = f"{cfg.cli} backlog task edit {key} -s Done && {cfg.cli} worker commit {key}"
            closing.append(
                step("merged", key, "merged, not Done (first: criteria, Final Summary)", done)
            )
    return unclaimed + handoffs + follow_up_steps(cfg, tasks, files) + closing


def agent_name(task: str) -> str:
    """The name launch gives a worker unless AGENT_NAME said otherwise."""
    return task.lower().replace("-", "")


def collect(cfg: config.Config, everything: dict[str, dict], files: list[Path]) -> list[dict]:
    """`steps`, with anything unreadable raised as Unknown."""
    try:
        return steps(cfg, everything, files)
    except (adapter.AdapterError, OSError, subprocess.SubprocessError, KeyError, TypeError) as err:
        raise Unknown(str(err)) from None
