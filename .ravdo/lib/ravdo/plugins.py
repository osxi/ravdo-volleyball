"""Plugin lookup and the v1 plugin protocol (ADR-0005; contract in docs/process/plugins.md)."""

import contextlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import config

PROTOCOL = 1  # the protocol this ravdo speaks; a change needs a migration and a CHANGELOG entry
BUNDLED = Path(__file__).resolve().parents[2] / "plugins"  # .ravdo/plugins/, replaced on upgrade
NAME = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9._-]*\Z"
)  # no path parts: lookups stay in the known places


def project_dir(cfg: config.Config) -> Path:
    return cfg.workflow / cfg.get("plugins", "dir")


def where(cfg: config.Config) -> str:
    """The lookup places, for messages."""
    return f"{cfg.get('plugins', 'dir').rstrip('/')}/, .ravdo/plugins/ or PATH"


def override(cmd: str, cfg: config.Config) -> str | None:
    value = cfg.get("commands", "override", default={}).get(cmd)
    return value or None


def override_path(cfg: config.Config, value: str) -> Path:
    """An executable's path as ravdo.toml gives it: relative to the folder ravdo.toml is in."""
    path = Path(value).expanduser()
    return path if path.is_absolute() else cfg.workflow / path


def find(cmd: str, cfg: config.Config) -> Path | None:
    """ravdo-<cmd> in the project plugin directory, then the bundled one, then PATH."""
    if not NAME.match(cmd):
        return None
    name = f"ravdo-{cmd}"
    for folder in (project_dir(cfg), BUNDLED):
        if (folder / name).is_file():
            return folder / name
    found = shutil.which(name)
    return Path(found) if found else None


def discover(cfg: config.Config) -> list[tuple[str, Path, str]]:
    """(command, path, label) for every ravdo-* file in the project and bundled directories."""
    out = []
    for folder, label in (
        (project_dir(cfg), cfg.get("plugins", "dir").rstrip("/")),
        (BUNDLED, ".ravdo/plugins"),
    ):
        if folder.is_dir():
            for path in sorted(folder.glob("ravdo-*")):
                if path.is_file():
                    out.append((path.name[len("ravdo-") :], path, label))
    return out


def executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


@contextlib.contextmanager
def protocol_env(cfg: config.Config, root: Path | None = None):
    """The caller's environment plus RAVDO_ROOT, RAVDO_CODE_ROOT, RAVDO_PROTOCOL and RAVDO_CONFIG
    (removed after). `root` is the RAVDO_ROOT of a store adapter; default the code root."""
    fd, tmp = tempfile.mkstemp(prefix="ravdo-config-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(config.to_json(cfg))
        yield {
            **os.environ,
            "RAVDO_ROOT": str(root or cfg.root),
            "RAVDO_CODE_ROOT": str(cfg.root),
            "RAVDO_PROTOCOL": str(PROTOCOL),
            "RAVDO_CONFIG": tmp,
        }
    finally:
        os.unlink(tmp)


def run(
    path: Path, args: list[str], cfg: config.Config, stdin=None, root: Path | None = None
) -> int:
    """Run with the protocol env and return the exit code. Remove RAVDO_CONFIG afterward."""
    if not path.is_file():
        print(f"ravdo: {path}: no such file", file=sys.stderr)
        return 127
    if not executable(path):
        print(f"ravdo: {path} is not executable (chmod +x it)", file=sys.stderr)
        return 126
    with protocol_env(cfg, root) as env:
        try:
            rc = subprocess.call([str(path), *args], env=env, stdin=stdin)
        except OSError as err:  # no shebang, bad interpreter
            print(f"ravdo: cannot run {path}: {err.strerror}", file=sys.stderr)
            return 126
    return 128 - rc if rc < 0 else rc  # killed by a signal: the shell's 128+N
