"""`ravdo init [dir]`: install the framework into a directory and make the install its own commit.

Works for a missing or empty directory, a fresh `git init` and an existing project. It never
overwrites a file: AGENTS.md, CLAUDE.md and .gitignore get a managed block appended, everything
else is written only when missing (an existing backlog/ stays as it is). The commit is built in a
temporary index from HEAD plus ravdo's files, so the user's staged and unstaged changes stay out of
it (--allow-dirty). `init --self` sets up the ravdo repo itself (init.py).
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import (
    board_backend,
    config,
    init,
    init_questions,
    lock,
    plugins,
    presets,
    records,
    tomlwrite,
)

BLOCK_FILES = ("AGENTS.md", "CLAUDE.md", ".gitignore")
PLUGINS_README = """# Project plugins

An executable `ravdo-<name>` here adds `.ravdo/ravdo <name>`; `ravdo-board-<name>` is a board
backend. This folder belongs to the project: upgrades never touch it and `.ravdo/lock.json` never
lists it. Contract: `.ravdo/docs/process/plugins.md`.
"""
KICKOFF = {
    "title": "[HU-001] Kickoff: vision, charter, first records and tasks",
    "labels": ["P0", "size-M", "lane-human"],
    "milestone": "m-2",
    "priority": "high",
    "type": "human",
    "body": '## Objective\nRun the kickoff with the human: say "run the kickoff" '
    "to an agent, which follows "
    "`.ravdo/docs/process/kickoff.md` (new or existing project).\n\n## Why (user value)\n"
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
        "`.ravdo/ravdo check` prints All checks passed. and runs lint and test (none skipped)",
    ],
}


class Refused(Exception):
    """The install cannot go ahead; nothing has been written."""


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


# --- git ---


def git(
    root: Path, *args: str, env: dict | None = None, data: str | None = None, check: bool = True
) -> subprocess.CompletedProcess:
    done = subprocess.run(
        ["git", *args], cwd=root, env=env, input=data, capture_output=True, text=True, check=False
    )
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
    seeding), except the block files ravdo appends to. Returns the restored paths."""
    changed = [
        path
        for path, xy in changed_paths(root).items()
        if path not in before and xy != "??" and path not in BLOCK_FILES
    ]
    if changed:
        git(root, "--literal-pathspecs", "checkout", "-q", "--", *changed)
    return sorted(changed)


def commit(root: Path, paths: list[str], message: str) -> None:
    """Commit `paths` on top of HEAD (or as the first commit) with hooks, through a temp index;
    then the real index takes the committed version of those paths and keeps everything else."""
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


# --- preflight ---


def preflight(target: Path, args: argparse.Namespace) -> tuple[bool, bool]:
    """Refuse unsafe writes. Returns (is a git repo, is an existing project)."""
    if target.exists() and not target.is_dir():
        raise Refused(f"{target} is not a directory")
    probe = target
    while not probe.exists():  # a missing target inside a repo would become a nested repo
        probe = probe.parent
    if (
        (target / ".ravdo").exists()
        or (target / ".ravdo").is_symlink()
        or (target / config.CONFIG_NAME).exists()
    ):
        raise Refused(
            f"ravdo is already installed in {target}; run `.ravdo/ravdo upgrade` there instead"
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
    return {
        "ravdo": {"mode": "installed", "protocol": 1},
        "project": {
            "name": a.name,
            "prefix": a.prefix,
            "kind": a.kind,
            "stack": a.stack,
            "agents": a.agents,
            "spelling": a.spelling,
        },
        "board": {"backend": a.backend},
        "policy": {"base_branch": base_branch, "push_after_integrate": a.push},
        "licensing": {"mode": a.license},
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


def seed_tasks(cfg: config.Config, existing: bool) -> list[str]:
    """Create initial tasks through the backend. Failure warns without failing the install."""
    warnings = []
    backend = board_backend.resolve(cfg)
    for task in [KICKOFF] + ([MAKE_CHECK_GREEN] if existing else []):
        try:
            backend.call("create", payload={**task, "status": "To Do"})
        except board_backend.BackendError as err:
            warnings.append(
                f"skipped {task['title']} ({err}); "
                "create it with `.ravdo/ravdo backlog task create`"
            )
    return warnings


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

    target.mkdir(parents=True, exist_ok=True)
    if not is_repo:
        git(target, "init", "-q")
    before = changed_paths(target)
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
    warnings = seed_tasks(cfg, existing)
    if not args.preset and preset.name != answers.stack:
        warnings.insert(0, f"no preset for stack {answers.stack} yet; used {preset.name}")
    if index_existed:
        warnings.append(
            f"kept the existing {index}; `.ravdo/ravdo records sync` replaces it with "
            "ravdo's records index (check reports it stale until then)"
        )
    warnings += [
        f"restored {path}: it changed during the install and is not ravdo's to change"
        for path in restore_tracked(target, before)
    ]
    written.append(lock.write(target, init.version(), lock.LOCAL, lock.source_commit(init.REPO)))

    paths = sorted(set(written) | (set(changed_paths(target)) - set(before)))
    message = f"Install ravdo v{init.version()}"
    commit(target, paths, message)
    for warning in warnings:
        print(f"ravdo: warning: {warning}", file=sys.stderr)
    print(
        f"ravdo: installed v{init.version()} in {target} ({len(paths)} files, commit '{message}')"
    )
    print('next: cd there, run `.ravdo/ravdo doctor`, then ask an agent to "run the kickoff"')
    return 0
