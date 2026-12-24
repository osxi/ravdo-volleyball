"""A project in two repositories (ADR-0009 points 1, 2, 7 and 9).

`ravdo workflow external <path>` and `ravdo workflow internal` move the workflow's files and commit
in both repositories, `ravdo instructions` prints what the code repository's stubs point to, and the
`workflow` step of `check` guards that repository. A switch refuses before its first write, and one
that fails puts back what it changed. Git history is never rewritten.
"""

import contextlib
import os
import posixpath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

from . import (
    adapter,
    blocks,
    board_backend,
    config,
    docs_budget,
    init,
    install,
    lock,
    modules,
    pinned,
    record_links,
    records_store,
    recordshape,
    worker_linked,
    worker_state,
)

Refused = install.Refused
USAGE = "usage: ravdo workflow external <path> | internal"
SINCE_KEY = "ravdo.workflowSince"  # the commit a switch started from; older ids are history
DOCS = ("docs/process", "docs/product/vision.md")
TELEMETRY = "telemetry"
# The settings that name an adapter by name or, with a "/", by the path of its executable.
SELECTORS = (
    ("board", "backend"),
    ("records", "store"),
    ("check", "runner"),
    ("telemetry", "store"),
    ("worker", "launcher"),
    ("worker", "monitor"),
    ("worker", "notifier"),
    ("release", "adapter"),
)
OUT = "Move ravdo files out of this repository"
BACK = "Move ravdo files into this repository"
ADDED = "Add files from the code repository"
REMOVED = "Move files back to the code repository"
HISTORY_OUT = (
    "warning: Git history keeps the old copies: earlier commits of the code repository still hold "
    "these files. ravdo never rewrites history."
)
HISTORY_BACK = (
    "warning: Git history keeps the old copies: the workflow repository's history still holds "
    "these files, and from this commit the code repository's history does too."
)
PREAMBLE = """This project keeps its workflow in a separate repository: {path}
`ravdo.toml`, `backlog/`, `docs/records/`, `docs/process/` and `docs/product/vision.md` are there,
not in this checkout. Read them there, and never create or commit them here. Commit messages in this
repository leave out task ids and branch names.
"""


# --- what moves ---


def data_paths(cfg: config.Config) -> list[str]:
    """Where the board and the records store keep their files, as their adapters say."""
    out = []
    for found, fallback in ((board_backend, "backlog"), (records_store, "docs/records")):
        paths = found.resolve(cfg).capabilities(complete=False).get("paths", [fallback])
        if not isinstance(paths, list) or not all(recordshape.relative_path(p) for p in paths):
            raise Refused("an adapter's paths must be a list of project-relative paths")
        out += [posixpath.normpath(p) for p in paths]
    return out


def specs(cfg: config.Config, pin: bool) -> tuple[list[str], list[str]]:
    """(the files and folders that are the workflow, why some setting cannot move).

    A relative path in ravdo.toml is read from the workflow folder, so what it names moves too.
    With a `pin` for the framework so does its lock, which can name a private source.
    """
    out = [config.CONFIG_NAME, *DOCS, TELEMETRY, docs_budget.BASELINE, *data_paths(cfg)]
    if pin:
        out.append(lock.PATH)
    problems = []
    plugins_dir = cfg.get("plugins", "dir")
    named = [v for v in cfg.get("commands", "override", default={}).values() if v]
    for table, key in SELECTORS:
        value = cfg.get(table, key)
        if isinstance(value, str) and "/" in value:
            named.append(value)
    for value in [plugins_dir, *named]:
        if os.path.isabs(os.path.expanduser(value)):
            continue
        rel = posixpath.normpath(value)
        top = rel.split("/")[0]
        if top == "..":
            problems.append(f"ravdo.toml names {value!r}, a path outside the checkout")
        elif top in (".", ".ravdo", ".git"):
            problems.append(
                f"ravdo.toml names {value!r}, which the workflow folder would not have; "
                "name a file of the project, or a .ravdo adapter by its name"
            )
        elif value == plugins_dir or os.path.lexists(cfg.workflow / rel):
            out.append(rel)
    if "." in out or ".git" in out:
        problems.append("an adapter claims the whole project as its files")
    return list(dict.fromkeys(out)), problems


def listing(root: Path, *flags: str, paths: list[str]) -> list[str]:
    out = install.git(root, "--literal-pathspecs", "ls-files", "-z", *flags, "--", *paths).stdout
    return [p for p in out.split("\0") if p]


def plan(cfg: config.Config, src: Path, pin: bool) -> tuple[list[str], list[str], list[str]]:
    """(specs, files of `src` to move and commit, ignored data files to move)."""
    found, problems = specs(cfg, pin)
    for spec in found:
        if any((src / p).is_symlink() for p in PurePosixPath(spec).parents if p.name):
            problems.append(f"{spec} is reached through a link")
    listed = [
        p
        for p in listing(src, "-co", "--exclude-standard", paths=[*found, *init.ENTRY_FILES])
        if os.path.lexists(src / p)
    ]
    if pin and lock.PATH not in listed and (src / lock.PATH).is_file():
        listed.append(lock.PATH)  # git ignores it beside a pin; it goes where `upgrade` writes it
    data = [TELEMETRY, *data_paths(cfg)]
    ignored = [
        p
        for p in listing(src, "-o", "-i", "--exclude-standard", paths=data)
        if "__pycache__" not in p.split("/") and not p.endswith((".lock", ".pyc"))
    ]
    every = {*listed, *ignored}
    for rel in sorted(every):
        path = src / rel
        if path.is_symlink():
            target = os.readlink(path)
            aim = posixpath.normpath(posixpath.join(posixpath.dirname(rel), target))
            if os.path.isabs(target) or aim not in every:
                problems.append(f"{rel} is a link to {target}, which does not move with it")
        elif path.is_dir():
            problems.append(f"{rel} is a repository of its own")
    if problems:
        raise Refused("; ".join(problems))
    return found, sorted(listed), sorted(ignored)


# --- files as they are, and putting them back ---


def state(path: Path) -> tuple | None:
    """A file or link as it is; None when there is neither."""
    if path.is_symlink():
        return ("link", os.readlink(path))
    if path.is_file():
        return ("file", path.read_bytes(), stat.S_IMODE(path.stat().st_mode))
    return None


def same(a: tuple | None, b: tuple | None) -> bool:
    """Equal as git sees it: of the mode only the executable bit counts."""
    if a and b and a[0] == b[0] == "file":
        return a[1] == b[1] and bool(a[2] & stat.S_IXUSR) == bool(b[2] & stat.S_IXUSR)
    return a == b


def put(path: Path, new: tuple | None) -> None:
    """Give `path` this state. A kill leaves the old file or the new one, never half of it."""
    if new is None or new[0] == "link":
        if path.is_symlink() or path.is_file():
            path.unlink()
        if new is None:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    if new[0] == "link":
        path.symlink_to(new[1])
        return
    fd, partial = tempfile.mkstemp(prefix=".ravdo-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(new[1])
        os.chmod(partial, new[2])
        os.replace(partial, path)
    except BaseException:
        os.unlink(partial)
        raise


def clashes(src: Path, dst: Path, files: list[str]) -> list[str]:
    """The `files` of `src` that would overwrite something else in `dst`."""
    out = []
    for rel in files:
        path = dst / rel
        blocked = (path.is_dir() and not path.is_symlink()) or any(
            (dst / p).is_file() or (dst / p).is_symlink() for p in PurePosixPath(rel).parents
        )
        there = None if blocked else state(path)
        if blocked or (there is not None and not same(there, state(src / rel))):
            out.append(rel)
    return out


class Journal:
    """What a switch that fails puts back, newest first."""

    def __init__(self):
        self.steps: list[tuple] = []

    def add(self, what: str, action, *args) -> None:
        self.steps.append((what, action, args))

    def keep(self, path: Path) -> None:
        """Remember `path` as it is, before something else writes it."""
        missing = [p for p in path.parents if not p.exists()]  # deepest first
        self.add(str(path), self._restore, path, state(path), missing)

    def put(self, path: Path, new: tuple | None) -> None:
        self.keep(path)
        put(path, new)

    @staticmethod
    def _restore(path: Path, old: tuple | None, missing: list[Path]) -> None:
        put(path, old)
        for folder in missing:
            with contextlib.suppress(OSError):
                folder.rmdir()

    def prune(self, root: Path, moved: list[str], found: list[str]) -> None:
        """Remove the folders that moving `moved` left empty."""
        folders = {p.as_posix() for rel in moved for p in PurePosixPath(rel).parents if p.name}
        for spec in found:
            for where, _, _ in os.walk(root / spec):
                folders.add(Path(where).relative_to(root).as_posix())
        for rel in sorted(folders, key=len, reverse=True):
            folder = root / rel
            if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
                folder.rmdir()
                self.add(rel, lambda p: p.mkdir(parents=True, exist_ok=True), folder)

    def undo(self) -> None:
        for what, action, args in reversed(self.steps):
            try:
                action(*args)
            except Exception as err:
                print(f"ravdo: warning: could not undo {what}: {err}", file=sys.stderr)


@contextlib.contextmanager
def undone_on_failure():
    journal = Journal()
    with install.termination_raises() as ignore_termination:
        try:
            yield journal
        except BaseException:  # Ctrl-C, SIGTERM and SIGHUP too
            ignore_termination()
            journal.undo()
            raise


# --- git ---


def answer(root: Path, *args: str) -> str:
    """What a git question answers, or "" when it cannot."""
    done = install.git(root, *args, check=False)
    return "" if done.returncode else done.stdout.strip()


def git_path(root: Path, name: str) -> Path:
    return Path(answer(root, "rev-parse", "--path-format=absolute", "--git-path", name))


def rewind(root: Path, head: str) -> None:
    """Take back the commits made since `head`; the index follows, the files stay."""
    if install.head_commit(root) == head:
        return
    if head:
        install.git(root, "reset", "-q", "--mixed", head)
    else:
        install.git(root, "update-ref", "-d", "HEAD")
        install.git(root, "read-tree", "--empty")


def commit(
    journal: Journal, root: Path, paths: list[str], message: str, untrack: list[str] | None = None
) -> None:
    journal.add(f"the commit in {root}", rewind, root, install.head_commit(root))
    tracked = set(listing(root, paths=paths))
    paths = sorted({p for p in paths if os.path.lexists(root / p) or p in tracked})
    status = ["--literal-pathspecs", "status", "--porcelain", "-uall", "--ignored", "--"]
    if paths and install.git(root, *status, *paths).stdout:
        install.commit(root, paths, message, untrack)


def set_config(journal: Journal, root: Path, key: str, value: str | None) -> None:
    journal.keep(git_path(root, "config"))
    if value is not None:
        install.git(root, "config", "--local", key, value)
    else:
        install.git(root, "config", "--local", "--unset-all", key, check=False)


# --- refusals ---


def destination(root: Path, value: str) -> Path:
    """The workflow folder `value` names, when it can take the workflow of the project at `root`."""
    path = Path(value).expanduser().resolve()
    if path == root or root in path.parents or path in root.parents:
        raise Refused(f"the workflow folder must be outside this checkout, not {path}")
    if path.exists() and not path.is_dir():
        raise Refused(f"{path} is not a folder")
    probe = path
    while not probe.exists():
        probe = probe.parent
    top = answer(probe, "rev-parse", "--show-toplevel")
    if top:
        if Path(top).resolve() != path:
            raise Refused(
                f"{path} is inside another repository, at {top}; if it is meant to be its own, "
                "run `git init` there first"
            )
        if install.changed_paths(path):
            raise Refused(f"{path} has uncommitted changes; commit or remove them first")
        if not answer(path, "symbolic-ref", "-q", "HEAD"):
            raise Refused(f"{path} has a detached HEAD; check out a branch there first")
    elif path.is_dir() and any(path.iterdir()):
        raise Refused(f"{path} is not empty and not a git repository")
    return path


def live_workers(root: Path) -> list[str]:
    """Worker records and linked worktrees: each may belong to a worker that is still at work, and
    its branch holds the files as they were."""
    found = sorted(
        f"{worker_state.FOLDER}/{p.name}"
        for p in (root / worker_state.FOLDER).glob("*")
        if p.is_dir()
    )
    entries = install.git(root, "worktree", "list", "--porcelain").stdout.split("\n\n")
    for entry in entries[1:]:  # the first is the main checkout
        lines = [line for line in entry.split("\n") if line]
        if lines and not any(line.startswith("prunable") for line in lines):
            found.append(lines[0].removeprefix("worktree "))
    return found


def preflight(cfg: config.Config) -> None:
    """What either switch asks of the code checkout."""
    root = cfg.root
    worker_state.guard(root)  # before any git runs (RV-343)
    if cfg.is_self:
        raise Refused("ravdo's own repository keeps its workflow in place (self mode, ADR-0004)")
    if os.environ.get(config.LINK_ENV):
        raise Refused(f"unset {config.LINK_ENV} first: it wins over the link this command sets")
    if worker_state.main_checkout(root).resolve() != root:
        raise Refused("run this in the main checkout, not in a linked worktree")
    if Path(answer(root, "rev-parse", "--show-toplevel") or "/").resolve() != root:
        raise Refused(f"{root} is not the root of a git repository")


def check_finished(cfg: config.Config) -> None:
    """No `worker finish` or `close` is between the code and the board (worker_linked.py)."""
    records = sorted((cfg.root / worker_linked.FOLDER).glob("*.json"))
    if not records:
        return
    names = ", ".join(f"{worker_linked.FOLDER}/{p.name}" for p in records)
    again = " and ".join(f"`.ravdo/ravdo worker finish {p.stem.upper()}`" for p in records)
    # Without the link `worker finish` does not read the record.
    first = "" if cfg.linked else f"link its workflow folder again (git config {config.LINK_KEY}), "
    raise Refused(f"a finish or close stopped before its end ({names}); {first}run {again} again")


def check_quiet(cfg: config.Config) -> None:
    """No finish is left half done, the base branch is checked out, nothing is uncommitted and no
    worker may be at work."""
    root = cfg.root
    pinned.refuse_stopped(root)
    # First: a stopped finish often leaves the board uncommitted, and committing it is not the way.
    check_finished(cfg)
    try:
        base = config.worker_base(cfg, root)
    except RuntimeError:
        base = ""
    branch = answer(root, "symbolic-ref", "-q", "--short", "HEAD")
    if not branch or (base and branch != base):
        raise Refused(f"check out {base or 'a branch'} first; every branch shares the link")
    if install.changed_paths(root):
        raise Refused(f"{root} has uncommitted changes; commit or remove them first")
    if live := live_workers(root):
        raise Refused(
            f"a worker may be at work: {', '.join(live)}. Finish or close each "
            "(`.ravdo/ravdo worker finish <ID>`) and remove other worktrees first"
        )


# --- the framework: committed, or a pin ---


def put_pin(journal: Journal, root: Path, made: pinned.Plan) -> list[str]:
    """Write the pin and the ignore file and complete the unpacked release; returns the framework
    files the code repository tracks no more. They stay on disk: this command runs from them."""
    folder = root / pinned.FOLDER
    left, _ = pinned.strays(root)
    journal.put(root / pinned.IGNORE, ("file", pinned.IGNORE_TEXT.encode(), 0o644))
    for rel in left:  # unpacked by another pin; what this one has of them comes next
        journal.put(root / rel, None)
    for rel in pinned.entry.entries(made.tree):
        if not os.path.lexists(folder / rel):  # another agent's worker file
            journal.put(folder / rel, state(made.tree / rel))
    journal.put(root / pinned.STAMP, ("file", made.stamp(), 0o644))
    if made.setting:
        set_config(journal, root, pinned.entry.SOURCE_KEY, made.setting)
    journal.keep(git_path(root, "info/exclude"))
    pinned.entry.hide(folder)
    journal.put(root / pinned.PIN, ("file", pinned.render(made.pin), 0o644))  # last: it is one now
    return [p for p in listing(root, paths=[pinned.FOLDER]) if p not in pinned.TRACKED]


# --- the two switches ---


def move_out(
    journal: Journal,
    cfg: config.Config,
    dest: Path,
    message: str,
    pin: pinned.Plan | None,
    also: tuple = (),
) -> int:
    """Move the workflow from the code repository into `dest`, committing there first and then in
    the code repository, with `also` in that commit and `pin` in place of the framework. Returns
    the number of files moved."""
    root = cfg.root
    found, listed, ignored = plan(cfg, root, pin is not None or pinned.is_pinned(root))
    moved = listed + ignored
    if taken := clashes(root, dest, moved):
        raise Refused(f"{dest} already has other files at: {', '.join(taken)}")

    if not dest.exists():
        missing = [p for p in dest.parents if not p.exists()]
        dest.mkdir(parents=True)
        journal.add(str(dest), lambda: [p.rmdir() for p in (dest, *missing)])
    if not (dest / ".git").exists():
        journal.add(f"{dest / '.git'}", shutil.rmtree, dest / ".git", True)  # or never made
        install.git(dest, "init", "-q")
        for key in ("user.name", "user.email"):
            if value := answer(root, "config", "--local", "--get", key):
                install.git(dest, "config", "--local", key, value)
    for rel in moved:
        journal.put(dest / rel, state(root / rel))
    journal.keep(dest / ".gitignore")
    blocks.upsert(dest / ".gitignore", blocks.HASH, init.workflow_ignores(cfg))
    # A data file only the code repository's rules ignored must not show as new there.
    shown = [
        rel
        for rel in ignored
        if install.git(dest, "check-ignore", "-q", "--", rel, check=False).returncode
    ]
    if shown:
        there = block_lines(git_path(dest, "info/exclude"))
        exclude(journal, dest, [*there, *map(anchored, shown)])
    if bad := [rel for rel in moved if not same(state(root / rel), state(dest / rel))]:
        raise Refused(f"the copies differ from the files: {', '.join(bad)}")
    commit(journal, dest, [*listed, ".gitignore"], ADDED)

    since = install.head_commit(root)
    entries = [name for name in init.ENTRY_FILES if name in listed]
    for rel in listed:
        if rel not in entries:
            journal.put(root / rel, None)
    for name in entries:
        if not (root / name).is_symlink():  # a link to the other stub stays one
            journal.put(root / name, ("file", init.STUB, 0o644))
    set_block(journal, root / ".gitignore", init.public_ignores(init.ignore_lines(cfg)))
    exclude(journal, root, [*init.ignore_lines(cfg).splitlines(), *map(anchored, found)])
    set_config(journal, root, config.LINK_KEY, str(dest))  # before the commit: hooks see it
    if since:
        set_config(journal, root, SINCE_KEY, since)
    untrack = []
    if pin:
        untrack = put_pin(journal, root, pin)
        also = (*(p for p in also if not p.startswith(f"{pinned.FOLDER}/")), *pinned.TRACKED)
    commit(journal, root, [*also, *listed, ".gitignore"], message, untrack)
    for rel in ignored:
        journal.put(root / rel, None)
    journal.prune(root, moved, found)
    return len(moved)


def move_in(journal: Journal, cfg: config.Config) -> int:
    """Move the workflow from its repository into the code repository, committing in the code
    repository first. A pin stays (ADR-0011). Returns the number of files moved."""
    root, src = cfg.root, cfg.workflow
    pin = pinned.is_pinned(root)
    found, listed, ignored = plan(cfg, src, pin)
    moved = listed + ignored
    stubs = {
        name
        for name in init.ENTRY_FILES
        if (root / name).is_file() and init.is_stub((root / name).read_bytes())
    }
    replaced = {*stubs, lock.PATH} if pin else stubs  # beside a pin the lock is only a local note
    if taken := clashes(src, root, [rel for rel in moved if rel not in replaced]):
        raise Refused(
            f"this repository already has other files at: {', '.join(taken)}; move their changes "
            "to the workflow folder first"
        )

    for rel in moved:
        journal.put(root / rel, state(src / rel))
    stale = [name for name in stubs if name not in listed and not (root / name).is_symlink()]
    for name in stale:  # the workflow no longer has this file
        journal.put(root / name, None)
    refresh_old_blocks(journal, root, cfg)
    set_block(journal, root / ".gitignore", init.ignore_lines(cfg))
    exclude(journal, root, None)
    set_config(journal, root, config.LINK_KEY, None)  # before the commit: hooks see it
    set_config(journal, root, SINCE_KEY, None)
    here = [rel for rel in listed if not (pin and rel == lock.PATH)]
    commit(journal, root, [*here, *stale, ".gitignore"], BACK)

    for rel in moved:
        journal.put(src / rel, None)
    journal.prune(src, moved, found)
    commit(journal, src, listed, REMOVED)
    return len(moved)


def anchored(rel: str) -> str:
    """An ignore pattern for exactly `rel` from the root."""
    return "/" + re.sub(r"([\\*?\[])", r"\\\1", rel)


def block_lines(path: Path) -> list[str]:
    """The lines of ravdo's block in a file; [] without one."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    begin, end = blocks.HASH
    found = re.search(
        f"{re.escape(begin)}\n(.*?){re.escape(end)}", text.replace("\r\n", "\n"), re.S
    )
    return found[1].splitlines() if found else []


def set_block(journal: Journal, path: Path, lines: str) -> None:
    """Rewrite ravdo's block where the file has one."""
    if block_lines(path):
        journal.keep(path)
        blocks.upsert(path, blocks.HASH, lines)


def exclude(journal: Journal, root: Path, lines: list[str] | None) -> None:
    """Write ravdo's block in info/exclude, which is never pushed; None drops it."""
    path = git_path(root, "info/exclude")
    journal.keep(path)
    if lines is None:
        blocks.remove(path, blocks.HASH)
    else:
        blocks.upsert(path, blocks.HASH, "\n".join(dict.fromkeys(lines)))


def refresh_old_blocks(journal: Journal, root: Path, cfg: config.Config) -> None:
    """Bring a managed block written by another ravdo version up to date."""
    for name in init.ENTRY_FILES:
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="replace")
        written = re.search(r"\(managed by ravdo ([^)\s]+)\)", text)
        if written and written[1] != init.version() and blocks.MD[0] in text:
            body = blocks.render(init.template(name.lower()), **init.block_values(cfg))
            journal.keep(path)
            blocks.upsert(path, blocks.MD, body)


def external(cfg: config.Config, value: str) -> int:
    preflight(cfg)
    if cfg.linked:
        raise Refused(f"this project already keeps its workflow in {cfg.workflow}")
    check_quiet(cfg)
    dest = destination(cfg.root, value)
    pin = pinned.plan_installed(cfg.root)
    record_links.make(cfg, missing_only=False)  # a stale one could not move
    print(HISTORY_OUT, file=sys.stderr)
    with undone_on_failure() as journal:
        count = move_out(journal, cfg, dest, OUT, pin)
    print(
        f"ravdo: moved {count} files to {dest} and committed in both repositories.\n"
        "next: push both; the workflow repository must stay private. In another clone run "
        f"`git config {config.LINK_KEY} <path of its workflow clone>`; in CI set {config.LINK_ENV}."
    )
    if pin and pin.note:
        print(f"ravdo: {pin.note}")
    return 0


def internal(cfg: config.Config) -> int:
    preflight(cfg)
    if not cfg.linked:
        raise Refused("this project already keeps its workflow in this repository")
    check_quiet(cfg)
    src = cfg.workflow
    destination(cfg.root, str(src))  # a clean repository of its own, on a branch
    record_links.make(cfg, missing_only=False)  # a stale one could not move
    print(HISTORY_BACK, file=sys.stderr)
    with undone_on_failure() as journal:
        count = move_in(journal, cfg)
    print(
        f"ravdo: moved {count} files back from {src} and committed in both repositories.\n"
        "next: push both."
    )
    if pinned.is_pinned(cfg.root):
        print("ravdo: the framework is still pinned; `.ravdo/ravdo framework commit` commits it")
    return 0


def main(cfg: config.Config, args: list[str]) -> int:
    if not ((args[:1] == ["external"] and len(args) == 2) or args == ["internal"]):
        print(USAGE, file=sys.stderr)
        return 2
    modules.load_all()  # the switch replaces .ravdo/
    try:
        return external(cfg, args[1]) if args[0] == "external" else internal(cfg)
    except (Refused, adapter.AdapterError, worker_state.Refused, OSError, ValueError) as err:
        print(f"ravdo: workflow: {err}", file=sys.stderr)
        return 1
    except install.Terminated as err:
        return 128 + err.signum


# --- what the stubs point to ---


def instructions(cfg: config.Config, args: list[str]) -> int:
    """`ravdo instructions`: the project's AGENTS.md and CLAUDE.md, wherever they are."""
    if args:
        print("usage: ravdo instructions", file=sys.stderr)
        return 2
    seen: list[Path] = []
    for name in init.ENTRY_FILES:
        path = cfg.workflow / name
        if not path.is_file() or any(path.samefile(other) for other in seen):
            continue
        if not seen and cfg.linked:
            print(PREAMBLE.format(path=cfg.workflow))
        seen.append(path)
        sys.stdout.write(path.read_text(encoding="utf-8", errors="replace").rstrip("\n") + "\n\n")
    if not seen:
        print(f"ravdo: no AGENTS.md or CLAUDE.md in {cfg.workflow}", file=sys.stderr)
        return 1
    return 0


# --- the guard in `check` ---


def unpushed_ids(cfg: config.Config) -> list[str]:
    """One line per commit not yet pushed whose message names a task. History up to the switch
    that made the link is left out: ravdo never rewrites it."""
    root = cfg.root
    revisions = ["HEAD", "--not", "--remotes"]
    since = answer(root, "config", "--local", "--get", SINCE_KEY)
    if since and answer(root, "rev-parse", "-q", "--verify", f"{since}^{{commit}}"):
        revisions.append(since)
    done = subprocess.run(
        ["git", "log", "-z", "--format=%h%n%B", *revisions, "--"],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if done.returncode and install.head_commit(root):  # without a commit there is none to read
        return [f"cannot read the unpushed commits: {done.stderr.strip()}"]
    task = re.compile(rf"(?<![A-Za-z0-9]){re.escape(cfg.prefix)}-\d+(?![A-Za-z0-9])", re.I)
    out = []
    for entry in done.stdout.split("\0"):
        short, _, message = entry.partition("\n")
        if found := task.search(message):
            out.append(
                f"commit {short} names {found[0]} in its message; reword it before you push "
                "(git commit --amend, or a rebase)"
            )
    return out


def stub_problems(cfg: config.Config) -> list[str]:
    root, out = cfg.root, []
    tracked = set(listing(root, paths=list(init.ENTRY_FILES)))
    for name in init.ENTRY_FILES:
        path = root / name
        ignored = name not in tracked and os.path.lexists(path)
        if ignored and not install.git(root, "check-ignore", "-q", name, check=False).returncode:
            continue
        if not path.is_file():
            if (cfg.workflow / name).is_file():
                out.append(f"{name}: the stub is missing")
            continue
        copies = [path.read_bytes()]
        if name in tracked and not path.is_symlink():  # what is staged, too
            blob = subprocess.run(
                ["git", "show", f":{name}"], cwd=root, capture_output=True, check=False
            )
            copies.append(blob.stdout)
        if not all(init.is_stub(data) for data in copies):
            out.append(
                f"{name}: the stub is changed; put the instructions in {cfg.workflow / name} "
                "and restore the stub"
            )
    return out


def pin_problems(root: Path, known: tuple = (lock.PATH,)) -> list[str]:
    """What git should or should not track in `.ravdo/` when the framework is pinned. `known` is
    reported elsewhere: in a linked project the lock is one of the workflow's files."""
    if not pinned.is_pinned(root):
        return []
    tracked = listing(root, paths=[pinned.FOLDER])
    out = [
        f"{rel}: tracked or staged; the pinned framework is unpacked, not committed "
        f"(`git rm --cached {rel}`)"
        for rel in tracked
        if rel not in (*pinned.TRACKED, *known)
    ]
    out = out[:20] + ([f"and {len(out) - 20} more framework files"] if len(out) > 20 else [])
    out += [
        f"{rel}: not tracked, so another clone would not have it (`git add -f {rel}`)"
        for rel in pinned.TRACKED
        if rel not in tracked
    ]
    path = root / pinned.IGNORE
    text = path.read_bytes().replace(b"\r\n", b"\n") if path.is_file() else b""
    if text != pinned.IGNORE_TEXT.encode():
        out.append(f"{pinned.IGNORE}: missing or changed; restore it with git")
    return out


def findings(cfg: config.Config) -> list[str]:
    root = cfg.root
    found, _ = specs(cfg, pinned.is_pinned(root))
    out = [
        f"{rel}: tracked or staged in the code repository; it belongs in the workflow folder "
        f"(`git rm --cached {rel}`)"
        for rel in listing(root, paths=found)
    ]
    out += [
        f"{rel}: not ignored in the code repository; move it to the workflow folder"
        for rel in listing(root, "-o", "--exclude-standard", paths=found)
    ]
    out = out[:20] + ([f"and {len(out) - 20} more files"] if len(out) > 20 else [])
    return out + pin_problems(root) + stub_problems(cfg) + unpushed_ids(cfg)[:20]


def guard(cfg: config.Config) -> int:
    """The `workflow` step of `check`, for a project with a separate workflow repository."""
    try:
        problems = findings(cfg)
    except (Refused, adapter.AdapterError) as err:
        problems = [str(err)]
    for problem in problems:
        print(f"workflow: {problem}")
    print(f"workflow: {len(problems)} problem(s)" if problems else "workflow: clean")
    return int(bool(problems))
