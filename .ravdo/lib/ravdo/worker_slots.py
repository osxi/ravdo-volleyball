"""Which workers hold a slot of `policy.max_workers` and `policy.max_codex`.

A worker is a linked worktree on a task branch whose agent may still work. Nothing is counted up
or down: every launch asks git for the worktrees and the monitor about their agents, so a removed
worktree or an ended agent frees its slot by itself. Launch only notes each worker's agent name and
provider, in the main checkout's ignored `reports/slots/`.
"""

import json
import re
import sys
from pathlib import Path
from typing import NamedTuple

from . import adapter, config, launcher, monitor, worker_state

FOLDER = "reports/slots"  # not reports/workers/, where every folder counts as a live worker
UNKNOWN = "liveness unknown"


class Worker(NamedTuple):
    task: str
    name: str
    kind: str
    branch: str
    path: Path
    detached: str  # the commit of a detached HEAD, else ""
    own: bool  # has its own process record, so it shares no agent with another of its name


def _note_path(cfg: config.Config, branch: str) -> Path:
    main = worker_state.main_checkout(cfg.root)
    return main / FOLDER / f"{branch.replace('/', '-')}.json"


def note(cfg: config.Config, branch: str, name: str, kind: str) -> None:
    """Remember who works on `branch`: an AGENT_NAME cannot be told from the worktree."""
    path = _note_path(cfg, branch)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"name": name, "kind": kind}), encoding="utf-8")
    except OSError as err:
        print(f"ravdo: worker: could not note the worker's name: {err}", file=sys.stderr)


def note_launch(cfg: config.Config, branch: str, name: str, kind: str) -> None:
    """Before the launcher runs, so a launch that stops halfway is still known by its name. Not
    when a worktree already has the branch: that worker keeps its own, and the launch will fail."""
    if all(w.branch != branch for w in workers(cfg)):
        note(cfg, branch, name, kind)


def forget(cfg: config.Config, branch: str) -> None:
    _note_path(cfg, branch).unlink(missing_ok=True)


def _noted(cfg: config.Config, branch: str) -> dict:
    try:
        data = json.loads(_note_path(cfg, branch).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def workers(cfg: config.Config) -> list[Worker]:
    """One per linked worktree on a task branch, whether or not its agent still runs."""
    from .worker import is_codex_worktree  # worker imports this module

    code, text = worker_state.git(cfg.root, "worktree", "list", "--porcelain")
    if code:
        return []
    # A sandboxed worker's HEAD is detached: launch's record names its branch.
    recorded = {Path(r["worktree"]).resolve(): r["branch"] for r in worker_state.records(cfg.root)}
    low = cfg.prefix.lower()
    pattern = re.compile(rf"feat/{re.escape(low)}-(\d+)(?:-|$)")
    found = []
    for block in text.split("\n\n")[1:]:  # the first is the main checkout
        facts = dict(line.partition(" ")[::2] for line in block.splitlines())
        path = Path(facts.get("worktree", ""))
        if "worktree" not in facts or not path.is_dir():
            continue
        path = path.resolve()
        branch = recorded.get(path) or facts.get("branch", "").removeprefix("refs/heads/")
        match = pattern.match(branch)
        if not match:
            continue
        headless = worker_state.agent(cfg.root, path) or {}
        noted = _noted(cfg, branch)
        kind = headless.get("kind") or noted.get("kind")
        found.append(
            Worker(
                task=f"{cfg.prefix}-{match[1]}",
                name=headless.get("worker") or noted.get("name") or f"{low}{match[1]}",
                kind=kind or ("codex" if is_codex_worktree(path) else "claude"),
                branch=branch,
                path=path,
                detached="" if "branch" in facts else facts.get("HEAD", ""),
                own=bool(headless),
            )
        )
    return found


def probe(cfg: config.Config, worker: Worker) -> tuple[str, str]:
    """(the monitor's status, ""), or (UNKNOWN, why) when nothing can tell."""
    try:
        picked, _ = launcher.choice(cfg, worker.path)
        if cfg.get("worker", "monitor") is None and picked not in launcher.BUNDLED:
            # The fallback monitor would call another launcher's workers gone.
            return UNKNOWN, f"launcher {picked} has no [worker] monitor to ask"
        req = {"worker": worker.name, "worktree": str(worker.path)}
        return monitor.resolve(cfg, worker.path).call("status", payload=req)["status"], ""
    except (adapter.AdapterError, OSError, RuntimeError, ValueError) as err:
        return UNKNOWN, str(err)


def holding(cfg: config.Config, worker: Worker) -> tuple[str, str] | None:
    """probe()'s answer while the worker holds its slot; None once it is free: its agent is gone,
    or waits over a finished handoff. A working agent holds it whatever the handoff says, because
    a correction round starts with the old one."""
    from .worker import last_line

    status, why = probe(cfg, worker)
    handoff = worker.path / "reports" / f"{worker.task.lower()}-handoff.md"
    if status == "gone":
        return None
    if status in ("idle", "done") and last_line(handoff) == "HANDOFF COMPLETE":
        return None
    return status, why


def _freeing(worker: Worker, why: str) -> str:
    """For a worker nothing can probe: the commands that free its slot by hand."""
    commands = f"`git worktree remove {worker.path}`"
    if worker.detached:  # its commits are on no branch until the coordinator moves it
        keep = f"`git branch {worker.branch}-kept {worker.detached[:12]}`"
        commands = f"{keep} (keeps its commits), then {commands}"
    return (
        f"\n  {worker.name}: cannot tell whether it runs: {why}\n"
        f"  Once its agent has ended, free the slot with {commands}."
    )


def refusal(cfg: config.Config, kind: str) -> str | None:
    """Why one more `kind` worker would be above a limit; None when it fits."""
    found = workers(cfg)
    limits = [("max_workers", found)]
    if kind == "codex":
        limits.append(("max_codex", [w for w in found if w.kind == "codex"]))
    asked: dict[Path, tuple[str, str] | None] = {}
    for key, candidates in limits:
        limit = cfg.get("policy", key)
        if len(candidates) < limit:  # no need to probe
            continue
        live = {}  # a named agent is one, however many worktrees; a headless process is its own
        for worker in candidates:
            if worker.path not in asked:
                asked[worker.path] = holding(cfg, worker)
            if asked[worker.path]:
                one = worker.path if worker.own else worker.name
                live.setdefault(one, (worker, *asked[worker.path]))
        if len(live) < limit:
            continue
        if not live:
            return f"policy.{key} is {limit}, so no such worker may be launched"
        listed = ", ".join(f"{w.name} ({w.task}, {w.kind}, {s})" for w, s, _ in live.values())
        count = f"{len(live)} worker{'s hold' if len(live) > 1 else ' holds'} a slot"
        unknown = "".join(_freeing(w, why) for w, s, why in live.values() if s == UNKNOWN)
        other = " Launch a Claude worker instead, or wait." if key == "max_codex" else ""
        return (
            f"{count} and policy.{key} is {limit}: {listed}. Nothing was created. A slot frees "
            "when a worker's agent ends or waits over a finished handoff; "
            f"`{cfg.cli} worker finish <ID>` closes a reviewed one.{other}{unknown}"
        )
    return None
