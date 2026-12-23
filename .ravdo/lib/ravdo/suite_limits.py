"""[check.suite_limit]: the most seconds the whole `test` job may take, fast and full.

A run over its limit fails only when it was uncontended: a busy or slower machine must not fail
a check (docs/process/checks.md, "Suite time limits"). Per-test budgets are time_budgets.py.
"""

import os
import time

from . import cpu_share
from .config import Config
from .time_budgets import number

KEYS = ("fast", "full")
BUSY = 0.10  # the share of the machine's CPU time others may use in a judged run

Snapshot = tuple[float, float, float]  # busy CPU seconds, our own CPU seconds, wall clock


class LimitError(Exception):
    pass


def load(cfg: Config) -> dict[str, float]:
    """The configured limits; empty when the key is unset."""
    table = cfg.get("check", "suite_limit", default={})
    if not isinstance(table, dict):
        raise LimitError("[check.suite_limit] must be a table")
    unknown = sorted(set(table) - set(KEYS))
    if unknown:
        raise LimitError(f"[check.suite_limit] has unknown keys: {', '.join(unknown)}")
    for key, value in table.items():
        if not number(value) or value <= 0:
            raise LimitError(f"[check.suite_limit] `{key}` must be a number of seconds above 0")
    return table


def precheck(cfg: Config, has_test: bool) -> int:
    """The quick step: fail on bad settings before the jobs."""
    try:
        load(cfg)
        if not has_test:
            raise LimitError("[check.suite_limit] is set but check has no `test` job to time")
    except LimitError as err:
        print(f"suite limit: {err}")
        return 1
    return 0


def snapshot() -> Snapshot | None:
    """CPU times so far; None on a system with no /proc/stat.

    "Our own" covers this process and every child it has waited for, so the check's jobs.
    """
    try:
        with open("/proc/stat", encoding="ascii") as fh:
            fields = [int(x) for x in fh.readline().split()[1:9]]
        user, nice, system, _idle, _iowait, irq, softirq, steal = fields
        busy = (user + nice + system + irq + softirq + steal) / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError):
        return None
    own = os.times()
    spent = own.user + own.system + own.children_user + own.children_system
    return busy, spent, time.monotonic()


def others(before: Snapshot | None, after: Snapshot | None) -> float | None:
    """The share of the machine's CPU time that other processes used between two snapshots."""
    if before is None or after is None or after[2] <= before[2]:
        return None
    capacity = (after[2] - before[2]) * (os.cpu_count() or 1)
    return max(0.0, (after[0] - before[0]) - (after[1] - before[1])) / capacity


def excuse(environ, jobs: int | None, total: int, busy: float | None) -> str | None:
    """Why a run over its limit is not failed; None when it was uncontended.

    `jobs` is the test job's width (None: not capped), `total` the CPUs, `busy` from others().
    """
    if environ.get("CI"):
        return "CI is set (a hosted runner may be slower)"
    if jobs and jobs < total:
        return f"the test job had {jobs} of {total} CPUs"
    if busy is None:
        return "this system reports no CPU times"
    if busy > BUSY:
        return f"other processes used {busy:.0%} of the CPUs"
    return None


def judge(
    cfg: Config,
    full: bool,
    secs: float,
    jobs: int | None,
    before: Snapshot | None,
    after: Snapshot | None,
) -> int:
    """Judge the time of a `test` job that passed; 1 when an uncontended run is over its limit."""
    tier = "full" if full else "fast"
    limit = load(cfg).get(tier)
    if limit is None or secs <= limit:
        return 0
    over = f"suite limit: test took {secs:.1f}s, over the {tier} limit of {limit}s"
    why = excuse(os.environ, jobs, cpu_share.cpus(), others(before, after))
    if why:
        print(f"{over}; not failed: {why}")
        return 0
    print(over)
    return 1
