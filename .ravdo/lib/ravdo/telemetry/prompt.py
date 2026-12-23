"""The Done reminder: a task marked Done with no telemetry attempt on record.

Advisory only. It prints one line to stderr and never changes the result of the edit it follows.
A slice the coordinator recorded with `telemetry coordinator` counts as recorded and stays quiet.
"""

import re
import sys

from ..config import Config
from . import store


def key(task: str) -> str:
    """Compare ids the way attempts store them: upper case, no zero padding (AB-007 -> AB-7)."""
    m = re.fullmatch(r"([A-Za-z][A-Za-z0-9]*)-0*(\d+)", task.strip())
    return f"{m.group(1).upper()}-{int(m.group(2))}" if m else task.strip().upper()


def has_attempt(cfg: Config, task: str) -> bool:
    """True when any attempt (worker or coordinator) is recorded for `task`."""
    wanted = key(task)
    records = store.resolve(cfg).load(store.ATTEMPTS)
    return any(
        isinstance(rec.get("task"), str) and key(rec["task"]) == wanted for rec in records.values()
    )


def remind(cfg: Config, task: str) -> None:
    """Print the coordinator command when `task` has no attempt on record. Never raises."""
    try:
        if has_attempt(cfg, task):
            return
    except Exception:  # noqa: BLE001 - a broken telemetry store must not fail the Done edit
        return
    print(
        f"ravdo: {task} has no telemetry attempt on record; if the coordinator did this slice "
        f"itself, record it: .ravdo/ravdo telemetry coordinator {task}",
        file=sys.stderr,
    )
