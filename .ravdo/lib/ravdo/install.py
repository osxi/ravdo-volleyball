"""`ravdo init [dir]`: install the framework into a directory and make the install its own commit.

Works for a missing or empty directory, a fresh `git init` and an existing project. It never
overwrites a file: AGENTS.md, CLAUDE.md and .gitignore get a managed block appended and
.gitattributes one at its top; everything else is written only when missing (an existing backlog/
stays as it is). The commit is built in a temporary index from HEAD plus ravdo's files, so the
user's staged and unstaged changes stay out of it (--allow-dirty). An install that fails, or is
ended by Ctrl-C, SIGTERM or SIGHUP, before its commit is undone, so it can run again. After the
commit it is kept, and init names the command that brings the git index up to date.
`init --self` sets up the ravdo repo itself (init.py).
"""

import argparse
import contextlib
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from . import (
    board_backend,
    config,
    gitattributes,
    init,
    init_questions,
    lock,
    plugins,
    presets,
    record_links,
    records,
    tomlwrite,
)

BLOCK_FILES = ("AGENTS.md", "CLAUDE.md", ".gitignore", ".gitattributes")
PLUGINS_README = """# Project plugins

An executable `ravdo-<name>` here adds `.ravdo/ravdo <name>`; `ravdo-board-<name>` is a board
backend. This folder belongs to the project: upgrades never touch it and `.ravdo/lock.json` never
lists it. Contract: `.ravdo/docs/process/plugins.md`.
"""
KICKOFF = {
    "title": "[HU-001] Kickoff: the agent leads, you answer and accept",
    "labels": ["P0", "size-M", "lane-human"],
    "milestone": "m-2",
    "priority": "high",
    "type": "human",
    "body": '## Objective\nSay "run the kickoff" to an agent. The agent leads the conversation '
    "and follows `.ravdo/docs/process/kickoff.md` (new or existing project); you answer its "
    "questions and accept or amend each proposed record.\n\n## Why (user value)\n"
    "Everything after it needs agreed goals, a stack decision and a first slice on the board.\n",
    "criteria": [
        "docs/product/vision.md and docs/process/charter.md are filled in "
        "and reviewed by the human",
        "The stack and layers ADR exists and the human accepted or amended it",
        "The first tasks are on the board with milestones and acceptance criteria; "
        "`.ravdo/ravdo ready` lists them",
    ],
}
MAKE_CHECK_GREEN = {
    "title": "[EN-001] Make check green",
    "labels": ["P0", "size-S"],
    "milestone": "m-1",
    "priority": "high",
    "type": "chore",
    "body": "## Objective\nPut the project's real format, lint and test commands "
    "in `ravdo.toml [commands]` "
    "and make `.ravdo/ravdo check` pass with them.\n\n## Why (user value)\nWorkers and the "
    "coordinator gate every commit and merge on check; it has to test the code that exists.\n",
    "criteria": [
        "ravdo.toml [commands] names the project's format, lint and test commands",
        "`.ravdo/ravdo check` prints `All checks passed.`, or `Checks passed;` naming only jobs "
        "the human agreed the project does without",
    ],
}


class Refused(Exception):
    """The install cannot go ahead; nothing has been written."""


class Terminated(BaseException):
    """SIGTERM or SIGHUP ended the install. A BaseException: no `except Exception` may eat it."""

    def __init__(self, signum: int):
        super().__init__(signum)
        self.signum = signum


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ravdo init", description="Install ravdo into a directory.")
    p.add_argument("dir", nargs="?", default=".", help="target directory (created when missing)")
    p.add_argument(
        "--self", dest="self_mode", action="store_true", help="set up the ravdo repo itself"
    )
    p.add_argument(
        "--allow-dirty", action="store_true", help="install into a tree with uncommitted changes"
    )
    p.add_argument("--board-backend", help=f"board backend (default {board_backend.DEFAULT})")
    p.add_argument("--name", help="project name (default: the directory name)")
    p.add_argument("--prefix", help="task id prefix, 2-4 letters (default: from the name)")
    p.add_argument("--stack", help="stack (default: detected from marker files, else generic)")
    p.add_argument(
        "--preset",
        help="bundled preset name or preset file path (default: the stack's, else generic)",
    )
    p.add_argument("--kind", help="game, app, cli or library (default: app; game for godot)")
    p.add_argument("--agents", help="comma list of claude, codex (default: both)")
    p.add_argument("--push", help="yes/no: push after integrating (default: no)")
    p.add_argument("--spelling", help="off or en-US (default: off)")
    p.add_argument("--license", help="open or closed (default: open)")
    p.add_argument("--license-check", help="yes/no: run the licensing check (default: no)")
    p.add_argument(
        "--allowlist", help="comma list of allowed third-party licenses (default: MIT, ...)"
    )
    p.add_argument(
        "--changelog",
        metavar="PATH",
        help='changelog that .gitattributes merges with union (default CHANGELOG.md; "": none)',
    )
    p.add_argument(
        "--workflow",
        metavar="PATH",
        help="keep the workflow in a separate private repository at PATH (default: off)",
    )
    p.add_argument("-y", "--yes", action="store_true", help="accept every default; never prompt")
    return p.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse(argv)
    target = Path(args.dir).expanduser().resolve()
    if args.self_mode:
        return init.init_self(target)
    try:
        return install(target, args)
    except Refused as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    except Terminated as err:
        print(f"ravdo: init stopped by {signal.Signals(err.signum).name}", file=sys.stderr)
        return 128 + err.signum


# --- git ---


GIT_STOP_WAIT = 5  # seconds a stopped git gets to remove its lock files before SIGKILL


def stop_git(proc: subprocess.Popen) -> None:
    """End a git whose caller is being interrupted. SIGTERM lets it remove its lock files, which a
    SIGKILL (what subprocess.run sends) leaves behind to block the next git command."""
    proc.terminate()
    try:
        proc.wait(GIT_STOP_WAIT)  # not communicate(): a hook may keep the pipes open
    except subprocess.TimeoutExpired:
        proc.kill()


@contextlib.contextmanager
def signals_held():
    """Inside, Ctrl-C, SIGTERM and SIGHUP that Python handles are only noted, until the yielded
    function (or leaving the block) restores the handlers and delivers the first one. A child
    started inside gets the usual dispositions."""
    previous, held = {}, []

    def note(signum, _frame):
        held.append(signum)

    def release():
        while previous:
            signal.signal(*previous.popitem())
        if held:
            signum = held[0]
            held.clear()
            signal.raise_signal(signum)

    try:
        if threading.current_thread() is threading.main_thread():
            for name in ("SIGINT", "SIGTERM", "SIGHUP"):
                signum = getattr(signal, name, None)
                if signum is not None and callable(signal.getsignal(signum)):
                    previous[signum] = signal.signal(signum, note)
        yield release
    finally:
        release()


def git(
    root: Path, *args: str, env: dict | None = None, data: str | None = None, check: bool = True
) -> subprocess.CompletedProcess:
    # A signal that raised before the `try` below would leave this git running, never stopped.
    with (
        signals_held() as release,
        subprocess.Popen(
            ["git", *args],
            cwd=root,
            env=env,
            stdin=None if data is None else subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        ) as proc,
    ):
        try:
            release()
            out, err = proc.communicate(data)
        except BaseException:
            stop_git(proc)
            raise
    done = subprocess.CompletedProcess(proc.args, proc.returncode, out, err)
    if check and done.returncode:
        raise Refused(
            f"git {' '.join(args[:2])} failed in {root}: {(done.stderr or done.stdout).strip()}"
        )
    return done


def changed_paths(root: Path) -> dict[str, str]:
    """Path -> two-letter status for what `git status` reports (untracked files one by one)."""
    out = git(root, "status", "--porcelain", "-uall", "-z").stdout.split("\0")
    paths, skip = {}, False
    for entry in out:
        if skip or not entry:
            skip = False
            continue
        paths[entry[3:]] = entry[:2]
        skip = entry[0] in "RC"  # the next entry is the old path
    return paths


def restore_tracked(root: Path, before: dict[str, str]) -> list[str]:
    """Put back every tracked file the install changed (a board tool may rewrite its own files while
    seeding), except the block files ravdo writes to. Returns the restored paths."""
    changed = [
        path
        for path, xy in changed_paths(root).items()
        if path not in before and xy != "??" and path not in BLOCK_FILES
    ]
    if changed:
        git(root, "--literal-pathspecs", "checkout", "-q", "--", *changed)
    return sorted(changed)


def commit(root: Path, paths: list[str], message: str, untrack: list[str] | None = None) -> None:
    """Commit `paths` on top of HEAD (or as the first commit) with hooks, through a temp index;
    then the real index takes the committed version of those paths and keeps everything else. The
    files in `untrack` leave the repository and stay on disk."""
    gitdir = Path(git(root, "rev-parse", "--absolute-git-dir").stdout.strip())
    has_head = git(root, "rev-parse", "-q", "--verify", "HEAD", check=False).returncode == 0
    fd, index = tempfile.mkstemp(prefix="ravdo-install-index-", dir=gitdir)
    os.close(fd)
    os.unlink(index)  # git creates it; an empty file is not a valid index
    env = {**os.environ, "GIT_INDEX_FILE": index}
    spec = "\0".join(paths)
    try:
        if has_head:
            git(root, "read-tree", "HEAD", env=env)
        git(
            root,
            "--literal-pathspecs",
            "add",
            "-f",
            "--pathspec-from-file=-",
            "--pathspec-file-nul",
            env=env,
            data=spec,
        )
        if untrack:
            gone = "\0".join(untrack)
            git(root, "update-index", "--force-remove", "-z", "--stdin", env=env, data=gone)
            spec = "\0".join([*paths, *untrack])
        git(root, "commit", "-q", "-m", message, env=env)
    finally:
        for leftover in (index, index + ".lock"):
            if os.path.exists(leftover):
                os.unlink(leftover)
    git(
        root,
        "--literal-pathspecs",
        "reset",
        "-q",
        "--pathspec-from-file=-",
        "--pathspec-file-nul",
        data=spec,
    )


def new_files(root: Path, before: dict[str, str]) -> list[str]:
    """The untracked paths `git status` reports now and did not report `before`."""
    return [path for path, xy in changed_paths(root).items() if xy == "??" and path not in before]


def head_commit(root: Path) -> str:
    return git(root, "rev-parse", "-q", "--verify", "HEAD", check=False).stdout.strip()


def index_repair(root: Path, paths: list[str]) -> str:
    """Save `paths` in the git directory and return the shell command that gives the real index
    HEAD's version of them: commit's last step, for the user to run when it did not happen. A list
    that is missing makes git fail; a list piped from a failing command would reset every path."""
    gitdir = Path(git(root, "rev-parse", "--absolute-git-dir").stdout.strip())
    listing = gitdir / "ravdo-install-paths"
    listing.write_bytes(os.fsencode("\0".join(paths)))
    reset = ["git", "-C", str(root), "--literal-pathspecs", "reset", "-q"]
    return shlex.join([*reset, f"--pathspec-from-file={listing}", "--pathspec-file-nul"])


def name_index_repair(root: Path, paths: list[str], operation: str) -> None:
    """Name the repair without retrying a possibly locked index or replacing the original error."""
    try:
        command = index_repair(root, paths)
    except Exception as err:
        print(f"ravdo: warning: could not name the command: {err}", file=sys.stderr)
        return
    print(
        f"ravdo: if `git status` shows staged changes to the {operation}'s files (deletions, for "
        f"example), run:\n  {command}",
        file=sys.stderr,
    )


# --- undoing a failed install ---


def directories(root: Path) -> set[Path]:
    """Every directory below root, git's own left out."""
    found = set()
    for folder, names, _ in os.walk(root):
        names[:] = [name for name in names if name != ".git"]
        found.update(Path(folder, name) for name in names)
    return found


def put_back(path: Path, data: bytes | None) -> None:
    """Give a block file its old bytes, or remove it when there was no file (data None)."""
    if data is None:
        if path.is_file() and not path.is_symlink():
            path.unlink()
    elif not path.is_file() or path.read_bytes() != data:
        path.write_bytes(data)


class Undo:
    """What a failed install puts back. Made before the first write. preflight has refused a target
    with .ravdo or ravdo.toml, so both are this install's to remove."""

    def __init__(self, target: Path, block_files: list[str]):
        self.target = target
        self.missing = [p for p in (target, *target.parents) if not p.exists()]  # deepest first
        self.new_repo = not (target / ".git").exists()
        self.dirs = directories(target)
        self.blocks = {
            name: (target / name).read_bytes() if (target / name).is_file() else None
            for name in block_files
        }
        self.head = ""
        self.before: dict[str, str] | None = None  # changed_paths before the first file
        self.created: set[str] | None = None  # the new paths, once the commit is about to run
        self.paths: list[str] = []  # what the commit holds, set with `created`
        self.problems: list[str] = []

    def attempt(self, what: str, action, *args) -> None:
        """One cleanup step. A failure is noted: the others still run, and the install's own error
        stays the one that is raised."""
        try:
            action(*args)
        except Exception as err:
            self.problems.append(f"{what}: {err}")

    def run(self) -> None:
        if self.before is not None and head_commit(self.target) != self.head:
            # Removing files now would leave the tree disagreeing with the commit.
            print("ravdo: the install commit was made and is kept", file=sys.stderr)
            if self.paths:
                self.name_index_repair()
            return
        ravdo = self.target / ".ravdo"
        if ravdo.exists():
            self.attempt(".ravdo", shutil.rmtree, ravdo)
        self.attempt(config.CONFIG_NAME, (self.target / config.CONFIG_NAME).unlink, True)
        for name, data in self.blocks.items():
            self.attempt(name, put_back, self.target / name, data)
        if self.before is not None:
            self.attempt("the new and changed files", self.undo_tree)
        if self.new_repo and (self.target / ".git").is_dir():
            self.attempt(".git", shutil.rmtree, self.target / ".git")
        # Only empty directories go: rmdir refuses the others.
        new_dirs = sorted(directories(self.target) - self.dirs, key=lambda p: -len(p.parts))
        for folder in [*new_dirs, *self.missing]:
            with contextlib.suppress(OSError):
                folder.rmdir()
        for problem in self.problems:
            print(f"ravdo: warning: could not undo {problem}", file=sys.stderr)
        print(
            "ravdo: the install failed; "
            + (
                "clean up what is named above before running init again"
                if self.problems
                else "removed what this init wrote, so it can run again"
            ),
            file=sys.stderr,
        )

    def name_index_repair(self) -> None:
        """The index may still lack the commit: name the command that updates it. Not run here,
        since what ended the install (a held index.lock) may stop it too."""
        name_index_repair(self.target, self.paths, "install")

    def undo_tree(self) -> None:
        """Remove the files the install added. Runs after the block files are back, so the
        project's own ignore rules decide what counts as new."""
        if self.created is None:
            self.attempt("tracked files", restore_tracked, self.target, self.before)
        new = new_files(self.target, self.before)
        if self.created is not None:  # a commit hook's own files stay
            # Record views and links are ignored under ravdo's rules, so `created` never lists them.
            new = [
                p
                for p in new
                if p in self.created
                or p.startswith("reports/records/")
                or record_links.is_link(self.target / p)
            ]
        for rel in new:
            self.attempt(rel, (self.target / rel).unlink)


@contextlib.contextmanager
def termination_raises():
    """Inside, the first SIGTERM or SIGHUP raises Terminated instead of killing the process, and
    later ones do nothing. Yields a function that ignores both, for the cleanup: the git it runs
    inherits that. A signal the caller already ignores or handles (nohup) is left alone, as are all
    signals off the main thread, where Python cannot set handlers."""
    caught = []
    if threading.current_thread() is threading.main_thread():
        known = [getattr(signal, name, None) for name in ("SIGTERM", "SIGHUP")]  # no HUP: Windows
        caught = [s for s in known if s is not None and signal.getsignal(s) == signal.SIG_DFL]
    raised = False

    def stop(signum, _frame):
        nonlocal raised
        if not raised:
            raised = True
            raise Terminated(signum)

    def ignore():
        for signum in caught:
            signal.signal(signum, signal.SIG_IGN)

    try:
        for signum in caught:
            signal.signal(signum, stop)
        yield ignore
    finally:
        for signum in caught:
            signal.signal(signum, signal.SIG_DFL)


# --- preflight ---


def preflight(target: Path, args: argparse.Namespace) -> tuple[bool, bool]:
    """Refuse unsafe writes. Returns (is a git repo, is an existing project)."""
    if target.exists() and not target.is_dir():
        raise Refused(f"{target} is not a directory")
    probe = target
    while not probe.exists():  # a missing target inside a repo would become a nested repo
        probe = probe.parent
    if (target / ".ravdo" / "ravdo").exists() or (target / config.CONFIG_NAME).exists():
        raise Refused(
            f"ravdo is already installed in {target}; run `.ravdo/ravdo upgrade` there instead"
        )
    # Never delete what is there: it may not be ravdo's, and Undo removes .ravdo on a failure.
    if (target / ".ravdo").exists() or (target / ".ravdo").is_symlink():
        raise Refused(
            f"{target / '.ravdo'} exists but is not a ravdo install (no .ravdo/ravdo, no "
            f"{config.CONFIG_NAME}); init will not delete it: move or remove it, "
            "then run init again"
        )
    if not (init.REPO / "scaffold").is_dir():
        raise Refused(
            "init installs from a ravdo checkout (framework/ and scaffold/); "
            "run its framework/ravdo"
        )
    top = git(probe, "rev-parse", "--show-toplevel", check=False)
    is_repo = top.returncode == 0
    if is_repo and Path(top.stdout.strip()).resolve() != target:
        raise Refused(
            f"{target} is inside the git repository at {top.stdout.strip()}; install at its root"
        )
    if is_repo:
        dirty = changed_paths(target)
        if dirty and not args.allow_dirty:
            raise Refused(
                f"{target} has uncommitted changes; commit or stash them, or pass --allow-dirty "
                "(the install commit then holds only ravdo's files)"
            )
        blocked = sorted(set(dirty) & set(BLOCK_FILES))
        if blocked:
            raise Refused(
                f"{', '.join(blocked)} has uncommitted changes and ravdo adds a block to it; "
                "commit or stash it first"
            )
    existing = target.is_dir() and any(p.name != ".git" for p in target.iterdir())
    return is_repo, existing


def discovered_backends(target: Path) -> list[str]:
    """The board backends found in the bundled and project plugin directories, default first."""
    cfg = config.Config(target, config.DEFAULTS)
    names = {c[len("board-") :] for c, _, _ in plugins.discover(cfg) if c.startswith("board-")}
    return [board_backend.DEFAULT, *sorted(names - {board_backend.DEFAULT})]


def check_backend(target: Path, name: str) -> None:
    """Whether `name` resolves (PATH and explicit paths included); raises Refused when not."""
    probe = target  # a subprocess backend runs in the root, which may not exist yet
    while not probe.exists():
        probe = probe.parent
    cfg = config.Config(probe, config.merge(config.DEFAULTS, {"board": {"backend": name}}))
    try:
        board_backend.resolve(cfg).capabilities()
    except board_backend.BackendError as err:
        raise Refused(str(err)) from None


def backend_exists(target: Path, name: str) -> bool:
    try:
        check_backend(target, name)
    except Refused:
        return False
    return True


# --- the install ---


def copy_framework(target: Path, agents: list[str]) -> list[str]:
    """framework/ -> .ravdo/, file modes kept, Python caches and the worker files of agents the
    project is not set up for left out."""
    out = []
    skipped = init.skipped_framework_files(agents)
    for path in sorted(init.FRAMEWORK.rglob("*")):
        rel = path.relative_to(init.FRAMEWORK)
        if path.is_dir() or "__pycache__" in rel.parts or path.suffix == ".pyc":
            continue
        if rel.as_posix() in skipped or f".ravdo/{rel.as_posix()}" == lock.LOCAL_PRICES:
            continue
        dest = target / ".ravdo" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        shutil.copymode(path, dest)
        out.append(dest.relative_to(target).as_posix())
    return out


COMMANDS_NOTE = (
    "The project's own commands; `.ravdo/ravdo check` runs lint and test (empty ones are skipped)."
)


def answer_tables(a: init_questions.Answers, base_branch: str) -> dict:
    """What the user answered (flags, prompts or their defaults): the top layer of ravdo.toml."""
    changelog = {} if a.changelog is None else {"changelog": a.changelog}
    return {
        "ravdo": {"mode": "installed", "protocol": 1},
        "project": {
            "name": a.name,
            "prefix": a.prefix,
            "kind": a.kind,
            "stack": a.stack,
            "agents": a.agents,
            "spelling": a.spelling,
            **changelog,
        },
        "board": {"backend": a.backend},
        "policy": {"base_branch": base_branch, "push_after_integrate": a.push},
        "licensing": {"mode": a.license, "check": a.license_check, "allowlist": a.allowlist},
    }


def config_text(a: init_questions.Answers, base_branch: str, preset: presets.Preset) -> str:
    """ravdo.toml: placeholder commands < the preset < the answers (DEFAULTS sit under all)."""
    placeholders = {"commands": {"format": "", "lint": "", "test": ""}}
    data = presets.compose(placeholders, preset.config, answer_tables(a, base_branch))
    order = ["ravdo", "project", "commands", "board", "policy", "licensing"]
    data = {k: data[k] for k in order} | {k: v for k, v in data.items() if k not in order}
    header = (
        "# ravdo project settings. Defaults and every key: .ravdo/lib/ravdo/config.py.\n"
        f"{presets.header(preset.name)}\n"
    )
    return tomlwrite.dumps(data, header=header, comments={"commands": COMMANDS_NOTE})


def credits_text(a: init_questions.Answers) -> str:
    """The starter credits file: one line per registered third-party file, none yet."""
    return (
        f"# Credits\n\n{a.name} ships {a.license} (docs: .ravdo/docs/process/licensing.md).\n"
        "List every registered third-party file here, one line each:\n"
        "`- path: Author, License`. Allowed licenses: "
        f"{', '.join(a.allowlist)}.\n\nNo third-party material yet.\n"
    )


def seed_tasks(cfg: config.Config, existing: bool) -> tuple[list[str], bool]:
    """Create initial tasks through the backend. Failure warns without failing the install.
    Returns (warnings, whether the kickoff task was created)."""
    warnings, kickoff = [], True
    backend = board_backend.resolve(cfg)
    for task in [KICKOFF] + ([MAKE_CHECK_GREEN] if existing else []):
        try:
            backend.call("create", payload={**task, "status": "To Do"})
        except board_backend.BackendError as err:
            kickoff = kickoff and task is not KICKOFF
            warnings.append(
                f"skipped {task['title']} ({err}); "
                "create it with `.ravdo/ravdo backlog task create`"
            )
    return warnings, kickoff


def install(target: Path, args: argparse.Namespace) -> int:
    is_repo, existing = preflight(target, args)
    try:
        answers = init_questions.collect(
            target, args, discovered_backends(target), lambda name: backend_exists(target, name)
        )
    except init_questions.BadAnswer as err:
        raise Refused(str(err)) from None
    check_backend(target, answers.backend)
    try:
        preset = presets.choose(answers.stack, args.preset, target)
    except presets.PresetError as err:
        raise Refused(str(err)) from None
    problem = init.block_problem(target, init.init_block_files(answers.agents))
    if problem:
        raise Refused(problem)
    dest = workflow_folder(target, is_repo, answers.workflow)
    pin = pin_install(target if is_repo else None) if dest else None
    history = is_repo and bool(head_commit(target))

    undo = Undo(target, [*init.init_block_files(answers.agents), gitattributes.FILE])
    with termination_raises() as ignore_termination:
        try:
            paths, warnings, kickoff = write_and_commit(
                target, is_repo, existing, answers, preset, undo, dest, pin
            )
        except BaseException:  # Ctrl-C, SIGTERM and SIGHUP too
            ignore_termination()
            undo.run()
            raise
    if not args.preset and preset.name != answers.stack:
        warnings.insert(0, f"no preset for stack {answers.stack} yet; used {preset.name}")
    for warning in warnings:
        print(f"ravdo: warning: {warning}", file=sys.stderr)
    print(
        f"ravdo: installed v{init.version()} in {target} "
        f"({len(paths)} files, commit '{commit_message()}')"
    )
    if dest:
        if history:
            print(f"ravdo: {HISTORY_NOTE}", file=sys.stderr)
        print(
            f"ravdo: the workflow is in {dest}, a repository of its own: push it to a private "
            "remote; `.ravdo/ravdo instructions` prints the project's instructions"
        )
        if pin.note:
            print(f"ravdo: {pin.note}")
    if kickoff:
        print(
            'next: cd there, run `.ravdo/ravdo doctor`, then tell an agent "run the kickoff": '
            "the agent leads, you answer and accept"
        )
    else:
        print(
            "next: cd there and run `.ravdo/ravdo doctor`; the kickoff task was skipped, so "
            "create it first (see the warning about it)"
        )
    return 0


def commit_message() -> str:
    return f"Install ravdo v{init.version()}"


HISTORY_NOTE = (
    "warning: Git history keeps the old copies: earlier commits still hold the files that moved "
    "to the workflow repository. ravdo never rewrites history."
)


def workflow_folder(target: Path, is_repo: bool, value: str) -> Path | None:
    """The folder --workflow (or the question) names, checked before the first write; None when
    the option is off."""
    if not value:
        return None
    from . import workflow  # here: workflow.py uses this module's git helpers

    if os.environ.get(config.LINK_ENV):
        raise Refused(f"unset {config.LINK_ENV} first: it wins over the link init sets")
    if is_repo and changed_paths(target):
        raise Refused(f"{target} has uncommitted changes; the workflow option needs a clean tree")
    dest = workflow.destination(target, value)
    if (dest / config.CONFIG_NAME).exists():
        raise Refused(f"{dest} already holds a workflow ({config.CONFIG_NAME})")
    return dest


def pin_install(repo: Path | None):
    """The pin for this checkout's framework, checked before the first write; `repo` is the target
    when it is a repository already, whose git config may name a source."""
    from . import pinned  # here: pinned.py uses this module's Refused

    origin = lock.origin_source(init.REPO)
    fallback = str(init.REPO) if origin == lock.LOCAL else origin
    return pinned.plan(
        repo, init.FRAMEWORK, init.version(), lock.source_commit(init.REPO), fallback
    )


def write_and_commit(
    target: Path,
    is_repo: bool,
    existing: bool,
    answers: init_questions.Answers,
    preset: presets.Preset,
    undo: Undo,
    dest: Path | None = None,
    pin=None,
) -> tuple[list[str], list[str], bool]:
    """Everything the install writes, then its commit. Returns (committed paths, warnings,
    whether the kickoff task was created). With `dest` the workflow moves there before any commit,
    so the code repository's history never holds it, and `pin` stands for the framework."""
    target.mkdir(parents=True, exist_ok=True)
    if not is_repo:
        git(target, "init", "-q")
    undo.head = head_commit(target)
    before = undo.before = changed_paths(target)
    written = copy_framework(target, answers.agents)
    (target / config.CONFIG_NAME).write_text(
        config_text(answers, config.default_branch(target), preset), encoding="utf-8"
    )
    written.append(config.CONFIG_NAME)
    cfg = config.load(target)
    index = records.index_path(cfg)
    index_existed = bool(index and (target / index).exists())
    written += init.apply_blocks(target, cfg, preset.rules())
    plugins_readme = Path(cfg.get("plugins", "dir")) / "README.md"
    if init.write_if_missing(target / plugins_readme, PLUGINS_README):
        written.append(plugins_readme.as_posix())
    (target / cfg.get("plugins", "dir")).mkdir(parents=True, exist_ok=True)
    written += init.scaffold_project(target, cfg, sync_records=not index_existed)
    credits = cfg.get("licensing", "credits")
    if init.write_if_missing(target / credits, credits_text(answers)):
        written.append(credits)
    warnings, kickoff = seed_tasks(cfg, existing)
    if index_existed:
        warnings.append(
            f"kept the existing {index}; `.ravdo/ravdo records sync` replaces it with "
            "ravdo's records index (check reports it stale until then)"
        )
    warnings += [
        f"restored {path}: it changed during the install and is not ravdo's to change"
        for path in restore_tracked(target, before)
    ]
    written.append(
        lock.write(
            target, init.version(), lock.origin_source(init.REPO), lock.source_commit(init.REPO)
        )
    )

    undo.created = set(changed_paths(target)) - set(before)
    paths = undo.paths = sorted(set(written) | undo.created)
    if dest is None:
        commit(target, paths, commit_message())
    else:
        from . import workflow

        with workflow.undone_on_failure() as journal:
            workflow.move_out(
                journal, config.load(target), dest, commit_message(), pin, also=tuple(paths)
            )
    return paths, warnings, kickoff
