"""The pinned framework of a project (ADR-0009 point 8, ADR-0011).

The entry file (`framework/ravdo`) fetches, checks and unpacks a pinned release, because it runs
before anything here exists. This module loads it for the commands that make, change or drop a pin:
`framework pin|commit`, `workflow external`, `init --workflow`, `upgrade` and `worker prepare`.
"""

import contextlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import init, install, lock

FOLDER = ".ravdo"
IGNORE_TEXT = (
    "# Everything else here is unpacked by ./ravdo.\n/*\n!/.gitignore\n!/pin.json\n!/ravdo\n"
)


def _load():
    path = init.FRAMEWORK / "ravdo"
    loader = importlib.machinery.SourceFileLoader("ravdo_entry", str(path))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(module)
    return module


entry = _load()
shown = entry.shown
PIN = f"{FOLDER}/{entry.PIN}"
IGNORE = f"{FOLDER}/{entry.IGNORE}"
STAMP = f"{FOLDER}/{entry.STAMP}"
LOCK = f"{FOLDER}/{entry.LOCK}"
TRACKED = (IGNORE, PIN, f"{FOLDER}/{entry.ENTRY}")
# In the git directory while `framework pin|commit` runs (framework.py), and set for the hooks of
# its commit, which may run `check`.
SWITCH, SWITCHING = "ravdo-framework-switch", "RAVDO_FRAMEWORK_SWITCH"
# What removes the files of other ravdo versions from a commit that tracks the framework.
CLEAR = "git clean -fdxq -e telemetry_prices.local.json -- .ravdo"
# Every spelling of the public address. It is the default, so ravdo never stores it as a setting.
PUBLIC = re.compile(r"(https://|(ssh://)?git@)github\.com[:/]osxi/ravdo(\.git)?/?", re.I)


@contextlib.contextmanager
def refusing():
    """What the entry file raises, as the refusal every command here already reports."""
    try:
        yield
    except (entry.PinError, subprocess.SubprocessError) as err:
        raise install.Refused(str(err)) from None


def is_pinned(root: Path) -> bool:
    return (root / PIN).is_file()


def read(root: Path) -> dict:
    with refusing():
        return entry.read_pin(root / FOLDER)


def render(pin: dict) -> bytes:
    return (json.dumps(pin, sort_keys=True, indent=2) + "\n").encode()


def source(root: Path) -> str:
    with refusing():
        return entry.source(root / FOLDER)


def address(origin: str) -> str:
    """`origin` for a command the user copies: an ssh user stays, a password never does."""
    cleaned = lock.clean_origin(origin)
    return shlex.quote(shown(origin) if cleaned == lock.LOCAL else cleaned)


def title(root: Path) -> str:
    """The pinned version, with the commit when the pin names one."""
    return entry.title(read(root))


def unnamed(root: Path) -> bool:
    """Whether the pin has a commit and no source is named, so that nothing of it may run."""
    if not is_pinned(root) or "commit" not in read(root):
        return False
    with refusing():
        return not entry.configured(root / FOLDER)


def notice(root: Path) -> str:
    """What `check` says about a pin with a commit; "" for every other project."""
    if not is_pinned(root) or "commit" not in read(root):
        return ""
    return f"ravdo is pinned to {title(root)} from {shown(source(root))}, not to a release"


def switch_marker(root: Path) -> Path:
    done = install.git(root, "rev-parse", "--absolute-git-dir")
    return Path(done.stdout.strip()) / SWITCH


def committed_pin(root: Path) -> list[str]:
    """Which of the pin and the ignore file HEAD has."""
    names = install.git(root, "ls-tree", "--name-only", "HEAD", PIN, IGNORE, check=False)
    return names.stdout.splitlines()


def half_switched(root: Path) -> bool:
    """Whether the disk or the index is not as HEAD has the framework, or a stamp is left where
    HEAD has no pin. Only asked while there is a marker: older commits leave stamps too."""
    known = committed_pin(root)
    if any(os.path.lexists(root / rel) != (rel in known) for rel in (PIN, IGNORE)):
        return True
    if PIN not in known and (root / STAMP).is_file():
        return True
    index = ("diff", "--cached", "--quiet", "HEAD", "--", FOLDER)
    return install.git(root, *index, check=False).returncode != 0


def stopped_switch(root: Path) -> dict | None:
    """What a `framework pin|commit` that was killed noted, while something is left of it. A marker
    with nothing left is removed: the switch had not begun, or git put everything back."""
    if os.environ.get(SWITCHING):
        return None
    try:
        path = switch_marker(root)
        noted = json.loads(path.read_text(encoding="utf-8"))
        if half_switched(root):
            return noted
        path.unlink()
    except (OSError, ValueError, install.Refused):  # no marker, or no repository
        pass
    return None


def stopped_text(root: Path) -> str:
    """How to finish or undo a switch that was killed; "" when there is none."""
    noted = stopped_switch(root)
    if noted is None:
        return ""
    to = noted["to"]
    back = "commit" if to == "pin" else "pin"
    committed = (PIN in committed_pin(root)) == (to == "pin")
    when, way = ("after", "makes a new commit that goes") if committed else ("before", "takes it")
    return (
        f"`ravdo framework {to}` was stopped {when} its commit. `.ravdo/ravdo framework {to}` "
        f"finishes it; `.ravdo/ravdo framework {back}` {way} back"
    )


def refuse_stopped(root: Path) -> None:
    if text := stopped_text(root):
        raise install.Refused(text)


def strays(root: Path) -> tuple[list[str], list[str]]:
    """The files in the `.ravdo/` of a committed framework that git does not track: (unchanged ones
    that a pin unpacked, all others). The line of entry.hide() keeps both out of `git status`. A
    file that is as lock.json has it is neither: it belongs to the install, and an ignore rule kept
    it out of the commit."""
    listed = set(install.git(root, "ls-files", "-z", "--", FOLDER).stdout.split("\0"))
    then = entry.stamped(root / FOLDER) or {}
    left, others = [], []
    for rel, what in sorted(entry.entries(root / FOLDER).items()):
        if f"{FOLDER}/{rel}" not in listed:
            (left if then.get(rel) == what else others).append(f"{FOLDER}/{rel}")
    if left or others:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            files = json.loads((root / lock.PATH).read_bytes())["files"]
            own = {rel for rel in (*left, *others) if files.get(rel) == lock.digest(root / rel)}
            return [p for p in left if p not in own], [p for p in others if p not in own]
    return left, others


def refuse_edits(root: Path) -> None:
    with refusing():
        entry.refuse_edits(root / FOLDER)


def ready(root: Path) -> None:
    """Unpack the pinned release in `root`, or refuse; nothing to do without a pin."""
    if is_pinned(root):
        with refusing():
            entry.ready(root / FOLDER)


def unpack_for_worker(root: Path, worktree: Path) -> None:
    """ready() for a new worktree. The main checkout's copy goes into the cache when that lost it,
    so a launch needs no network."""
    if not is_pinned(worktree):
        return
    pin = read(worktree)
    if "commit" in pin:
        with refusing():
            entry.named(pin, worktree / FOLDER)
    with refusing(), contextlib.suppress(OSError):
        if (root / FOLDER).is_dir():
            found = entry.checksum(entry.entries(root / FOLDER))
            if found == pin["sha256"]:
                entry.keep(root / FOLDER)
    ready(worktree)


def differences(mine: dict, theirs: dict) -> list[str]:
    """The files of an installed framework that a release does not have the same way. The worker
    files of agents the project does not use may be missing (init.skipped_framework_files)."""
    optional = init.skipped_framework_files([])
    return sorted(
        rel
        for rel in {*mine, *theirs}
        if mine.get(rel) != theirs.get(rel) and (rel in mine or rel not in optional)
    )


def pin_for(
    framework: Path, version: str, commit: str, origin: str, named: bool, left: tuple = ()
) -> dict:
    """The pin for an installed framework, made only after `origin` served the same files: the
    release's tag, else the commit it was installed from, which needs a source that the user
    named. The release is in the cache then. The files in `left` are not part of the install."""
    if not re.fullmatch(entry.SHAPES["version"], version):
        raise install.Refused(f"{version!r} is not a release version, so it cannot be pinned")
    commit = commit if re.fullmatch(entry.SHAPES["commit"], commit) else ""
    mine, problems = entry.entries(framework), []
    mine = {rel: what for rel, what in mine.items() if f"{FOLDER}/{rel}" not in left}
    for ref in filter(None, ("tag", commit)):
        if ref == commit and not named:
            value = address(origin)
            problems.append(
                f"commit {commit} was not tried: a pin with a commit needs a source that you "
                f"name: `git config {entry.SOURCE_KEY} {value}`, or {entry.SOURCE_ENV}={value} "
                "while there is no repository"
            )
            continue
        wanted = {"version": version, **({"commit": commit} if ref == commit else {})}
        with tempfile.TemporaryDirectory(prefix="ravdo-fetch-") as tmp, refusing():
            try:
                tree = entry.download(origin, wanted, Path(tmp))
            except entry.PinError as err:
                problems.append(str(err).splitlines()[0])
                continue
            theirs = entry.entries(tree)
            if other := differences(mine, theirs):
                named = f"commit {commit[:12]}" if ref == commit else f"v{version}"
                more = f" and {len(other) - 5} more" if len(other) > 5 else ""
                problems.append(f"{named} there differs in {', '.join(other[:5])}{more}")
                continue
            try:
                entry.keep(tree)
            except OSError as err:
                raise install.Refused(f"cannot write the cache: {err}") from None
            return {**wanted, "sha256": entry.checksum(theirs)}
    raise install.Refused(
        f"the installed ravdo v{version} cannot be fetched from {entry.shown(origin)}, so another "
        "clone or CI could not get it:\n- " + "\n- ".join(problems) + "\n"
        "Upgrade to a release first, or name a source that has this version with "
        f"{entry.SET_SOURCE}"
    )


@dataclass(frozen=True)
class Plan:
    """A pin that its source has served, ready to be written."""

    pin: dict
    setting: str  # what to put in this clone's git config as the source; "" for nothing
    note: str  # what to tell the user about other clones; "" for nothing

    @property
    def tree(self) -> Path:
        """The release, which pin_for() put in the cache."""
        return entry.cache() / self.pin["sha256"]

    def stamp(self) -> bytes:
        return entry.manifest(entry.entries(self.tree)).encode("utf-8", "surrogateescape")


def plan(
    root: Path | None, framework: Path, version: str, commit: str, fallback: str, left: tuple = ()
) -> Plan:
    """The plan to pin `framework` in the project at `root` (None before it is a repository). Its
    source is the configured one, else `fallback`, which is then stored for this clone."""
    with refusing():
        chosen = entry.configured(root)
    named = bool(chosen)
    if PUBLIC.fullmatch(fallback):
        fallback = entry.PUBLIC
    setting = "" if chosen or fallback == entry.PUBLIC else fallback
    chosen = chosen or fallback
    pin = pin_for(framework, version, commit, chosen, named, left)
    note = ""
    if "commit" in pin:
        value = address(chosen)
        note = (
            f"the pin names commit {commit}, not a release, so ravdo runs only where a source is "
            "named, also when that is the public one. Every clone, this one too, needs "
            f"`git config {entry.SOURCE_KEY} {value}`, and CI needs {entry.SOURCE_ENV}={value}"
        )
    elif chosen != entry.PUBLIC:
        note = (
            f"this clone gets ravdo from {entry.shown(chosen)}, which no tracked file says; in "
            f"another clone set it with {entry.SET_SOURCE}"
        )
    return Plan(pin, setting, note)


def plan_installed(root: Path) -> Plan | None:
    """The plan for the framework committed in `root`; None when `.ravdo` is only a link, or when
    the project has a pin already, which stays as it is and needs no source."""
    if (root / FOLDER).is_symlink() or is_pinned(root):
        return None
    try:
        recorded = json.loads((root / lock.PATH).read_text(encoding="utf-8"))
        version, commit = str(recorded["version"]), str(recorded.get("source_commit", ""))
        origin = str(recorded.get("source", lock.LOCAL))
    except (OSError, ValueError, KeyError, AttributeError, TypeError) as err:
        raise install.Refused(f"cannot read {lock.PATH}: {err!r}") from None
    fallback = entry.PUBLIC if origin == lock.LOCAL else origin
    left = tuple(strays(root)[0])  # of another version; put_pin() removes them
    return plan(root, root / FOLDER, version, commit, fallback, left)


def lock_text(root: Path, version: str, origin: str, commit: str, agents: list[str]) -> str:
    """The lock.json a committed install of the unpacked files would have."""
    left_out = {f"{FOLDER}/{rel}" for rel in init.skipped_framework_files(agents)}
    files = {
        rel: digest
        for rel, digest in lock.managed_files(root).items()
        if rel not in {*left_out, PIN, IGNORE}
    }
    return lock.render(version, origin, commit, files)
