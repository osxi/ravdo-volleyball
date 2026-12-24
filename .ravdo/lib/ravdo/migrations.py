"""Ordered, idempotent project migrations run by `ravdo upgrade`.

Each `migrations/NNNN_slug.py` under the framework root defines `VERSION` (the release that
introduces it) and `apply(project: Path) -> None`, which must be safe to run twice. A migration
runs when old < VERSION <= new, in version order (file name breaks ties). `project` holds
ravdo.toml, the board and the records: the workflow folder when that is separate (ADR-0009).
"""

import importlib.util
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import versions

FOLDER = "migrations"


@dataclass(frozen=True)
class Migration:
    id: str
    version: str
    apply: Callable[[Path], None]


def _load(path: Path) -> Migration:
    spec = importlib.util.spec_from_file_location(f"ravdo_migration_{path.stem}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    version = getattr(module, "VERSION", None)
    if not isinstance(version, str) or not callable(getattr(module, "apply", None)):
        raise ValueError(f"{path.name}: a migration needs VERSION and apply(project)")
    versions.parse(version)
    return Migration(path.stem, version, module.apply)


def pending(root: Path, old: str, new: str) -> list[Migration]:
    """Migrations under root/migrations with old < VERSION <= new, in order."""
    folder = root / FOLDER
    if not folder.is_dir():
        return []
    found = [_load(p) for p in sorted(folder.glob("[0-9][0-9][0-9][0-9]_*.py"))]
    due = [
        m
        for m in found
        if versions.compare(old, m.version) < 0 and versions.compare(m.version, new) <= 0
    ]
    return sorted(due, key=lambda m: (versions.parse(m.version), m.id))


def run(project: Path, old: str, new: str, code: Path | None = None) -> list[str]:
    """Apply the pending migrations of project/.ravdo; returns the ids applied, in order. With a
    separate workflow folder that is the `project`, and .ravdo/ is in the `code` checkout."""
    applied = []
    for migration in pending((code or project) / ".ravdo", old, new):
        migration.apply(project)
        applied.append(migration.id)
    return applied
