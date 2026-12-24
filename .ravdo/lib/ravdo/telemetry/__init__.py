"""Worker telemetry: harvest session logs, record outcomes and timings, report.

The selected store defaults to telemetry/*.jsonl (gitignored). Only counts, labels and ids
are stored. The bundled store's executable loads this package on every call, so the commands
(commands.py) and what they need are loaded where they are used.
"""

import contextlib
import sys
import time
import uuid

from ..config import Config


def record_timing(cfg: Config, name: str, secs: float, ok: bool, full: bool = False) -> None:
    """Append one command timing record. Never raises: telemetry must not break a run."""
    try:
        from . import settings, store

        cfg_set = settings.load(cfg)
        store.resolve(cfg).append(
            store.TIMINGS,
            {
                "id": f"{name}:{store.now()}:{uuid.uuid4().hex[:8]}",
                "kind": "timing",
                "name": settings.label(name),
                "seconds": round(secs, 1),
                "ok": ok,
                "full": full,
                "task": cfg_set.current_task(),
                "at": store.now(),
            },
        )
    except Exception:  # noqa: BLE001
        pass


def start_counts(cfg: Config, task: str) -> None:
    """A launched slice has no corrections and no failed full checks yet. Never raises: without
    the record `suggest` says that they are unknown."""
    try:
        from . import derive, store

        derive.start_counts(store.resolve(cfg), task)
    except Exception:  # noqa: BLE001
        pass


def count(cfg: Config, task: str, signal: str) -> None:
    """Count one more. Never raises, but says so: a lost count would read as a better slice."""
    try:
        from . import derive, store

        derive.count(store.resolve(cfg), task, signal)
    except Exception as err:  # noqa: BLE001
        print(
            f"ravdo: could not count this for {task} ({err}); record the number yourself: "
            f"{cfg.cli} telemetry outcome {task} {signal} <N>",
            file=sys.stderr,
        )


def timed(cfg: Config, name: str, full: bool, fn) -> int:
    with contextlib.suppress(Exception):  # before `fn`: it may change these files (ravdo format)
        from . import settings, store  # noqa: F401
    start = time.monotonic()
    rc = fn()
    record_timing(cfg, name, time.monotonic() - start, rc == 0, full)
    return rc


def main(argv: list[str], cfg: Config, claude=None, codex=None, fetch=None) -> int:
    from . import commands

    return commands.main(argv, cfg, claude, codex, fetch)
