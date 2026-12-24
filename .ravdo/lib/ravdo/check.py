"""`ravdo check`: quick framework steps in order, format and lint, then the other jobs."""

import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

from . import (
    adapter,
    board,
    changelog_check,
    check_conformance,
    check_runner,
    cpu_share,
    docs_budget,
    framework,
    gitattributes,
    hotspots,
    licensing,
    modules,
    pinned,
    privacy_scan,
    records,
    spelling,
    suite_limits,
    telemetry,
    time_budgets,
    workflow,
)
from .config import Config

CHECK_LOGS = Path("reports/check")
GATES = ("format_check", "format", "lint")  # cheap jobs: the others start only when these pass
REPORT_AT_END = ("privacy scan",)  # a finding fails the check, after the jobs have run
NOT_CONFIGURED = "not configured"
SKIP_LINE = re.compile(r"ravdo-skip: ([a-z][a-z ]*): (.+)")  # reason and detail (checks.md)


def command_for(cfg: Config, name: str, full: bool) -> str:
    """The shell command a job name stands for: [commands] first, then [check.extra]."""
    cmds = cfg.get("commands", default={})
    if name == "test" and full and cmds.get("test_full"):
        return cmds["test_full"]
    return cmds.get(name) or cfg.get("check", "extra", default={}).get(name, "")


def quick_steps(cfg: Config) -> list[tuple[str, object]]:
    root = cfg.root
    steps = [
        ("privacy scan", lambda: privacy_scan.from_config(cfg)),
        ("records", lambda: records.main(["check"], cfg, cfg.prefix)),
        (
            "board",
            lambda: board.main(
                [], cfg, cfg.get("gates", "debt_label"), cfg.get("gates", "threshold")
            ),
        ),
        ("docs budget", lambda: docs_budget.main(cfg)),
    ]
    if cfg.linked:  # first: what does not belong in the code repository (ADR-0009 point 7)
        steps.insert(0, ("workflow", lambda: workflow.guard(cfg)))
    elif framework.guarded(root):
        steps.insert(0, ("framework", lambda: framework.guard(cfg)))
    changelog = cfg.get("project", "changelog", default=gitattributes.DEFAULT)
    guarded = cfg.get("check", "changelog_guard", default=True)  # false keeps the union rule
    if changelog != "" and guarded is not False:  # "" opts out of the union rule and the guard
        steps.append(("changelog", lambda: changelog_check.guard(root, changelog, guarded)))
    if (root / changelog_check.RECORD).exists():  # judged whatever the two settings above say
        steps.append(("acceptance record", lambda: changelog_check.record_step(root)))
    if cfg.get("licensing", "check"):
        found_by = cfg.get("commands", "licenses", default="")  # dependencies, from the preset
        limit = cfg.get("check", "timeout")
        steps.append(
            ("licensing", lambda: licensing.main(root, cfg.get("licensing"), found_by, limit))
        )
    if cfg.get("project", "spelling") == "en-US":
        steps.append(("spelling", lambda: spelling.main(cfg)))
    if cfg.get("hotspots", "files"):
        steps.append(("hotspots", lambda: hotspots.main(cfg)))
    return steps


def parse_args(args: list[str]) -> tuple[bool, int | None, int | None]:
    """(full, timeout, jobs) from `check` arguments; exits 2 on a bad number."""
    vals: dict[str, int] = {}
    for flag, low in (("--timeout", 1), ("--jobs", 1)):
        if flag in args:
            i = args.index(flag)
            try:
                vals[flag] = int(args[i + 1])
                if vals[flag] < low:
                    raise ValueError
            except (IndexError, ValueError):
                sys.exit(f"ravdo: {flag} needs a whole number >= {low}")
    return "--full" in args, vals.get("--timeout"), vals.get("--jobs")


def main(cfg: Config, args: list[str]) -> int:
    if args[:1] == ["conformance"]:
        return check_conformance.main(cfg, args[1:])
    full, timeout, jobs = parse_args(args)
    limits = "--no-time-budgets" not in args
    modules.load_all()  # a command that cannot start fails the check, not its first user
    return run(cfg, full=full, timeout=timeout, jobs=jobs, limits=limits)


def record_result(cfg: Config, failed: list[str], full: bool) -> None:
    """Leave the verdict in reports/check/result.json for `ravdo resume` (best effort)."""
    path = cfg.root / CHECK_LOGS / "result.json"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"passed": not failed, "failed": failed, "full": full}) + "\n",
            encoding="utf-8",
        )
    except OSError:
        pass


def runner_for(cfg: Config) -> adapter.Adapter | None:
    """The selected check runner: None for the bundled one in process, else its adapter.

    [check] runner is a name (ravdo-check-<name>) or a path; a missing one is an error.
    """
    value = cfg.get("check", "runner") or check_runner.BUNDLED
    if value == check_runner.BUNDLED:
        return None
    return adapter.resolve(cfg, "check", value, required=("capabilities", "run"), results=RESULTS)


RESULTS = {"run": {"success": bool, "jobs": list}}


def skip_note(root: Path, result: dict) -> tuple[str, str] | None:
    """(reason, detail) when the job exited 0 and the last line of its log says it did nothing.

    The line, not an exit code: a wrapper execs the real tool, whose status may be any number.
    """
    log = (root / result["log"]).resolve()
    if result["rc"] != 0 or not log.is_relative_to(root.resolve()):
        return None
    try:
        with log.open("rb") as fh:
            fh.seek(max(0, fh.seek(0, os.SEEK_END) - 4096))
            lines = fh.read().decode("utf-8", errors="replace").split("\n")
    except OSError:
        return None
    found = SKIP_LINE.fullmatch(next((ln.strip() for ln in reversed(lines) if ln.strip()), ""))
    return (found[1], found[2]) if found else None


def verdict(skips: dict[str, str]) -> str:
    """The result line of a check with no failure; `skips` maps a job to why it did nothing."""
    if not skips:
        return "All checks passed."
    reasons = dict.fromkeys(skips.values())
    named = (f"{why}: {', '.join(n for n in skips if skips[n] == why)}" for why in reasons)
    return f"Checks passed; {'; '.join(named)}."


def show(root: Path, result: dict) -> None:
    """Print one finished job the way a streaming run does: a line, plus the log on failure."""
    name, rc, secs = result["name"], result["rc"], result["secs"]
    if rc == 0:
        note = skip_note(root, result)
        text = f"skip    {name} ({note[0]}: {note[1]})" if note else f"ok      {name} ({secs:.0f}s)"
        print(text, flush=True)
        return
    print(f"== {name}: exit {rc} after {secs:.0f}s, log {result['log']}")
    log = (root / result["log"]).resolve()
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_relative_to(root) else ""
    print(text, flush=True)


def call_timeout(count: int, timeout: int, jobs: int | None) -> int:
    """Seconds the host waits for a runner: every wave of jobs may use its full timeout."""
    waves = math.ceil(count / jobs) if jobs else 1
    return max(1, waves) * timeout + 60


def execute(
    cfg: Config, specs: list[dict], timeout: int, jobs: int | None, full: bool
) -> list[dict]:
    """Run the specs on the selected runner; one {name, rc, secs, log} per spec, spec order.

    The bundled runner prints each job as it ends; a runner executable is printed after it exits.
    """
    runner = runner_for(cfg)
    payload = {"specs": specs, "timeout": timeout, "jobs": jobs, "full": full}
    if runner is None:
        return check_runner.run(
            cfg.root, payload, done=lambda j: show(cfg.root, check_runner.result(j))
        )["jobs"]
    runner.timeout = call_timeout(len(specs), timeout, jobs)
    out = runner.call("run", payload=payload)
    by_name = {r.get("name"): r for r in out["jobs"] if isinstance(r, dict)}
    results = []
    for spec in specs:
        r = by_name.get(spec["name"])
        if not r or type(r.get("rc")) is not int or not isinstance(r.get("secs"), int | float):
            raise runner.fail("run", f"no valid result for job {spec['name']!r}")
        results.append(
            {"name": spec["name"], "rc": r["rc"], "secs": float(r["secs"]), "log": spec["log"]}
        )
        show(cfg.root, results[-1])
    if not out["success"] and all(r["rc"] == 0 for r in results):
        raise runner.fail("run", "reported failure but every job passed")
    return results


def stage(cfg: Config, specs: list[dict], timeout: int, jobs: int | None, full: bool) -> list[dict]:
    """execute(), then time the jobs at once: telemetry reads a record's time as the run's end."""
    results = execute(cfg, specs, timeout, jobs, full)
    for r in results:
        telemetry.record_timing(cfg, r["name"], r["secs"], r["rc"] == 0, full)
    return results


def caller_jobs() -> int | None:
    """A RAVDO_JOBS the caller set, which the jobs inherit when there is no --jobs."""
    value = os.environ.get("RAVDO_JOBS", "")
    return int(value) if value.isdigit() and int(value) else None


def share_cpus(specs: list[dict], active: int, jobs: int | None) -> tuple[list[dict], int | None]:
    """(specs, the RAVDO_JOBS they get) when `active` checks run; alone, nothing changes.

    The share travels in the command string, so any check runner passes it on.
    """
    width = jobs or caller_jobs()
    if active < 2:
        return specs, width
    total = cpu_share.cpus()
    part = cpu_share.split(active, total)
    width = min(width or part, part)
    print(f"{total} CPUs shared by {active} checks: RAVDO_JOBS={width}", flush=True)
    return [{**s, "cmd": f"export RAVDO_JOBS={width}; {s['cmd']}"} for s in specs], width


def run(
    cfg: Config,
    full: bool = False,
    timeout: int | None = None,
    jobs: int | None = None,
    limits: bool = True,
) -> int:
    start = time.monotonic()
    names = list(cfg.get("check", "jobs", default=[])) + list(cfg.get("check", "extra", default={}))
    if cfg.get("commands", "format_check"):
        names.insert(0, "format_check")
    budgeted = cfg.get("check", "time_budget", default={}) != {}
    limited = cfg.get("check", "suite_limit", default={}) != {}
    steps = quick_steps(cfg)
    has_test = "test" in names and bool(command_for(cfg, "test", full))
    if budgeted:
        steps.append(("time budget", lambda: time_budgets.precheck(cfg, has_test)))
    if limited:
        steps.append(("suite limit", lambda: suite_limits.precheck(cfg, has_test)))
    if text := pinned.notice(cfg.root):
        print(f"note    {text}", flush=True)
    held = []  # failed steps that let the run go on; each is reported at its end
    for name, fn in steps:
        print(f"== {name}", flush=True)
        if fn() == 0:
            continue
        if name in REPORT_AT_END:
            held.append(name)
            continue
        for failure in [*held, name]:
            print(f"FAILED: {failure}")
        record_result(cfg, [*held, name], full)
        return 1
    specs = []
    skipped = []
    for name in dict.fromkeys(names):
        cmd = command_for(cfg, name, full)
        if cmd:
            if name == "test":
                cmd = time_budgets.wrap(cfg, cmd, full, report=True)
            log = CHECK_LOGS / (re.sub(r"\W+", "-", name).strip("-") + ".log")
            specs.append({"name": name, "cmd": cmd, "log": str(log)})
        else:
            skipped.append(name)
            print(f"skip    {name} (no command in ravdo.toml)")
    cap = f", at most {jobs} at once" if jobs else " in parallel"
    print(f"== {len(specs)} job(s){cap} (logs in {CHECK_LOGS})", flush=True)
    gates = sorted((s for s in specs if s["name"] in GATES), key=lambda s: GATES.index(s["name"]))
    others = [s for s in specs if s["name"] not in GATES]
    timeout = timeout or cfg.get("check", "timeout")
    results, not_run = [], []
    width = before = after = None
    try:
        if gates:
            results += stage(cfg, gates, timeout, jobs, full)
        if any(r["rc"] != 0 for r in results):
            not_run = [s["name"] for s in others]
        elif others:
            with cpu_share.hold() as active:
                others, width = share_cpus(others, active, jobs)
                before = suite_limits.snapshot() if limited else None
                results += stage(cfg, others, timeout, jobs, full)
                after = suite_limits.snapshot() if limited else None
    except adapter.AdapterError as err:
        print(err)
        for failure in [*held, "check runner"]:
            print(f"FAILED: {failure}")
        record_result(cfg, [*held, "check runner"], full)
        return 1
    failed = held + [r["name"] for r in results if r["rc"] != 0]
    if not_run:
        print(f"not run: {', '.join(not_run)} (format and lint come first)")
    test = next((r for r in results if r["name"] == "test" and r["rc"] == 0), None)
    if budgeted and test:  # a failed run's report may be partial
        print("== time budget", flush=True)
        if time_budgets.judge(cfg, full, limits) != 0:
            failed.append("time budget")
    if limited and test:
        if suite_limits.judge(cfg, full, test["secs"], width, before, after) != 0:
            failed.append("suite limit")
    for name in failed:
        print(f"FAILED: {name}")
    record_result(cfg, failed, full)
    if failed:
        return 1
    why = {r["name"]: note[0] for r in results if (note := skip_note(cfg.root, r))}
    why |= dict.fromkeys(skipped, NOT_CONFIGURED)
    line = verdict({name: why[name] for name in names if name in why})
    print(f"{line} ({time.monotonic() - start:.0f}s)")
    return 0


def passthrough_main(cfg: Config, name: str, args: list[str]) -> int:
    """`ravdo <name> [--full] [--jobs N] ...`: --jobs N reaches the command as RAVDO_JOBS."""
    full, jobs = "--full" in args, None
    rest = [a for a in args if a != "--full"]
    if "--jobs" in rest:
        jobs = parse_args(rest)[2]
        i = rest.index("--jobs")
        del rest[i : i + 2]
    return passthrough(cfg, name, rest, full, jobs)


def passthrough(
    cfg: Config, name: str, extra: list[str], full: bool = False, jobs: int | None = None
) -> int:
    """Run the command [commands].<name> (test --full uses test_full) with the extra arguments."""
    cmd = command_for(cfg, name, full)
    if not cmd:
        print(f"ravdo: no '{name}' command in ravdo.toml [commands]", file=sys.stderr)
        return 2
    if name == "test":
        try:
            cmd = time_budgets.wrap(cfg, cmd, full, report=False)
        except time_budgets.BudgetError as err:
            print(f"ravdo: {err}", file=sys.stderr)
            return 2
    tail = " " + shlex.join(extra) if extra else ""
    env = {**os.environ, "RAVDO_JOBS": str(jobs)} if jobs else None
    return telemetry.timed(
        cfg, name, full, lambda: subprocess.call(cmd + tail, shell=True, cwd=cfg.root, env=env)
    )
