"""Outcomes git can answer, derived at harvest time: merged, post-merge fixes, merge shape.

Derived records carry source "auto" and hold commit ids, counts and labels, never paths. A
signal whose current record came from the coordinator (or a legacy "manual" record) is never
replaced; one that came from git (legacy source "git") is updated as history grows.
"""

import re

from . import store
from .settings import Settings, git, label

AUTO, COORDINATOR = "auto", "coordinator"
DERIVED_SOURCES = (AUTO, "git")  # "git" is the pre-RV-82 name for auto


def outcome_record(task: str, signal: str, value, source: str = COORDINATOR, **extra) -> dict:
    rec = {
        "id": f"{task}:{signal}",
        "kind": "outcome",
        "task": task,
        "signal": signal,
        "value": value,
        "source": source,
        "at": store.now(),
    }
    rec.update(extra)
    return rec


def put(db: store.AdapterStore, current: dict, task: str, signal: str, value) -> None:
    """Write a derived value unless a coordinator owns the signal or nothing changed."""
    old = current.get(f"{task}:{signal}")
    if old and old.get("source") not in DERIVED_SOURCES:
        return
    if old and old.get("source") == AUTO and old.get("value") == value:
        return
    db.append(store.OUTCOMES, outcome_record(task, signal, value, AUTO))


COUNTS = ("corrections", "check_failures")  # what ravdo counts itself while a slice runs


def start_counts(db: store.AdapterStore, task: str) -> None:
    """Zero each count that has no record: without one, nothing says that nobody counted."""
    current = db.load(store.OUTCOMES)
    for signal in COUNTS:
        if f"{task}:{signal}" not in current:
            put(db, current, task, signal, 0)


def count(db: store.AdapterStore, task: str, signal: str) -> None:
    """Add one, unless the coordinator recorded a number."""
    current = db.load(store.OUTCOMES)
    old = current.get(f"{task}:{signal}", {}).get("value")
    put(db, current, task, signal, (old if isinstance(old, int) else 0) + 1)


def history(cfg: Settings) -> list[tuple[str, str]]:
    """(commit id, subject) on the base branch's first-parent line, oldest first.

    First parent keeps a worker's own "Merge main into feat/..." commits out of the search.
    """
    if not cfg.base_branch:  # git would read an empty name in a range as HEAD
        return []
    out = git(cfg.root, "log", "--first-parent", "--reverse", cfg.base_branch, "--format=%H %s")
    return [split(line) for line in out.splitlines()]


def split(line: str) -> tuple[str, str]:
    commit, _, subject = line.partition(" ")
    return commit, subject


def merge_shape(cfg: Settings, commit: str) -> tuple[list[str], int]:
    """Subsystem labels and hotspot count of a commit against its first parent."""
    out = git(cfg.root, "diff", "--name-only", f"{commit}^1", commit)
    files = [f for f in out.splitlines() if f]
    names = sorted(
        n
        for n, prefixes in cfg.subsystems.items()
        if any(f.startswith(tuple(prefixes)) for f in files)
    )
    return [label(n) for n in names], sum(f in cfg.hotspots for f in files)


def task_outcomes(
    cfg: Settings, db: store.AdapterStore, current: dict, task: str, log: list
) -> None:
    def pat(p: str) -> re.Pattern:
        return re.compile(p.replace("{id}", re.escape(task)), re.I)

    merge, done, ref = pat(cfg.merge_re), pat(cfg.done_re), pat(r"\b{id}\b")
    fix = re.compile(cfg.fix_re, re.I)
    if any(merge.search(s) or done.search(s) for _, s in log):
        put(db, current, task, "accepted", True)
    at = next((i for i, (_, s) in enumerate(log) if merge.search(s)), None)
    if at is None:
        return  # not merged yet: no regression can be claimed either way
    commit = log[at][0]
    subsystems, hotspots = merge_shape(cfg, commit)
    after = git(cfg.root, "log", f"{commit}..{cfg.base_branch}", "--format=%s").splitlines()
    fixes = sum(bool(ref.search(s) and fix.search(s)) for s in after)
    for signal, value in (
        ("merged", commit),
        ("merge_subsystems", subsystems),
        ("merge_hotspots", hotspots),
        ("post_merge_fixes", fixes),
        ("regression", fixes > 0),
    ):
        put(db, current, task, signal, value)


def run(cfg: Settings, db: store.AdapterStore, tasks) -> None:
    log = history(cfg)
    current = db.load(store.OUTCOMES)  # once: each task writes only its own ids
    for task in sorted(tasks):
        task_outcomes(cfg, db, current, task, log)
