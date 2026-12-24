"""Loading ravdo's own modules: on demand, or all of them before a command that needs that.

A command starts faster when it loads only what it uses. A command that may replace the framework
while it runs (an upgrade, a workflow switch, a worker's landed slice) or that runs for long loads
everything first: a module loaded later would come from another version.
"""

import importlib
import traceback
from pathlib import Path
from types import ModuleType

HERE = Path(__file__).resolve().parent


class LoadError(Exception):
    """A module of ravdo itself cannot be imported."""


def place(err: Exception) -> str:
    """file:line of what failed, without the import machinery's own frames."""
    if isinstance(err, SyntaxError) and err.filename:
        return f"{err.filename}:{err.lineno}"
    frames = [f for f in traceback.extract_tb(err.__traceback__) if not f.filename.startswith("<")]
    return f"{frames[-1].filename}:{frames[-1].lineno}"


def load(name: str) -> ModuleType:
    full = f"{__package__}.{name}"
    try:
        return importlib.import_module(full)
    except Exception as err:  # noqa: BLE001  (a module can raise anything while it loads)
        why = err.msg if isinstance(err, SyntaxError) else err
        raise LoadError(f"cannot load {full}: {type(err).__name__}: {why} ({place(err)})") from err


def names() -> list[str]:
    """Every module in the package, read from the folder, so that no list can go stale."""
    parts = (path.relative_to(HERE).with_suffix("").parts for path in HERE.rglob("*.py"))
    dotted = (".".join(p[:-1] if p[-1] == "__init__" else p) for p in parts)
    return sorted(name for name in dotted if name)


def load_all() -> None:
    """Load every module; the error names all that fail."""
    bad = []
    for name in names():
        try:
            load(name)
        except LoadError as err:
            bad.append(str(err))
    if bad:
        raise LoadError("\nravdo: ".join(bad))
