"""What a wave needs when the workflow is a second repository (ADR-0009 points 5 to 7).

The code repository gets the merge, with a message that says nothing about the workflow. The
workflow repository gets the claim and the board and records commits. `worker finish` can stop
between the two, so it keeps a record of the closed worker in the main checkout's ignored
`reports/finish/` until both are done; with it a second run does only what is left.
"""

import contextlib
import json
from pathlib import Path

from . import config, worker_state
from .worker_state import git

# Fixed on purpose: the task's title and the branch name are the workflow's.
MERGE_SUBJECT = "Merge finished work"
# --no-log: with the user's merge.log setting git adds the branch name to the message.
MERGE = ("merge", "--no-ff", "--no-log", "-m", MERGE_SUBJECT)
NO_NAMES = (
    "leave the task id and the branch name out of commit messages in this repository; agent "
    "attribution lines stay"
)
FOLDER = "reports/finish"  # not in reports/workers/, where every folder counts as a live worker
KEYS = ("task", "branch", "worktree", "commit")


def problem(cfg: config.Config) -> str | None:
    """Why the workflow folder cannot take the board's commits; None when it can."""
    if not cfg.linked:
        return None
    where = f"the workflow folder {cfg.workflow}"
    ask = ("rev-parse", "--path-format=absolute", "--git-common-dir")
    code, common = git(cfg.workflow, *ask)
    if code:
        return f"{where} is not in a git repository; its board and records are committed there"
    if git(cfg.root, *ask)[1] == common:
        return f"{where} is in the code repository; it must be a clone of its own"
    if git(cfg.workflow, "symbolic-ref", "-q", "HEAD")[0]:
        return f"{where} is on no branch (detached HEAD); switch it to its main branch"
    return None


def contract(cfg: config.Config) -> str:
    """The worker contract's lines for a linked project; "" for any other."""
    if not cfg.linked:
        return ""
    return (
        f"\nThe board and the decision records are in another repository, {cfg.workflow}: read "
        "them there and do not write there. Nothing in this repository may point to them. "
        f"{NO_NAMES[0].upper()}{NO_NAMES[1:]}."
    )


def shipped_in(cfg: config.Config, branch: str) -> str:
    """The commit that brought `branch` to the checked-out one: the merge, also when more commits
    followed it. The branch must be merged."""
    found = ""
    listed = git(cfg.root, "rev-list", "--first-parent", f"{branch}..HEAD")[1]
    for commit in listed.split():  # newest first
        if git(cfg.root, "merge-base", "--is-ancestor", branch, commit)[0]:
            break
        found = commit
    return found or git(cfg.root, "rev-parse", f"{branch}^{{commit}}")[1]


def _path(cfg: config.Config, task: str) -> Path:
    return worker_state.main_checkout(cfg.root) / FOLDER / f"{task.lower()}.json"


def save(cfg: config.Config, record: dict) -> None:
    path = _path(cfg, record["task"])
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def load(cfg: config.Config, task: str) -> dict | None:
    """The record of a `finish` or `close` that did not get to its end."""
    if not cfg.linked:
        return None
    try:
        data = json.loads(_path(cfg, task).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    good = isinstance(data, dict) and all(isinstance(data.get(key), str) for key in KEYS)
    return data if good else None


def clear(cfg: config.Config, task: str) -> None:
    path = _path(cfg, task)
    path.unlink(missing_ok=True)
    with contextlib.suppress(OSError):  # another task's record is still there
        path.parent.rmdir()
