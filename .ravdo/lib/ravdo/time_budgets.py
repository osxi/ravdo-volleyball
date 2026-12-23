"""[check.time_budget]: per-test limits on the fast tier and reasoned full-only exceptions.

ravdo runs no test itself, so the `test` command keeps the contract (docs/process/checks.md):
it appends one {"test": id, "secs": number or null} line per discovered test to the file named
by RAVDO_TEST_TIMES, and does not run the ids listed, one per line, in RAVDO_SKIP_TESTS.
"""

import json
import math
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .config import Config

REPORT = Path("reports/check/test-report.jsonl")  # this run, written by the test command
RECORD = Path("reports/check/test-times.json")  # the previous fast run: {test: seconds}
SKIP = Path("reports/check/full-only.txt")
KEYS = ("fast", "hard", "exceptions")


class BudgetError(Exception):
    pass


@dataclass(frozen=True)
class Budget:
    fast: float
    hard: float | None
    exceptions: dict[str, str]  # test id -> reason
    source: str  # the exceptions file as configured, for messages


def number(value) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def load_exceptions(root: Path, source: str) -> dict[str, str]:
    try:
        with (root / source).open("rb") as fh:
            found = tomllib.load(fh)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as err:
        raise BudgetError(f"cannot read the exceptions file {source}: {err}") from err
    bad = [
        name
        for name, reason in found.items()
        if not isinstance(reason, str) or len(reason.strip().splitlines()) != 1
    ]
    if bad:
        raise BudgetError(
            f"{source}: no one-line reason for {', '.join(bad)} "
            '(write "test id" = "reason", with the id in quotes)'
        )
    return found


def load(cfg: Config) -> Budget | None:
    """The configured budget; None when the key is unset (an empty table)."""
    table = cfg.get("check", "time_budget", default={})
    if table == {}:
        return None
    if not isinstance(table, dict):
        raise BudgetError("[check.time_budget] must be a table")
    unknown = sorted(set(table) - set(KEYS))
    if unknown:
        raise BudgetError(f"[check.time_budget] has unknown keys: {', '.join(unknown)}")
    fast, hard, source = (table.get(key) for key in KEYS)
    if not number(fast) or fast <= 0:
        raise BudgetError("[check.time_budget] needs `fast`, a number of seconds above 0")
    if hard is not None and (not number(hard) or hard < fast):
        raise BudgetError("[check.time_budget] `hard` must be a number of seconds >= `fast`")
    if source is not None and not isinstance(source, str):
        raise BudgetError("[check.time_budget] `exceptions` must be a file path")
    exceptions = load_exceptions(cfg.root, source) if source else {}
    return Budget(fast, hard, exceptions, source or "")


def precheck(cfg: Config, has_test: bool) -> int:
    """The quick step: fail on bad settings before the jobs, and drop the last report."""
    try:
        load(cfg)
        if not has_test:
            raise BudgetError("[check.time_budget] is set but check has no `test` job to time")
        (cfg.root / REPORT).unlink(missing_ok=True)
    except (BudgetError, OSError) as err:
        print(f"time budget: {err}")
        return 1
    return 0


def wrap(cfg: Config, cmd: str, full: bool, report: bool) -> str:
    """`cmd` with the contract's variables exported; unchanged when the key is unset.

    The prefix travels in the command string, so any check runner passes it on. `report` asks
    for test times (`check` judges them; plain `ravdo test` only needs the skip list).
    """
    budget = load(cfg)
    if budget is None:
        return cmd
    env = {}
    if report:
        (cfg.root / REPORT).parent.mkdir(parents=True, exist_ok=True)
        env["RAVDO_TEST_TIMES"] = cfg.root.resolve() / REPORT
    if budget.exceptions and not full:
        path = cfg.root.resolve() / SKIP
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{n}\n" for n in budget.exceptions), encoding="utf-8")
        env["RAVDO_SKIP_TESTS"] = path
    exports = "".join(f" {key}={shlex.quote(str(value))}" for key, value in env.items())
    export = f"export{exports}; " if exports else ""
    return f"unset RAVDO_TEST_TIMES RAVDO_SKIP_TESTS; {export}{cmd}"


def read_report(path: Path) -> dict[str, float | None]:
    """{test: seconds, or None when it did not run}; the longest time wins for a repeated id."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        lines = []
    except (OSError, UnicodeDecodeError) as err:
        raise BudgetError(f"cannot read {REPORT}: {err}") from err
    times: dict[str, float | None] = {}
    for at, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
            name, secs = entry["test"], entry["secs"]
            if not isinstance(name, str) or not name:
                raise ValueError
            if secs is not None and (not number(secs) or secs < 0):
                raise ValueError
        except (ValueError, KeyError, TypeError) as err:
            raise BudgetError(
                f'{REPORT} line {at} is not {{"test": id, "secs": number or null}}'
            ) from err
        known = times.get(name)
        times[name] = secs if known is None else max(known, secs or 0)
    if not times:
        raise BudgetError(
            f"the test command wrote no test times to $RAVDO_TEST_TIMES ({REPORT}); "
            "see docs/process/checks.md, or unset [check.time_budget]"
        )
    return times


def previous_times(path: Path) -> dict:
    """The last recorded fast run; empty when there is none or it cannot be read."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in found.items() if number(v)} if isinstance(found, dict) else {}


def over_limits(budget: Budget, times: dict, previous: dict) -> tuple[list[str], list[str]]:
    """(failures, warnings) for the tests of one fast run."""
    failures, warnings = [], []
    for name, secs in times.items():
        if secs is None or name in budget.exceptions:
            continue
        took = f"{name} took {secs:.2f}s"
        if budget.hard is not None and secs > budget.hard:
            failures.append(f"{took}, over the hard limit of {budget.hard}s")
        elif secs > budget.fast and previous.get(name, 0) > budget.fast:
            failures.append(f"{took} (limit {budget.fast}s), over it two fast runs in a row")
        elif secs > budget.fast:
            warnings.append(f"{took} (limit {budget.fast}s); over it on the next run too fails")
    return failures, warnings


def judge(cfg: Config, full: bool, limits: bool) -> int:
    """Judge the report of a `test` job that passed; 1 on any violation.

    Exceptions are validated in every run. The limits and the record apply to fast runs, and
    `limits=False` (check --no-time-budgets) leaves both alone.
    """
    try:
        budget = load(cfg)
        times = read_report(cfg.root / REPORT)
    except BudgetError as err:
        print(f"time budget: {err}")
        return 1
    failures = [
        f"unknown test {name} in {budget.source}" for name in budget.exceptions if name not in times
    ]
    warnings = []
    if not full:
        failures += [
            f"{name} ran in the fast tier although {budget.source} lists it as full-only"
            for name in budget.exceptions
            if times.get(name) is not None
        ]
    if limits and not full:
        record = cfg.root / RECORD
        over, warnings = over_limits(budget, times, previous_times(record))
        failures += over
        ran = {name: secs for name, secs in times.items() if secs is not None}
        try:
            record.write_text(json.dumps(ran, sort_keys=True) + "\n", encoding="utf-8")
        except OSError as err:
            failures.append(f"cannot write {RECORD}: {err}")
    for text in warnings:
        print(f"time budget: warning: {text}")
    for text in failures:
        print(f"time budget: {text}")
    return 1 if failures else 0
