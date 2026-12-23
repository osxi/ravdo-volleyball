"""`ravdo upgrade [--check] [--to vX] [--from path|url] [--force]`: move an installed project to a
newer framework version (INS-003).

The project's own `.ravdo/` only finds the target release (a local checkout as it is, or a tag
shallow-cloned from a git url) and hands over to that release's `framework/ravdo upgrade`, run in
the project. So the templates, VERSION, migrations and changelog all come from one tree, the way
`init` runs from a checkout. The target compares the managed files with the lock hashes, replaces
`.ravdo/`, refreshes the managed blocks, runs the migrations, rewrites the lock and commits. An
upgrade that fails or ends by Ctrl-C, SIGTERM or SIGHUP restores no tracked file: before the commit
it prints the command that does, after it the commit is kept and the index repair is named.
"""

import argparse
import contextlib
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

from . import blocks, changelog, config, init, install, lock, migrations, versions

Refused = install.Refused
STOPPED = (
    "An earlier upgrade stopped before its commit and the tree may be partly upgraded. It was "
    "clean before"
)
STARTED = "ravdo-upgrade-started"  # in the git directory; see note_started


def parse(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="ravdo upgrade", description="Upgrade the installed ravdo.")
    p.add_argument("--check", action="store_true", help="report the available version only")
    p.add_argument("--to", help="release tag to fetch, e.g. v0.2.0 (default: the newest tag)")
    p.add_argument(
        "--from", dest="source", help="a ravdo checkout or a git url (default: the lock's source)"
    )
    p.add_argument("--force", action="store_true", help="replace managed files edited locally")
    p.add_argument(
        "--sync-agents",
        action="store_true",
        help="re-sync the agent files with [project] agents at the installed version",
    )
    p.add_argument("--label", help=argparse.SUPPRESS)  # the lock's source, set by the hand-over
    return p.parse_args(argv)


def main(cfg: config.Config, argv: list[str]) -> int:
    args = parse(argv)
    if cfg.is_self:
        print("ravdo: self-hosted: nothing to upgrade")
        return 0
    try:
        if is_target(cfg) and not args.source and not args.to:
            return apply(cfg, args)
        return hand_over(cfg, args)
    except Refused as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1


def is_target(cfg: config.Config) -> bool:
    """True when this code is a ravdo checkout, not the project's installed .ravdo/."""
    return init.FRAMEWORK != (cfg.root / ".ravdo").resolve()


def is_release(version: str) -> bool:
    try:
        versions.parse(version)
    except ValueError:
        return False
    return True


def read_lock(root: Path) -> dict:
    try:
        data = json.loads((root / lock.PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise Refused(f"cannot read {lock.PATH}: {err}{stopped_note(root)}") from None
    if not isinstance(data, dict) or not is_release(str(data.get("version", ""))):
        raise Refused(f"{lock.PATH} has no valid version")
    return data


# --- the installed side: find the release and hand over ---


def hand_over(cfg: config.Config, args: argparse.Namespace) -> int:
    source = args.source or read_lock(cfg.root).get("source", lock.LOCAL)
    if source == lock.LOCAL:
        raise Refused(
            "this install came from a local checkout; pass --from <checkout or git url> [--to vX]"
        )
    with tempfile.TemporaryDirectory(prefix="ravdo-upgrade-") as tmp:
        src, label = fetch(source, args.to, Path(tmp))
        entry = src / "framework" / "ravdo"
        if not entry.is_file() or not (src / "framework" / "VERSION").is_file():
            raise Refused(f"{source} is not a ravdo release (no framework/ravdo and VERSION)")
        flags = [
            f
            for f, on in (
                ("--check", args.check),
                ("--force", args.force),
                ("--sync-agents", args.sync_agents),
            )
            if on
        ]
        cmd = [sys.executable, str(entry), "upgrade", "--label", label, *flags]
        # No bytecode in the release (it would mark its commit -dirty in the lock). The target
        # replaces this .ravdo/, so nothing here may run after it returns.
        env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "RAVDO_UPGRADE_NEXT_COMMAND": next_command(args, source),
        }
        return run_target(cmd, cfg.root, env)


def run_target(cmd: list[str], root: Path, env: dict) -> int:
    """Run the target release's upgrade and wait for it, interrupted or not: it has to say what it
    left, and subprocess.call would SIGKILL it on Ctrl-C."""
    with subprocess.Popen(cmd, cwd=root, env=env) as target, signals_passed_to(target):
        code = target.wait()
    return code if code >= 0 else 128 - code  # killed by a signal: the shell's exit status


@contextlib.contextmanager
def signals_passed_to(child: subprocess.Popen):
    """Inside, SIGTERM and SIGHUP are passed on to `child`, and Ctrl-C does nothing here: the
    terminal sends it to the child too, and a second one could cut its report short. Entered after
    the child started, so it inherits none of this. A signal the caller ignores (nohup) or handles
    is left alone."""

    def forward(signum, _frame):
        child.send_signal(signum)

    def wait_on(_signum, _frame):
        pass

    previous = {}
    try:
        for name, handler in (("SIGINT", wait_on), ("SIGTERM", forward), ("SIGHUP", forward)):
            signum = getattr(signal, name, None)  # no SIGHUP on Windows
            untouched = (signal.SIG_DFL, signal.default_int_handler)
            if signum is not None and signal.getsignal(signum) in untouched:
                previous[signum] = signal.signal(signum, handler)
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def fetch(source: str, tag: str | None, tmp: Path) -> tuple[Path, str]:
    """(release checkout, the source the lock records). A directory without --to is used as it
    is; otherwise the tag (default: the newest vX.Y.Z) is shallow-cloned into tmp."""
    path = Path(source).expanduser()
    local = path.is_dir()
    if local and not tag:
        return path.resolve(), lock.LOCAL
    url = path.resolve().as_uri() if local else source
    if not tag:
        tag = newest_tag(url, tmp)
    tag = tag if tag.startswith("v") else "v" + tag
    try:
        install.git(tmp, "clone", "-q", "--depth", "1", "--branch", tag, url, "release")
    except Refused:
        # Diagnose a missing tag without hiding other clone failures (network, permissions).
        found = install.git(tmp, "ls-remote", "--tags", "--refs", url, check=False)
        if found.returncode == 0:
            tags = sorted(line.rpartition("refs/tags/")[2] for line in found.stdout.splitlines())
            if tag not in tags:
                raise Refused(
                    f"tag {tag} not found at {source}\navailable tags: {', '.join(tags) or 'none'}"
                ) from None
        raise
    return tmp / "release", lock.LOCAL if local else source


def newest_tag(url: str, tmp: Path) -> str:
    out = install.git(tmp, "ls-remote", "--tags", "--refs", url).stdout
    tags = [line.rpartition("refs/tags/")[2] for line in out.splitlines()]
    tags = [t for t in tags if t.startswith("v") and is_release(t[1:])]
    if not tags:
        raise Refused(f"{url} has no vX.Y.Z release tags; pass --to")
    return max(tags, key=lambda t: versions.parse(t[1:]))


# --- the target side: this code is the release being installed ---


def next_command(args: argparse.Namespace, source: str) -> str:
    command = [".ravdo/ravdo", "upgrade", "--from", source]
    if args.to:
        command += ["--to", args.to]
    if args.force:
        command.append("--force")
    if args.sync_agents:
        command.append("--sync-agents")
    return shlex.join(command)


def next_step(args: argparse.Namespace, label: str) -> None:
    if label == lock.LOCAL:
        print("ravdo: source: local means a checkout; its path is not stored in the lock")
    source = str(init.REPO) if label == lock.LOCAL else label
    command = os.environ.get("RAVDO_UPGRADE_NEXT_COMMAND") or next_command(args, source)
    print(f"next: {command}")


def managed_message(listing: str) -> str:
    return (
        f"managed files differ from {lock.PATH}:{listing}\n"
        "move local changes out of .ravdo/ (plugins go in .ravdo-plugins/), "
        "or pass --force to replace them"
    )


def drift(root: Path, recorded: dict[str, str]) -> list[str]:
    """Managed files whose hash differs from the lock, plus files added or removed since."""
    now = lock.managed_files(root)
    return sorted(p for p in set(now) | set(recorded) if now.get(p) != recorded.get(p))


def notes(old: str, new: str) -> list[str]:
    path = init.FRAMEWORK / "CHANGELOG.md"
    if not path.is_file():
        return []
    return changelog.entries(path.read_text(encoding="utf-8"), old, new)


def apply(cfg: config.Config, args: argparse.Namespace) -> int:
    root, label = cfg.root, args.label or lock.LOCAL
    recorded = read_lock(root)
    old, new = str(recorded["version"]), init.version()
    order = versions.compare(new, old)
    if order < 0:
        raise Refused(f"v{new} is older than the installed v{old}; upgrade does not downgrade")
    if order == 0 and not args.sync_agents:
        print(f"ravdo: up to date (v{old})")
        if args.check:
            next_step(args, label)
        return 0
    if order and args.sync_agents:
        raise Refused(f"--sync-agents works at the installed version v{old}; v{new} is a release")
    edited = drift(root, recorded.get("files", {}))
    local = root / lock.LOCAL_PRICES
    local_before = price_data = local.read_bytes() if local.is_file() else None
    seed = ".ravdo/data/telemetry_prices.json"
    # Older refreshes edited the managed seed. Move those bytes into the override on upgrade.
    if seed in edited and seed in recorded.get("files", {}) and (root / seed).is_file():
        if price_data is None:
            price_data = (root / seed).read_bytes()
        edited.remove(seed)
    listing = "".join(f"\n  {p}" for p in edited)
    if args.check:
        print(f"ravdo: installed v{old}; available v{new} (source: {label})")
        if edited:
            print(f"ravdo: {managed_message(listing)}")
        print("\n\n".join(notes(old, new)) or "(no changelog entries)")
        next_step(args, label)
        return 0
    if install.changed_paths(root):
        message = f"{root} has uncommitted changes; commit or stash them first{stopped_note(root)}"
        if edited:
            message += "\n" + managed_message(listing)
        raise Refused(message)
    if edited and not args.force:
        raise Refused(managed_message(listing))
    problem = init.block_problem(root, block_files(root, cfg))
    if problem:
        raise Refused(problem)
    if args.sync_agents:
        message = f"Sync ravdo agent files (v{old})"
    else:
        message = f"Upgrade ravdo v{old} -> v{new}"
    head = install.head_commit(root)
    paths: list[str] = []  # what the commit holds, filled just before it
    with install.termination_raises() as ignore_termination:
        try:
            note_started(root, head)
            shutil.rmtree(root / ".ravdo")
            install.copy_framework(root, cfg.get("project", "agents"))
            if price_data is not None:
                local.parent.mkdir(parents=True, exist_ok=True)
                local.write_bytes(price_data)
            init.apply_blocks(root, cfg)
            drop_claude_block(root, cfg)
            try:
                applied = migrations.run(root, old, new)
            except Exception as err:
                raise Refused(f"migration failed: {err}") from None
            lock.write(root, new, label, lock.source_commit(init.REPO))
            paths += sorted(install.changed_paths(root))
            commit_with_repair(root, paths, message)
            marker_path(root).unlink(missing_ok=True)
        except (KeyboardInterrupt, install.Terminated) as err:
            ignore_termination()
            return report_stop(root, err, head, paths, local_before)
        except Exception as err:
            if install.head_commit(root) == head:
                report_restore(root, local_before)
            raise Refused(str(err)) from None
    if args.sync_agents:
        print(f"ravdo: synced agent files for {', '.join(cfg.get('project', 'agents'))}")
        print(f"ravdo: {len(paths)} files changed, commit '{message}'")
        return 0
    print("\n\n".join(notes(old, new)))
    print(f"ravdo: migrations applied: {', '.join(applied) or 'none'}")
    if edited:
        noun = "file" if len(edited) == 1 else "files"
        print(f"ravdo: replaced {len(edited)} locally edited managed {noun}:{listing}")
        print("ravdo: the previous contents are in the commit before the upgrade commit")
    print(f"ravdo: upgraded v{old} -> v{new} ({len(paths)} files, commit '{message}')")
    return 0


def report_stop(
    root: Path, err: BaseException, head: str, paths: list[str], prices: bytes | None
) -> int:
    """Say what an interrupted upgrade left and how to go on; returns the exit status. `head` is the
    commit it started from, `prices` the local price override it found: git does not track that
    file, so without a new commit it is put back here. Nothing else is restored."""
    signum = getattr(err, "signum", signal.SIGINT)  # KeyboardInterrupt has none
    name = "Ctrl-C" if signum == signal.SIGINT else signal.Signals(signum).name
    previous = signal.signal(signal.SIGINT, signal.SIG_IGN)  # a second Ctrl-C; git inherits this
    try:
        committed = install.head_commit(root) != head
        with contextlib.suppress(OSError):  # after SIGHUP the terminal may be gone
            print(f"ravdo: upgrade stopped by {name}", file=sys.stderr)
        if committed:
            with contextlib.suppress(OSError):
                print("ravdo: the commit was made and is kept", file=sys.stderr)
                if paths:  # an empty list would make the repair reset every path
                    install.name_index_repair(root, paths, "upgrade")
        else:
            report_restore(root, prices)
    finally:
        signal.signal(signal.SIGINT, previous)
    return 128 + signum


def report_restore(root: Path, prices: bytes | None) -> None:
    """Put back only the ignored override and name the restore for an uncommitted upgrade."""
    problem = put_back_prices(root, prices)
    with contextlib.suppress(OSError):  # a closed terminal must not prevent the put-back
        if problem:
            print(f"ravdo: warning: {problem}", file=sys.stderr)
        print(
            "ravdo: nothing was committed, and the tree may be partly upgraded. It was "
            "clean before; restore it (this removes files created since) with:\n"
            f"  {restore_command(root)}",
            file=sys.stderr,
        )


def marker_path(root: Path) -> Path:
    gitdir = install.git(root, "rev-parse", "--absolute-git-dir").stdout.strip()
    return Path(gitdir) / STARTED


def note_started(root: Path, head: str) -> None:
    """Remember the commit an upgrade began from, in the git directory. A stop that shows nothing
    (closed terminal, SIGKILL) leaves it, so the next upgrade or doctor can name the restore."""
    marker_path(root).write_text(head + "\n")


def unfinished_upgrade(root: Path) -> str:
    """The restore command when an earlier upgrade stopped before its commit and left the tree
    changed, else "". No marker, a new commit since, or a clean tree means nothing to restore."""
    try:
        started = marker_path(root).read_text().strip()
    except (OSError, subprocess.SubprocessError, Refused):  # no marker, or not a git tree
        return ""
    if started != install.head_commit(root) or not install.changed_paths(root):
        marker_path(root).unlink(missing_ok=True)  # restored or committed since: nothing to name
        return ""
    return restore_command(root)


def stopped_note(root: Path) -> str:
    """A line for a refusal: how to restore a tree an earlier upgrade left partly upgraded."""
    restore = unfinished_upgrade(root)
    return f"\n{STOPPED}; restore it with:\n  {restore}" if restore else ""


def put_back_prices(root: Path, data: bytes | None) -> str:
    """Give the local price override its old state; returns why that failed, or ""."""
    path = root / lock.LOCAL_PRICES
    try:
        if data is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
        install.put_back(path, data)
    except OSError as err:
        return f"could not put back {lock.LOCAL_PRICES}: {err}"
    return ""


def restore_command(root: Path) -> str:
    """The shell command that gives a tree that was clean before upgrade HEAD's state again. The
    last step removes new framework files that the project's ignore rules hide from the one before;
    it keeps local files (*.local.*). The marker an upgrade leaves is removed last."""
    git = ["git", "-C", str(root)]
    steps = (
        [*git, "restore", "--staged", "--worktree", "."],
        [*git, "clean", "-fdq"],
        [*git, "clean", "-fdqx", "-e", "*.local.*", "--", ".ravdo"],
        ["rm", "-f", "--", str(marker_path(root))],  # the hint ends once the tree is restored
    )
    return " && ".join(shlex.join(step) for step in steps)


def commit_with_repair(root: Path, paths: list[str], message: str) -> None:
    """Keep a completed commit and name the index repair if its final update fails."""
    before = install.head_commit(root)
    try:
        install.commit(root, paths, message)
    except Exception:
        if install.head_commit(root) != before:
            print("ravdo: the commit was made and is kept", file=sys.stderr)
            install.name_index_repair(root, paths, "upgrade")
        raise


def block_files(root: Path, cfg: config.Config) -> list[str]:
    """The block files upgrade must be able to read. Without claude, CLAUDE.md is read only to
    drop a block, so one that has none is the project's own, in any encoding."""
    names = init.init_block_files(cfg.get("project", "agents"))
    if "CLAUDE.md" in names:
        return names
    try:
        if not blocks.mentions((root / "CLAUDE.md").read_bytes(), blocks.MD):
            return names
    except OSError:
        pass  # block_problem skips a missing file and names an unreadable one
    return list(init.TEXT_BLOCK_FILES)


def drop_claude_block(root: Path, cfg: config.Config) -> None:
    """A project without claude has no ravdo block in CLAUDE.md: the block is removed, and the file
    with it when nothing else is in it. Text outside the block stays. A CLAUDE.md that is the same
    file as AGENTS.md (a link either way) is left alone: the block in it is AGENTS.md's."""
    if "CLAUDE.md" in init.agent_files(cfg.get("project", "agents")):
        return
    claude, agents = root / "CLAUDE.md", root / "AGENTS.md"
    if claude.exists() and claude.samefile(agents):
        return
    blocks.remove(claude, blocks.MD, "# CLAUDE.md")
