"""What launch records about a sandboxed worker, outside every path that worker can write.

A sandboxed Claude worker commits on a detached HEAD, because its sandbox may not move any ref
(RV-343). So `git worktree list` no longer names its branch. The record does: one folder per worker
in the main checkout's ignored `reports/workers/`, with the settings file the agent was started
with. `tip` is the commit the coordinator side last put the branch on; `sync` moves it on.
"""

import contextlib
import json
import os
import shutil
import stat
import subprocess
import tempfile
from pathlib import Path

from . import cpu_share

FOLDER = "reports/workers"
RECORD, SETTINGS = "worker.json", "settings.json"
AGENT = "agent.json"  # the headless launcher's process record, for any worker (headless.py)
# Before a worktree's diff is read, git must not look for changes inside its submodules: it would
# run a command from the nested repository's own config, which the worker can write.
IGNORE = "--ignore-submodules=dirty"
# The content of the held `commondir`: the folder it is in. Measured, and not to be respelled:
# libgit2 finds no repository with ".", and Claude Code 2.1.357 moves "../.git" away.
HELD = b"./.\n"
KEYS = ("task", "branch", "worktree", "tip")
# How long the project's setup may take in a new worktree, and all of `ravdo worker prepare`.
SETUP_SECONDS = 900
PREPARE_SECONDS = SETUP_SECONDS + 60


class Refused(Exception):
    """The worktree, its branch or the shared git directory is not as launch left it."""


def git(cwd: Path, *args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(
            ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False, timeout=60
        )
    except (OSError, subprocess.SubprocessError) as err:
        return 1, str(err)
    return done.returncode, (done.stdout if not done.returncode else done.stderr).strip()


def main_checkout(root: Path) -> Path:
    """The main checkout of `root`'s repository, so every linked worktree shares one state."""
    code, text = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    common = Path(text) if not code and text else None
    return common.parent if common is not None and common.name == ".git" else root


def folder(root: Path, branch: str) -> Path:
    return main_checkout(root) / FOLDER / branch.replace("/", "-")


def save(root: Path, record: dict, name: str = RECORD) -> None:
    where = folder(root, record["branch"])
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    partial = where / f"{name}.partial"
    partial.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    partial.replace(where / name)


def records(root: Path, name: str = RECORD, keys: tuple = KEYS) -> list[dict]:
    """Every readable record; a damaged one is skipped, so its worker counts as unknown."""
    out = []
    for path in sorted((main_checkout(root) / FOLDER).glob(f"*/{name}")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in keys):
            out.append(data)
    return out


def for_worktree(root: Path, path: Path) -> dict | None:
    """The record of the worker whose worktree is `path` or holds it."""
    return _holding(records(root), path)


def save_agent(root: Path, agent: dict) -> None:
    save(root, agent, AGENT)


def agent(root: Path, path: Path) -> dict | None:
    """The headless process record of the worker in the worktree `path`; None for any other."""
    return _holding(records(root, AGENT, ("worker", "branch", "worktree")), path)


def _holding(found: list[dict], path: Path) -> dict | None:
    here = Path(path).resolve()
    for record in found:
        tree = Path(record["worktree"]).resolve()
        if here == tree or tree in here.parents:
            return record
    return None


def register(root: Path, record: dict) -> None:
    """Hold `commondir` and save a new worker's record, in one step for a `forget` meanwhile."""
    with locked(root):
        hold_commondir(root)
        save(root, record)


def forget(root: Path, record: dict) -> None:
    """Drop the record, the settings file and the worker's own temp folder. Its agent has ended."""
    tmp = record.get("tmp")
    if isinstance(tmp, str) and Path(tmp).name.startswith("ravdo-"):
        shutil.rmtree(tmp, ignore_errors=True)
    drop(root, record["branch"])


def drop(root: Path, branch: str) -> None:
    """Remove a worker's folder, if it has one, and what is held only while workers live."""
    if not folder(root, branch).is_dir():
        return
    with locked(root):
        shutil.rmtree(folder(root, branch), ignore_errors=True)
        # Any folder left, a damaged record's too, may be a live worker's.
        if not any(p.is_dir() for p in (main_checkout(root) / FOLDER).glob("*")):
            release_commondir(root)


@contextlib.contextmanager
def locked(root: Path):
    where = main_checkout(root) / FOLDER
    where.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = cpu_share.lock(where / ".lock", wait=True) if cpu_share.fcntl is not None else None
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


def shared_git_dir(root: Path) -> Path | None:
    """The shared git directory by plain file reads: no git runs before `guard` has looked."""
    start = root.resolve()
    dot = next((d / ".git" for d in (start, *start.parents) if (d / ".git").exists()), None)
    if dot is None or dot.is_dir():
        return dot
    try:
        own = Path(dot.read_text(encoding="utf-8").strip().removeprefix("gitdir: "))
    except (OSError, ValueError):
        return None
    own = (dot.parent / own).resolve()
    return own.parent.parent if own.parent.name == "worktrees" else own


def harmless(path: Path) -> bool | None:
    """Whether `path` is a regular file with exactly HELD; None when nothing is there."""
    try:
        info = path.lstat()
        same_size = stat.S_ISREG(info.st_mode) and info.st_size == len(HELD)
        return same_size and path.read_bytes() == HELD
    except FileNotFoundError:
        return None


def hold_commondir(root: Path) -> None:
    """Put a harmless `commondir` in the shared git directory, for the sandbox to deny.

    Git reads its config, and so commands to run, from the folder that file names. A worker can
    create new names at the top of that directory, but not touch a file that is there and denied.
    """
    common = shared_git_dir(root)
    if common is None:
        raise Refused(f"no git directory found for {root}")
    if harmless(common / "commondir") is None:
        # Linked in whole: git fails on an empty one. Made where no worker can write.
        info = common / "objects" / "info"
        info.mkdir(exist_ok=True)
        fd, partial = tempfile.mkstemp(prefix="ravdo-", dir=info)
        try:
            with os.fdopen(fd, "wb") as fh:
                os.fchmod(fd, 0o644)  # git run by another user must be able to read it
                fh.write(HELD)
            with contextlib.suppress(FileExistsError):  # then guard judges what is there
                os.link(partial, common / "commondir")
        finally:
            os.unlink(partial)
    guard(root)


def release_commondir(root: Path) -> None:
    """Remove the harmless file; not while a worker lives, or its sandbox leaves an empty one."""
    common = shared_git_dir(root)
    if common is not None and harmless(common / "commondir"):
        (common / "commondir").unlink(missing_ok=True)


def guard(root: Path) -> None:
    """Refuse to run git when the shared git directory's `commondir` is not the harmless one."""
    common = shared_git_dir(root)
    if common is not None and harmless(common / "commondir") is False:
        raise Refused(
            f"{common / 'commondir'} is not what ravdo puts there: it can redirect git to another "
            "folder's config, which can run commands. Run no git command in this repository. Read "
            f"it, then make it a plain file with the one line `{HELD.decode().strip()}` (or delete "
            "it when no worker is running)"
        )


def detached_head(wt: Path) -> str:
    """The worktree's commit. A HEAD on a branch is refused: a commit or a rebase run there
    outside the sandbox would move that branch, and the worker can write the HEAD file."""
    code, ref = git(wt, "symbolic-ref", "-q", "HEAD")
    if not code:
        raise Refused(
            f"HEAD in {wt} points at {ref}, but launch left it detached. See what the worker did, "
            f"then run `git -C {wt} checkout --detach <commit>`"
        )
    code, head = git(wt, "rev-parse", "--verify", "HEAD^{commit}")
    if code:
        raise Refused(f"cannot read HEAD in {wt}: {head}")
    return head


def move(root: Path, record: dict, new: str) -> None:
    """Put the branch on `new`, only from where the record says it is."""
    ref = f"refs/heads/{record['branch']}"
    code, text = git(root, "update-ref", "-m", "ravdo: worker HEAD", ref, new, record["tip"])
    if code:
        raise Refused(f"could not move {record['branch']}: {text}")
    record["tip"] = new
    save(root, record)


def sync(root: Path, wt: Path) -> dict | None:
    """Fast-forward the worker's branch to its detached HEAD; None for a worker on a branch."""
    record = for_worktree(root, wt)
    if record is None:
        return None
    branch, tip = record["branch"], record["tip"]
    head = detached_head(wt)
    code, now = git(root, "rev-parse", "--verify", f"refs/heads/{branch}")
    if code or now not in (tip, head):
        raise Refused(
            f"{branch} moved since ravdo last set it ({tip[:12]}, now "
            f"{now[:12] if not code else 'gone'}); put it back or merge by hand"
        )
    if git(root, "merge-base", "--is-ancestor", tip, head)[0]:
        raise Refused(
            f"{head[:12]} in {wt} is not a fast-forward of {branch} ({tip[:12]}): the worker "
            "rewrote history that was already on the branch. Only `worker refresh` may do that; "
            "read the commits and move the branch by hand"
        )
    if now != head:
        move(root, record, head)
    elif tip != head:  # stopped between the ref and the record last time
        record["tip"] = head
        save(root, record)
    return record
