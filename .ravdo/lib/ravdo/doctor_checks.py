"""Doctor findings beyond tool presence (INS-004): managed files, ravdo.toml keys, a newer
release, optional tools and the board backend's capabilities call.

Each function takes the config and doctor's `line(ok, text, required)` printer where it can fail;
`print`-only functions report information and never change doctor's exit code.
"""

import difflib
import os
import re
import shlex
import shutil
import subprocess
import tomllib

from . import (
    adapter,
    board_backend,
    config,
    lock,
    pinned,
    presets,
    upgrade,
    versions,
    worker_sandbox,
    worker_state,
)

TAG_TIMEOUT = 10  # seconds for the remote tag listing; doctor must not hang offline
OPTIONAL_TOOLS = ("herdr", "claude", "codex")
# Keys the code reads with its own default, so config.DEFAULTS does not list them (adding them
# there would change the config shape and need a migration).
OPTIONAL_KEYS = (
    "project.changelog",
    "check.changelog_guard",
    "worker.launcher",
    "worker.monitor",
    "worker.notifier",
    "worker.sandbox",
    "worker.sandbox_write",
    "release.adapter",
    "telemetry.store",
    "telemetry.branch_regex",
    "telemetry.merge_subject",
    "telemetry.done_subject",
    "telemetry.fix_subject",
)
# Tables whose keys the project chooses (on top of the empty tables in config.DEFAULTS).
OPEN_TABLES = ("commands", "board.cli", "models.tiers", "worker.approvals")


def integrity_lines(cfg: config.Config, line) -> None:
    """Managed files (everything under .ravdo/) against the hashes in .ravdo/lock.json."""
    if cfg.is_self:
        return
    restore = upgrade.unfinished_upgrade(cfg.root)
    if restore:
        line(False, f"{upgrade.STOPPED}; restore it (this removes files created since) with:")
        print(f"fix:    {restore}")
    if stopped := pinned.stopped_text(cfg.root):
        line(False, stopped)
    if pinned.is_pinned(cfg.root):
        try:
            title, source = pinned.title(cfg.root), pinned.source(cfg.root)
            pinned.ready(cfg.root)
        except (upgrade.Refused, OSError) as err:
            line(False, str(err))
            return
        line(True, f"managed files match {pinned.PIN} ({title}, from {pinned.shown(source)})")
        return
    if not (cfg.root / lock.PATH).is_file():
        print(f"info    no {lock.PATH}; managed files not verified")
        return
    try:
        recorded = upgrade.read_lock(cfg.root).get("files", {})
    except upgrade.Refused as err:
        line(False, str(err))
        return
    now = lock.managed_files(cfg.root)
    differ = upgrade.drift(cfg.root, recorded)
    left = upgrade.leftovers(cfg.root, differ)
    if left:
        more = f" and {len(left) - 5} more" if len(left) > 5 else ""
        line(
            False,
            f"{len(left)} files in .ravdo/ are left from another ravdo version, which this clone "
            f"had pinned: {', '.join(left[:5])}{more}",
        )
        if others := pinned.strays(cfg.root)[1]:  # git has no copy, and the command deletes them
            print(f"fix:    move {', '.join(others)} out of .ravdo/ first")
        print(f"fix:    {pinned.CLEAR}")
    problems = [
        ("modified" if path in recorded and path in now else "added" if path in now else "removed")
        + f": {path}"
        for path in differ
        if path not in left
    ]
    for note in problems:
        line(False, f"managed file {note}")
    if problems:
        print(
            "fix:    keep local changes out of .ravdo/ (plugins go in .ravdo-plugins/), "
            "or `.ravdo/ravdo upgrade --force` to restore"
        )
    elif not left:
        line(True, f"managed files match {lock.PATH} ({len(now)} files)")


def unknown_keys(raw: dict) -> list[str]:
    """Messages for keys in a parsed ravdo.toml that ravdo does not read."""
    leaves = set(presets.known_keys()) | set(OPTIONAL_KEYS)
    open_tables = presets.free_form_prefixes() | set(OPEN_TABLES)
    tables = {".".join(p.split(".")[:i]) for p in leaves for i in range(1, p.count(".") + 1)}
    out = []

    def walk(node: dict, prefix: str) -> None:
        for name, value in node.items():
            path = f"{prefix}{name}"
            if path in open_tables or path in leaves:
                continue
            if path in tables and isinstance(value, dict):
                walk(value, f"{path}.")
                continue
            siblings = sorted(
                {p[len(prefix) :].split(".")[0] for p in leaves | tables if p.startswith(prefix)}
            )
            guess = difflib.get_close_matches(name, siblings, n=1)
            shown = f"[{path}]" if isinstance(value, dict) else path
            hint = ""
            if guess:
                named = f"[{prefix}{guess[0]}]" if f"{prefix}{guess[0]}" in tables else guess[0]
                hint = f" (did you mean {named}?)"
            out.append(f"ravdo.toml: unknown key {shown}{hint}")

    walk(raw, "")
    return out


def config_key_lines(cfg: config.Config, line) -> None:
    path = cfg.workflow / config.CONFIG_NAME
    if not path.is_file():
        return
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        line(False, f"{config.CONFIG_NAME} cannot be read: {err}")
        return
    found = unknown_keys(raw)
    for note in found:
        line(False, note)
    if not found:
        line(True, f"{config.CONFIG_NAME} keys are all known")


def command_tool(command: str) -> str | None:
    """Find the leading tool through simple assignments, with or without `env`."""
    words = command.split()
    if not words:
        return None
    first = words[0]
    assignment = r"[A-Za-z_][A-Za-z_0-9]*="
    if first != "env" and not re.match(assignment, first):
        return first
    try:
        words = shlex.split(command)
    except ValueError:
        return first  # Keep malformed shell text from crashing doctor.
    for word in words[1:] if first == "env" else words:
        if first == "env" and word.startswith("-"):
            return first  # Options need their own parsing; only assignments are unwrapped.
        if not ("=" in word if first == "env" else re.match(assignment, word)):
            return word
    return first if first == "env" else None  # Bare assignments alone have no tool.


GODOT_TOOL = ".ravdo/presets/godot/godot-tool"


def godot_lines(cfg: config.Config, line) -> None:
    """Godot tests need the project's GdUnit4 addon; the preset's wrapper words the finding."""
    tests = (cfg.get("commands", "test"), cfg.get("commands", "test_full"))
    if not any(f"{GODOT_TOOL} test" in str(cmd) for cmd in tests):
        return
    if not (cfg.root / GODOT_TOOL).is_file():
        return
    done = subprocess.run(
        ["sh", GODOT_TOOL, "doctor"], cwd=cfg.root, capture_output=True, text=True, check=False
    )
    if done.returncode == 1:
        line(False, done.stderr.strip().removeprefix("godot-tool: "))  # `test` fails without it


RAILS_TOOL = ".ravdo/presets/rails/rails-tool"


def rails_lines(cfg: config.Config, line) -> None:
    """Without test_full, --full runs the fast test, which leaves out rspec system specs; the
    preset's wrapper detects rspec and words the finding."""
    if cfg.get("commands", "test_full"):
        return
    test = str(cfg.get("commands", "test"))
    if not re.search(rf"{re.escape(RAILS_TOOL)} test(?![\w-])", test):
        return
    if not (cfg.root / RAILS_TOOL).is_file():
        return
    done = subprocess.run(
        ["sh", RAILS_TOOL, "doctor"], cwd=cfg.root, capture_output=True, text=True, check=False
    )
    if done.returncode == 1:
        line(False, done.stderr.strip(), required=False)


def sandbox_lines(cfg: config.Config, line) -> None:
    """Run bubblewrap once. Not a doctor failure: a launch refuses by itself, and a machine that
    launches no workers (CI) needs none of it."""
    if "claude" not in cfg.get("project", "agents", default=[]):
        return
    try:
        if worker_sandbox.mode(cfg) == "off":
            print('info    worker sandbox: off ([worker] sandbox = "off")')
            return
        reason = worker_sandbox.unavailable()
        if reason:
            reason += f". `worker launch` will refuse Claude workers. {worker_sandbox.OPT_OUT}"
    except (worker_state.Refused, OSError) as err:
        line(False, str(err))
        return
    line(reason is None, reason or "worker sandbox: bubblewrap runs and holds", required=False)


def tool_lines(cfg: config.Config) -> None:
    """Optional tools and the pinned Backlog.md, as information."""
    for tool in OPTIONAL_TOOLS:
        print(f"info    {tool}: {'found' if shutil.which(tool) else 'not found'}")
    if cfg.get("board", "backend") in (None, "", board_backend.DEFAULT):
        pinned = cfg.get("board", "backlog_version")
        print(f"info    backlog.md {pinned} (pinned; npx fetches it on first use)")


def release_lines(cfg: config.Config) -> None:
    """Is a newer tagged release available at the source the lock records? Information only."""
    if cfg.is_self or not ((cfg.root / lock.PATH).is_file() or pinned.is_pinned(cfg.root)):
        return
    try:
        recorded = upgrade.installed(cfg.root)
    except upgrade.Refused:
        return  # integrity_lines reports it
    source, installed = str(recorded.get("source", lock.LOCAL)), str(recorded["version"])
    if source == lock.LOCAL:
        print(
            "info    newer release check skipped: installed from a local checkout "
            "(`.ravdo/ravdo upgrade --check --from <checkout or git url>`)"
        )
        return
    try:
        newest = newest_release(source)
    except (OSError, subprocess.SubprocessError, ValueError) as err:
        shown = pinned.shown(f"{source} ({short(err)})")
        print(f"info    could not check for a newer release at {shown}")
        return
    if newest and versions.compare(newest, installed) > 0:
        print(
            f"info    newer release v{newest} available (installed v{installed}); "
            "see `.ravdo/ravdo upgrade --check`"
        )
    else:
        print(f"info    ravdo v{installed} is the newest release")


def newest_release(source: str) -> str:
    """The highest vX.Y.Z tag at `source` without the leading v ("" when it has none)."""
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",  # never ask for credentials
        "GIT_SSH_COMMAND": "ssh -o BatchMode=yes",
    }
    done = subprocess.run(
        ["git", "ls-remote", "--tags", "--refs", source],
        capture_output=True,
        text=True,
        check=False,
        env=env,
        timeout=TAG_TIMEOUT,
    )
    if done.returncode:
        raise ValueError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else "failed")
    tags = [row.rpartition("refs/tags/")[2] for row in done.stdout.splitlines()]
    found = [t[1:] for t in tags if t.startswith("v") and upgrade.is_release(t[1:])]
    return max(found, key=versions.parse, default="")


def short(err: Exception) -> str:
    if isinstance(err, subprocess.TimeoutExpired):
        return f"timed out after {TAG_TIMEOUT}s"
    return (str(err).splitlines() or [type(err).__name__])[0]


def capabilities_lines(cfg: config.Config, line) -> None:
    """Call an external board backend's capabilities verb; a failure is a problem.

    The bundled backend runs in process and is covered by its conformance suite; it is not called.
    """
    try:
        backend = board_backend.resolve(cfg)
    except board_backend.BackendError:
        return  # board_lines reports it
    if backend.in_process or not backend.path.is_file():
        return
    try:
        caps = backend.capabilities()
    except adapter.AdapterError as err:
        line(False, f"board capabilities: {err}")
        return
    verbs = len(caps["verbs"])
    line(True, f"board capabilities: {caps['name']} ({verbs} verbs, protocol {caps['protocol']})")
