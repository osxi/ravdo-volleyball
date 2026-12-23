"""`ravdo upgrade [--check] [--to vX] [--from path|url] [--force]`: move an installed project to a
newer framework version (INS-003).

The project's own `.ravdo/` only finds the target release (a local checkout as it is, or a tag
shallow-cloned from a git url) and hands over to that release's `framework/ravdo upgrade`, run in
the project. So the templates, VERSION, migrations and changelog all come from one tree, the way
`init` runs from a checkout. The target compares the managed files with the lock hashes, replaces
`.ravdo/`, refreshes the managed blocks, runs the migrations, rewrites the lock and commits.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import blocks, changelog, config, init, install, lock, migrations, versions

Refused = install.Refused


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
        raise Refused(f"cannot read {lock.PATH}: {err}") from None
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
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.call(cmd, cwd=cfg.root, env=env)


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
    install.git(tmp, "clone", "-q", "--depth", "1", "--branch", tag, url, "release")
    return tmp / "release", lock.LOCAL if local else source


def newest_tag(url: str, tmp: Path) -> str:
    out = install.git(tmp, "ls-remote", "--tags", "--refs", url).stdout
    tags = [line.rpartition("refs/tags/")[2] for line in out.splitlines()]
    tags = [t for t in tags if t.startswith("v") and is_release(t[1:])]
    if not tags:
        raise Refused(f"{url} has no vX.Y.Z release tags; pass --to")
    return max(tags, key=lambda t: versions.parse(t[1:]))


# --- the target side: this code is the release being installed ---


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
        return 0
    if order and args.sync_agents:
        raise Refused(f"--sync-agents works at the installed version v{old}; v{new} is a release")
    edited = drift(root, recorded.get("files", {}))
    local = root / lock.LOCAL_PRICES
    price_data = local.read_bytes() if local.is_file() else None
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
            print(f"ravdo: managed files differ from the lock (upgrade needs --force):{listing}")
        print("\n\n".join(notes(old, new)) or "(no changelog entries)")
        return 0
    if install.changed_paths(root):
        raise Refused(f"{root} has uncommitted changes; commit or stash them first")
    if edited and not args.force:
        raise Refused(
            f"managed files differ from {lock.PATH}:{listing}\n"
            "move local changes out of .ravdo/ (plugins go in .ravdo-plugins/), "
            "or pass --force to replace them"
        )
    shutil.rmtree(root / ".ravdo")
    install.copy_framework(root, cfg.get("project", "agents"))
    if price_data is not None:
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(price_data)
    init.apply_blocks(root, cfg)
    drop_claude_block(root, cfg)
    try:
        applied = migrations.run(root, old, new)
    except ValueError as err:  # a malformed migration; the tree was clean, so git undoes it all
        raise Refused(
            f"migration failed: {err}; nothing was committed. "
            "Undo with `git restore . && git clean -fd`"
        ) from None
    lock.write(root, new, label, lock.source_commit(init.REPO))
    paths = sorted(install.changed_paths(root))
    if args.sync_agents:
        message = f"Sync ravdo agent files (v{old})"
        install.commit(root, paths, message)
        print(f"ravdo: synced agent files for {', '.join(cfg.get('project', 'agents'))}")
        print(f"ravdo: {len(paths)} files changed, commit '{message}'")
        return 0
    message = f"Upgrade ravdo v{old} -> v{new}"
    install.commit(root, paths, message)
    print("\n\n".join(notes(old, new)))
    print(f"ravdo: migrations applied: {', '.join(applied) or 'none'}")
    if edited:
        noun = "file" if len(edited) == 1 else "files"
        print(f"ravdo: replaced {len(edited)} locally edited managed {noun}:{listing}")
        print("ravdo: the previous contents are in the commit before the upgrade commit")
    print(f"ravdo: upgraded v{old} -> v{new} ({len(paths)} files, commit '{message}')")
    return 0


def drop_claude_block(root: Path, cfg: config.Config) -> None:
    """A project without claude has no ravdo block in CLAUDE.md: the block is removed, and the file
    with it when nothing else is in it. Text outside the block stays."""
    if "CLAUDE.md" not in init.agent_files(cfg.get("project", "agents")):
        blocks.remove(root / "CLAUDE.md", blocks.MD, "# CLAUDE.md")
