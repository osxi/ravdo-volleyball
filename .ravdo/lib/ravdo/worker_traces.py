"""What a worker command may have changed in the shared git files while it ran (RV-364).

The sandbox holds `HEAD`, `index` and `packed-refs` only until git in the main checkout replaces
them; a worker command that is already running can write them from then on. Folders stay held, so
what is compared with is out of its reach: git's own logs in `.git/logs`, the tags recorded at
launch, and the files of the main checkout. A finding is a warning, never a refusal: a person can
also cause one, for example by editing a file after staging it.
"""

import hashlib
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path

from . import worker_state

TAGS = "tags.json"  # beside the worker's record
LOOK_AGAIN_SECONDS = 0.3  # git writes a ref and its log one after the other
SHOWN = 5
# How git logs in logs/HEAD the branch it put HEAD on.
SWITCHED = re.compile(
    r"\t(?:checkout: moving from \S+ to |Branch: renamed \S+ to refs/heads/"
    r"|rebase.*: returning to refs/heads/)(\S+)$"
)


def git(where: list[str], *args: str) -> str | None:
    """Output with file names of any bytes; None when git fails."""
    try:
        done = subprocess.run(["git", *where, *args], capture_output=True, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return None if done.returncode else os.fsdecode(done.stdout)


def refs(common: Path) -> dict[str, tuple[str, str]] | None:
    """Every ref of the main checkout: its object and, for a symbolic one, its target."""
    form = "--format=%(refname)%00%(objectname)%00%(symref)"
    text = git([f"--git-dir={common}"], "for-each-ref", form)
    if text is None:
        return None
    rows = (line.split("\0") for line in text.split("\n") if line)
    return {name: (oid, target) for name, oid, target in rows}


def tags(root: Path) -> dict[str, str]:
    common = worker_state.shared_git_dir(root)
    found = (refs(common) if common else None) or {}
    return {name: oid for name, (oid, _) in found.items() if name.startswith("refs/tags/")}


def record_tags(root: Path, branch: str) -> None:
    """Git keeps no log for a tag, so launch records where each one is."""
    worker_state.save(root, {"branch": branch, "tags": tags(root)}, TAGS)


def log_lines(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [line for line in text.split("\n") if line]


def logged(path: Path) -> str | None:
    """The object the last log entry put the ref on; None when there is no entry to judge by."""
    lines = log_lines(path)
    parts = lines[-1].split(" ", 2) if lines else []
    return parts[1] if len(parts) == 3 and parts[1].strip("0") else None


def moved(name: str, was: str, now: str | None, source: str) -> str:
    return (
        f"{name} is {'at ' + now if now else 'gone'}, but {source} has it at {was}. "
        f"To put it back: git update-ref {name} {was}"
    )


def ref_changes(root: Path, common: Path, found: dict) -> list[str]:
    out = []
    logs = common / "logs"
    for path in sorted(p for p in (logs / "refs").rglob("*") if p.is_file()):
        name, was = path.relative_to(logs).as_posix(), logged(path)
        now, target = found.get(name, (None, ""))
        if was and not target and now != was:
            out.append(moved(name, was, now, "git's log"))
    saved = [r.get("tags") for r in worker_state.records(root, TAGS, ("branch",))]
    launches = [tags for tags in saved if isinstance(tags, dict)]
    for name in sorted({name for tags in launches for name in tags}):
        now = found.get(name, (None, ""))[0]
        known = [tags.get(name) for tags in launches]
        # A tag you moved on purpose is no finding once a later launch has recorded it.
        if now not in known and not (common / "logs" / name).exists():
            out.append(moved(name, next(filter(None, known)), now, "the record made at launch"))
    return out


def head_changes(common: Path) -> list[str]:
    where = [f"--git-dir={common}"]
    lines = log_lines(common / "logs" / "HEAD")
    if not lines:
        return []
    on = (git(where, "symbolic-ref", "-q", "HEAD") or "").strip()
    switched = next((m[1] for m in map(SWITCHED.search, reversed(lines)) if m), None)
    if on and switched:
        want = f"refs/heads/{switched}"
        if on == want:
            return []
        return [
            f"HEAD of the main checkout is on {on!r}, but git's log last switched to {want}. "
            f"To put it back: git symbolic-ref HEAD {want}"
        ]
    now = (git(where, "rev-parse", "-q", "--verify", "HEAD^{commit}") or "").strip()
    was = logged(common / "logs" / "HEAD")
    if was is None or now == was:
        return []
    at = f"{now or 'no commit'}{f' on {on!r}' if on else ''}"
    return [f"HEAD of the main checkout is at {at}, but git's log has it at {was}"]


def on_disk(top: Path, path: str) -> tuple[str, str] | None:
    """Mode and object of a main checkout file as `git add` would stage it; None if it cannot be.

    The path is from an index a worker may have written: it must not lead git out of the checkout,
    to a folder of the worker's or a pipe that never ends.
    """
    parts = path.split("/")
    if not all(parts) or {".", "..", ".git"} & set(parts):
        return None
    file = top / path
    try:
        if file.parent.resolve() != top.resolve().joinpath(*parts[:-1]):  # through a link
            return None
        info = file.lstat()
        if stat.S_ISLNK(info.st_mode):
            target = os.fsencode(os.readlink(file))
            form = (git(["-C", str(top)], "rev-parse", "--show-object-format") or "sha1").strip()
            return "120000", hashlib.new(form, b"blob %d\0" % len(target) + target).hexdigest()
    except OSError:
        return None
    if stat.S_ISDIR(info.st_mode):  # a submodule
        if not (file / ".git").exists():
            return None
        return "160000", (git(["-C", str(file)], "rev-parse", "HEAD") or "").strip()
    if not stat.S_ISREG(info.st_mode):
        return None
    mode = "100755" if info.st_mode & stat.S_IXUSR else "100644"
    return mode, (git(["-C", str(top)], "hash-object", "--", path) or "").strip()


def index_changes(common: Path) -> list[str]:
    """Staged content that the main checkout's files do not have, so `git add` did not stage it."""
    top = common.parent
    where = ["-C", str(top)]
    if common.name != ".git" or git(where, "rev-parse", "-q", "--verify", "HEAD^{commit}") is None:
        return []
    text = git(
        where, "diff-index", "--cached", "--raw", "--no-abbrev", "--no-renames", "-z", "HEAD"
    )
    if text is None:
        return [f"git cannot read {common / 'index'}. To make it anew: delete it, then git reset"]
    fields = text.split("\0")
    odd = []
    for meta, path in zip(fields[::2], fields[1::2], strict=False):
        _, mode, _, oid, status = meta.split(" ")
        staged = None if status == "D" else (mode, oid)
        if status != "U" and staged != on_disk(top, path):  # U: a merge with conflicts
            odd.append(path)
    if not odd:
        return []
    more = f" and {len(odd) - SHOWN} more" if len(odd) > SHOWN else ""
    return [
        "the main checkout has staged content that differs from its files: "
        f"{', '.join(map(ascii, odd[:SHOWN]))}{more}. Read git diff --cached before you commit; "
        "to unstage: git reset -- <file>"
    ]


def look(root: Path) -> list[str]:
    common = worker_state.shared_git_dir(root)
    if common is None:
        return []
    found = refs(common)
    if found is None:
        return [f"git cannot read the refs in {common}; look at its HEAD and packed-refs"]
    return [*ref_changes(root, common, found), *head_changes(common), *index_changes(common)]


def changes(root: Path) -> list[str]:
    """One line per finding, only while a sandboxed worker is recorded."""
    common = worker_state.shared_git_dir(root)
    main = common.parent if common is not None and common.name == ".git" else root
    # Plain file reads first: a project without such workers gets no extra git run.
    if not any((main / worker_state.FOLDER).glob(f"*/{worker_state.RECORD}")):
        return []
    if not worker_state.records(root):
        return []
    first = look(root)
    if not first:
        return []
    time.sleep(LOOK_AGAIN_SECONDS)
    return [line for line in look(root) if line in first]


def warn(root: Path) -> None:
    try:
        found = changes(root)
    except (OSError, ValueError) as err:  # said, and the command goes on
        print(f"ravdo: worker: could not check the shared git files: {err}", file=sys.stderr)
        return
    for line in found:
        print(
            f"ravdo: worker: WARNING: {line}. If you did not do this, a worker command did "
            "(.ravdo/docs/process/worker-sandbox.md, Changes to the shared git files)",
            file=sys.stderr,
        )
