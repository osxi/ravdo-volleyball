"""The first half of `worker finish`: merge and check a slice, then move the base branch (CDR-0049).

The merge, `setup`, `format` and `check --full` run in a temporary worktree beside the main
checkout, on a detached HEAD. The branch checked out in the main checkout moves only as a
fast-forward to a commit that passed, so a failed check leaves it where it was, and claims and
board edits may go on there meanwhile.

When it moved during the check, the checked commit is merged onto the new one. If the result
differs from what was checked only under the board and records paths, the quick steps are enough;
anything else gets one more full check, and a second such move stops the command.

A conflict leaves the worktree, with a mark in its own git directory: a person resolves and commits
there and runs finish again. A worktree without the mark is a stopped run's and is replaced.

What git ignores is not in a new worktree. `setup` makes the tools and dependencies, single ignored
files (`*.local.*`, `.env`) are copied in, and the check's logs, verdict and timings are brought
back (integration.md, "The temporary worktree").
"""

import contextlib
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

from . import (
    adapter,
    check,
    config,
    cpu_share,
    install,
    pinned,
    record_links,
    worker_finish,
    worker_linked,
)
from . import worker_state as state
from .telemetry import store
from .telemetry.settings import label

MARK = "ravdo-conflict"  # holds the base commit that the merge a person resolves was made on
LOCK = "reports/finish.lock"
MAX_COPY = 10 * 1024 * 1024  # bytes; a larger ignored file is data, not a setting
FULL_CHECKS = 2  # the first one, and one more after the base branch moved by more than the board


def git(where: Path, *args: str) -> tuple[int, str]:
    return worker_finish.git_run(where, *args)


def ask(where: Path, *args: str) -> str:
    """The answer of a git command that has to work."""
    code, text = git(where, *args)
    if code:
        raise worker_finish.Stop(f"git {args[0]} failed in {where}: {text}")
    return text


def within(where: Path, commit: str, target: str) -> bool:
    return not git(where, "merge-base", "--is-ancestor", commit, target)[0]


def changed(where: Path) -> str:
    """The tracked files with uncommitted changes, as one line."""
    return ", ".join(ask(where, "diff", "--name-only", "HEAD", state.IGNORE).splitlines())


@contextlib.contextmanager
def alone(root: Path):
    """One finish at a time: a second would take the first one's worktree for a stopped run's."""
    path = state.main_checkout(root) / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = cpu_share.lock(path) if cpu_share.fcntl is not None else None
    if fd is None and cpu_share.fcntl is not None:
        raise worker_finish.Stop("another `worker finish` is running in this project; wait for it")
    try:
        yield
    finally:
        if fd is not None:
            os.close(fd)


# --- what git ignores ---


def matching(top: Path, names: list[str]) -> set[str]:
    """Those of `names` that git ignores."""
    done = subprocess.run(
        ["git", "-C", str(top), "check-ignore", "-z", "--stdin"],
        input="".join(f"{name}\0" for name in names).encode("utf-8", "surrogateescape"),
        capture_output=True,
        check=False,
    )
    return set(done.stdout.decode("utf-8", "surrogateescape").split("\0")) - {""}


def ignored(top: Path) -> tuple[list[str], list[str]]:
    """(files, folders) that git ignores in `top`; what is in an ignored folder is not listed."""
    text = ask(top, "ls-files", "-z", "-o", "-i", "--exclude-standard", "--directory")
    names = [name for name in text.split("\0") if name]
    files = [name for name in names if not name.endswith("/")]
    todo, folders = [name for name in names if name.endswith("/")], []
    while todo:  # git also names a folder that is not ignored but holds only ignored files
        whole = matching(top, todo)
        folders += [name for name in todo if name in whole]
        inside = [
            f"{name}{item.name}{'/' if item.is_dir(follow_symlinks=False) else ''}"
            for name in todo
            if name not in whole
            for item in os.scandir(top / name)
        ]
        files += matching(top, [name for name in inside if not name.endswith("/")])
        todo = [name for name in inside if name.endswith("/")]
    return sorted(set(files)), sorted(set(folders))


def bring_local_files(top: Path, dest: Path) -> None:
    """Copy the single files git ignores: without them a check can pass by skipping what it needs
    them for, as a leak check does without its patterns. What stays behind is named."""
    files, folders = ignored(top)
    tracked = set(ask(dest, "ls-files", "-z").split("\0"))
    copied, left = [], list(folders)
    for rel in files:
        path, target = top / rel, dest / rel
        info = path.lstat()
        if ".ravdo" in Path(rel).parts or rel in tracked:
            continue  # a pinned framework unpacks itself; the slice's own file wins
        if record_links.is_link(path):
            continue  # they fit the records here, not the slice's, and a check needs none
        if target.is_dir() and not target.is_symlink():
            continue  # the slice has a folder of that name
        if not (stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode)):
            continue
        if info.st_size > MAX_COPY:
            left.append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)  # a kept worktree has the copy of an earlier run
        shutil.copy2(path, target, follow_symlinks=False)
        copied.append(rel)
    if copied:
        print(f"ok: copied the files git ignores: {', '.join(copied)}", flush=True)
    if left:
        print(f"note: ignored and not copied (`setup` must make what a check needs): {some(left)}")


def some(names: list[str], most: int = 10) -> str:
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more


# --- the temporary worktree ---


class Bench:
    """The worktree one slice is merged and checked in."""

    def __init__(self, cfg: config.Config, task: str, branch: str, paths: list[str]):
        self.main, self.task, self.branch = cfg, task, branch
        repo = state.main_checkout(cfg.root)
        self.top = repo.parent / ".ravdo-worktrees" / repo.name / f"finish-{task.lower()}"
        self.prefix = ask(cfg.root, "rev-parse", "--show-prefix")  # a project in a subfolder
        self.project = self.top / self.prefix
        # In a linked project these paths are in the other repository, and code in this one.
        known = [] if cfg.linked else [PurePosixPath(path) for path in paths]
        self.board = [(self.prefix / p).as_posix() for p in known if p != PurePosixPath(".")]
        self.onto = git(cfg.root, "symbolic-ref", "-q", "HEAD")[1]
        self.name = self.onto.removeprefix("refs/heads/") or "the main checkout"
        self.held = False  # a person's work is in it: never removed before it has landed

    @property
    def cfg(self) -> config.Config:
        """The merged settings: the slice may change the commands."""
        return config.load(self.project, self.main.workflow if self.main.linked else None)

    def tip(self) -> str:
        """The commit the base branch is on now."""
        if git(self.main.root, "symbolic-ref", "-q", "HEAD")[1] != self.onto:
            raise worker_finish.Stop(
                f"the main checkout is no longer on {self.name}; check it out and run finish again"
            )
        return ask(self.main.root, "rev-parse", "HEAD")

    def mark(self) -> Path:
        name = ask(self.top, "rev-parse", "--path-format=absolute", "--git-path", MARK)
        return Path(name)

    def hold(self, base: str) -> None:
        self.mark().write_text(f"{base}\n", encoding="utf-8")
        self.held = True

    def start(self) -> str:
        """Put the merge of the branch in the worktree; returns the base commit it is made on."""
        base = self.resolved() if self.top.is_dir() else ""
        if base:
            print(f"ok: using the merge you resolved in {self.top}", flush=True)
            return base
        self.remove()
        base = self.tip()
        self.top.parent.mkdir(parents=True, exist_ok=True)
        # --force: git may still know a worktree here whose folder is gone.
        add = ("worktree", "add", "--force", "--detach", str(self.top), base)
        worker_finish.step(f"temporary worktree {self.top}", *git(self.main.root, *add))
        if within(self.top, self.branch, base):
            print(f"ok: {self.branch} is already merged; checking {self.name} as it is")
        else:
            self.merge(self.branch, base)
        return base

    def resolved(self) -> str:
        """The base commit of a merge that a person resolved here, or "" for a stopped run's."""
        if git(self.top, "rev-parse", "--show-toplevel")[1] != str(self.top.resolve()):
            return ""  # not a worktree any more
        try:
            base = self.mark().read_text(encoding="utf-8").strip()
        except OSError:
            return ""
        self.held = True
        over = self.start_over()
        if not git(self.top, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0]:
            raise worker_finish.Stop(
                f"the merge in {self.top} is still open: resolve it, `git add` and `git commit` "
                f"there, then run finish again. {over}"
            )
        if left := changed(self.top):
            raise worker_finish.Stop(f"commit or undo your changes in {self.top}: {left}. {over}")
        if not (within(self.top, self.branch, "HEAD") and within(self.top, base, "HEAD")):
            raise worker_finish.Stop(
                f"{self.top} holds a merge without the newest {self.branch}; merge that there "
                f"too. {over}"
            )
        return base

    def start_over(self) -> str:
        return f"To start over: git worktree remove --force {shlex.quote(str(self.top))}"

    def merge(self, what: str, base: str) -> None:
        """Merge the branch, or the commit that already has it, into the worktree's HEAD."""
        how = ("merge", "--no-ff", "-m", f"Merge branch '{self.branch}'")  # HEAD has no name
        how = worker_linked.MERGE if self.main.linked else how
        code, text = git(self.top, *how, what)
        merging = not git(self.top, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0]
        dropped = self.drop_links()
        unmerged = git(self.top, "diff", "--name-only", "--diff-filter=U")[1]
        if dropped and not unmerged and (merging or not code):  # only links were in the way
            code, text = self.commit_without_links(merging)
        if unmerged and not self.main.linked:  # a linked project's task files are not here
            unmerged = worker_finish.keep_main_task_file(self.top, unmerged)
            code = code if unmerged else 0
        if unmerged:
            self.hold(base)
            raise worker_finish.Stop(
                f"unmerged paths after merging {self.branch}; {self.name} did not move. Resolve "
                f"them in {self.top}, `git add` and `git commit` there, then run finish "
                f"again:\n{unmerged}"
            )
        worker_finish.step(f"merge --no-ff {self.branch}", code, text)

    def drop_links(self) -> bool:
        """Remove the record links that the branch tracks, adds or renames: git ignores them, and
        a branch from before that conflicts with their removal. True when there were any."""
        links = [] if self.main.linked else record_links.tracked(self.project)
        if links:
            ask(self.project, "--literal-pathspecs", "rm", "-qf", "--ignore-unmatch", "--", *links)
        return bool(links)

    def commit_without_links(self, merging: bool = False) -> tuple[int, str]:
        message = ("--no-edit",) if merging else ("-m", "Stop tracking the record links")
        return git(self.top, "commit", "-q", *message)

    def follow(self, base: str, now: str) -> None:
        """Merge what is here onto the commit the base branch moved to.

        The commit, not the branch: it has the formatting and any conflict resolved by hand.
        """
        if not within(self.top, base, now):
            again = f"{self.start_over()}, then run" if self.held else "run"
            raise worker_finish.Stop(
                f"{self.name} was rewritten meanwhile ({base[:12]} is not in it any more). "
                f"{again} finish again"
            )
        print(f"{self.name} moved to {now[:12]} meanwhile; merging again", flush=True)
        mine = ask(self.top, "rev-parse", "HEAD")
        ask(self.top, "checkout", "-q", "--detach", now)
        if not within(self.top, mine, now):
            self.merge(mine, now)
        if self.held:
            self.hold(now)

    def only_board(self, checked: str) -> bool:
        """Whether HEAD differs from the checked commit only in board and records files."""
        text = ask(self.top, "diff", "--name-only", "--no-renames", "-z", checked, "HEAD")
        return all(
            any(name == path or name.startswith(f"{path}/") for path in self.board)
            for name in text.split("\0")
            if name
        )

    def prepare(self) -> None:
        """What a new worktree lacks: local files, the pinned framework, tools and dependencies."""
        source = Path(ask(self.main.root, "rev-parse", "--show-toplevel"))
        bring_local_files(source, self.top)
        try:
            pinned.unpack_for_worker(self.main.root, self.project)
        except install.Refused as err:
            raise worker_finish.Stop(str(err)) from None
        if not check.command_for(self.cfg, "setup", False):
            return
        worker_finish.step("setup", worker_finish.run_cli(self.cfg, "setup"))
        if edited := changed(self.top):  # an install may rewrite its lockfile
            ask(self.top, "reset", "-q", "--hard")
            print(f"note: undid what setup changed in tracked files: {edited}", flush=True)

    def format(self) -> None:
        if not check.command_for(self.cfg, "format", False):
            print("ok: format is not configured; skipped", flush=True)
            return
        before = self.untracked()
        worker_finish.step("format", worker_finish.run_cli(self.cfg, "format"))
        # Never committed: a tool's output could land that way. So the check must not see it either.
        if made := sorted(self.untracked() - before):
            for name in made:
                (self.top / name).unlink(missing_ok=True)
            print(f"note: format made new files, which do not land: {some(made)}", flush=True)
        ask(self.top, "add", "-u")
        if edited := changed(self.top):
            commit = ("commit", "-q", "-m", "Format the merged work")
            worker_finish.step("commit the formatting", *git(self.top, *commit))
            print(f"formatted: {edited}", flush=True)

    def untracked(self) -> set[str]:
        text = ask(self.top, "ls-files", "-z", "-o", "--exclude-standard")
        return {name for name in text.split("\0") if name}

    def full_check(self, base: str) -> str:
        """Prepare, format and check; returns the commit that passed."""
        if self.drop_links():  # a merge made by hand
            worker_finish.step("take the record links out", *self.commit_without_links())
        self.prepare()
        self.format()
        commit = ask(self.top, "rev-parse", "HEAD")
        try:
            code = worker_finish.run_cli(self.cfg, "check", "--full")
        finally:
            self.bring_results()
        if code:
            self.record_failure()
            where = f"in {self.top}" if self.held else f"on {self.branch}"
            raise worker_finish.Stop(
                f"check --full failed; {self.name} is still at {base[:12]}. Correct and commit the "
                f"slice {where}, then run finish again (logs: {check.CHECK_LOGS}/)"
            )
        if edited := changed(self.top):
            raise worker_finish.Stop(
                f"check --full passed but changed tracked files ({edited}), so what it checked is "
                f"not what would land; {self.name} is still at {base[:12]}. Commit those changes "
                "on the branch, or stop the job that makes them"
            )
        worker_finish.step("check --full", 0)
        return commit

    def record_failure(self) -> None:
        """Store the failed check in the project's own telemetry; the pass that may follow does not
        replace the count (telemetry-store.md). It must not hide why finish stops."""
        jobs = []
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            path = self.project / check.CHECK_LOGS / "result.json"
            failed = json.loads(path.read_text(encoding="utf-8"))["failed"]
            jobs = [name for name in failed if label(name) == name]  # no other name is stored
        outcome = ("telemetry", "outcome", self.task, "check_full", "false")
        if worker_finish.run_cli(
            self.main, *outcome, *(["--jobs", ",".join(jobs)] if jobs else [])
        ):
            print(
                f"ravdo: worker: could not record the failed check; do it yourself: "
                f"{self.main.cli} {' '.join(outcome)}",
                file=sys.stderr,
            )

    def bring_results(self) -> None:
        """Keep the verdict and logs (`ravdo resume` reads them) and the timings."""
        logs = self.project / check.CHECK_LOGS
        if logs.is_dir():
            shutil.copytree(logs, self.main.root / check.CHECK_LOGS, dirs_exist_ok=True)
        with contextlib.suppress(adapter.AdapterError, OSError, ValueError):  # best effort
            db = store.resolve(self.main)
            known = db.load(store.TIMINGS)
            for key, row in store.resolve(self.cfg).load(store.TIMINGS).items():
                if key not in known:
                    db.append(store.TIMINGS, row)

    def quick_steps(self) -> str:
        """The board and records files differ from what was checked: judge those."""
        for name, run in check.quick_steps(self.cfg):
            print(f"== {name}", flush=True)
            if run():
                raise worker_finish.Stop(
                    f"{name} failed after merging onto the moved {self.name}, which did not get "
                    "the slice; repair it there and run finish again"
                )
        worker_finish.step("quick steps (only board or records files changed)", 0)
        return ask(self.top, "rev-parse", "HEAD")

    def land(self) -> None:
        base, checked, left = self.start(), "", FULL_CHECKS
        while True:
            now = self.tip()
            if now != base:
                self.follow(base, now)
                base = now
            if checked and self.only_board(checked):
                checked = self.quick_steps()
            elif left:
                checked, left = self.full_check(base), left - 1
            else:
                raise worker_finish.Stop(
                    f"{self.name} moved again, by more than the board, during the second check; "
                    "nothing landed. Run finish again when nothing else is landing"
                )
            if self.tip() != base:
                continue
            code, text = git(self.main.root, "merge", "-q", "--ff-only", checked)
            if code and self.tip() != base:
                continue
            worker_finish.step(f"move {self.name} to {checked[:12]}", code, text)
            self.held = False
            return

    def remove(self) -> None:
        """Remove the worktree, and the folders above it when nothing else is in them."""
        if os.path.lexists(self.top):
            git(self.main.root, "worktree", "remove", "--force", str(self.top))
            shutil.rmtree(self.top, ignore_errors=True)
        for folder in (self.top.parent, self.top.parent.parent):
            with contextlib.suppress(OSError):
                folder.rmdir()


def land(cfg: config.Config, task: str, branch: str, paths: list[str]) -> None:
    """Move the checked-out branch to a checked merge of `branch`, or raise Stop and leave it."""
    with alone(cfg.root):
        bench = Bench(cfg, task, branch, paths)
        try:
            bench.land()
        finally:
            if not bench.held:
                bench.remove()
