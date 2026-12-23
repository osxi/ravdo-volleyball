"""`ravdo check`: quick framework steps in order, then the project's jobs in parallel."""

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
    check_conformance,
    check_runner,
    docs_budget,
    hotspots,
    licensing,
    privacy_scan,
    records,
    spelling,
    telemetry,
)
from .config import Config

CHECK_LOGS = Path("reports/check")


def command_for(cfg: Config, name: str, full: bool) -> str:
    """The shell command a job name stands for: [commands] first, then [check.extra]."""
    cmds = cfg.get("commands", default={})
    if name == "test" and full and cmds.get("test_full"):
        return cmds["test_full"]
    return cmds.get(name) or cfg.get("check", "extra", default={}).get(name, "")


def quick_steps(cfg: Config) -> list[tuple[str, object]]:
    root = cfg.root
    skip = tuple(cfg.get("privacy", "skip_prefixes", default=[]))
    allow = tuple(e.lower() for e in cfg.get("privacy", "allow_emails", default=[]))
    steps = [
        ("privacy scan", lambda: privacy_scan.main(root, skip, allow)),
        ("records", lambda: records.main(["check"], root, cfg.prefix)),
        (
            "board",
            lambda: board.main(
                [], root, cfg.get("gates", "debt_label"), cfg.get("gates", "threshold")
            ),
        ),
        ("docs budget", lambda: docs_budget.main(cfg)),
    ]
    if cfg.get("licensing", "check"):
        steps.append(("licensing", lambda: licensing.main(root, cfg.get("licensing"))))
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
    return run(cfg, full=full, timeout=timeout, jobs=jobs)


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


def show(root: Path, result: dict) -> None:
    """Print one finished job the way a streaming run does: a line, plus the log on failure."""
    name, rc, secs = result["name"], result["rc"], result["secs"]
    if rc == 0:
        print(f"ok      {name} ({secs:.0f}s)", flush=True)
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


def run(
    cfg: Config, full: bool = False, timeout: int | None = None, jobs: int | None = None
) -> int:
    start = time.monotonic()
    for name, fn in quick_steps(cfg):
        print(f"== {name}", flush=True)
        if fn() != 0:
            print(f"FAILED: {name}")
            record_result(cfg, [name], full)
            return 1
    names = list(cfg.get("check", "jobs", default=[])) + list(cfg.get("check", "extra", default={}))
    specs = []
    skipped = []
    for name in dict.fromkeys(names):
        cmd = command_for(cfg, name, full)
        if cmd:
            log = CHECK_LOGS / (re.sub(r"\W+", "-", name).strip("-") + ".log")
            specs.append({"name": name, "cmd": cmd, "log": str(log)})
        else:
            skipped.append(name)
            print(f"skip    {name} (no command in ravdo.toml)")
    cap = f", at most {jobs} at once" if jobs else " in parallel"
    print(f"== {len(specs)} job(s){cap} (logs in {CHECK_LOGS})", flush=True)
    try:
        results = execute(cfg, specs, timeout or cfg.get("check", "timeout"), jobs, full)
    except adapter.AdapterError as err:
        print(err)
        print("FAILED: check runner")
        record_result(cfg, ["check runner"], full)
        return 1
    failed = [r["name"] for r in results if r["rc"] != 0]
    for r in results:
        telemetry.record_timing(cfg, r["name"], r["secs"], r["rc"] == 0, full)
    for name in failed:
        print(f"FAILED: {name}")
    record_result(cfg, failed, full)
    if failed:
        return 1
    verdict = (
        f"Checks passed; not configured: {', '.join(skipped)}." if skipped else "All checks passed."
    )
    print(f"{verdict} ({time.monotonic() - start:.0f}s)")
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
    tail = " " + shlex.join(extra) if extra else ""
    env = {**os.environ, "RAVDO_JOBS": str(jobs)} if jobs else None
    return telemetry.timed(
        cfg, name, full, lambda: subprocess.call(cmd + tail, shell=True, cwd=cfg.root, env=env)
    )
