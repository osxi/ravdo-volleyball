"""Behind `godot-tool test --shards`: the suites under the test folder in parallel Godot runs.

    python3 shards.py <godot> <test dir> [Godot arguments]

godot-tool imports the project first. RAVDO_JOBS caps the number of shards (unset: all CPUs).
Every .gd file under the test folder goes to exactly one shard. A shard passes only with a new
GdUnit4 report that holds tests for each of its files that declares some. Anything that cannot be
split safely runs once, as without --shards.
"""

import os
import re
import shutil
import signal
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from collections import Counter
from pathlib import Path

WORK = Path("reports/godot-shards")
# Arguments that mean the same in every shard. Any other one may select tests or move reports.
SHARED_ARGS = {"-c", "--continue"}
TEST_FUNC = re.compile(r"^(?:static\s+)?func\s+test_", re.MULTILINE)


def godot_command(godot: str, paths: list[str], extra: list[str]) -> list[str]:
    command = [godot, "--headless", "--path", ".", "-s"]
    command += ["res://addons/gdUnit4/bin/GdUnitCmdTool.gd", "--ignoreHeadlessMode"]
    for path in paths:
        command += ["-a", path]
    return command + extra


def note(text: str) -> None:
    print(f"godot-tool: {text}", file=sys.stderr, flush=True)


def finish(status: int) -> int:
    """GdUnit4's exit 101 (warnings only) passes."""
    if status == 101:
        note("tests passed with GdUnit4 warnings (exit 101), such as orphan nodes")
        return 0
    return 128 - status if status < 0 else status


def files_under(folder: Path) -> list[Path]:
    """Every file GdUnit4's folder scan would reach: hidden entries out, links followed."""
    found = []
    for root, folders, files in os.walk(folder, followlinks=True):
        here = os.path.realpath(root)
        folders[:] = [
            name
            for name in folders
            # A link back to a folder above would never end.
            if not name.startswith(".")
            and not f"{here}/".startswith(os.path.realpath(os.path.join(root, name)) + "/")
        ]
        found += [Path(root, name) for name in files if not name.startswith(".")]
    return sorted(found)


def plan(test_dir: str, extra: list[str]) -> tuple[list[tuple[list[str], list[str]]], str]:
    """([(res:// paths, those among them that declare tests) per shard], why it is not split)."""
    value = os.environ.get("RAVDO_JOBS", "")
    if not value:
        jobs = os.cpu_count() or 1
    else:
        jobs = int(value) if value.isdecimal() else 1
    if jobs < 2:
        return [], ""
    if set(extra) - SHARED_ARGS:
        return [], f"arguments other than {' and '.join(sorted(SHARED_ARGS))} were given"
    folder = test_dir.removeprefix("res://").strip("/")
    if not test_dir.startswith("res://") or not folder or not Path(folder).is_dir():
        return [], f"{test_dir} is not a folder under res://"
    files = files_under(Path(folder))
    if any(path.suffix == ".cs" for path in files):
        return [], f"{test_dir} holds C# files"
    counts = {
        path: len(TEST_FUNC.findall(path.read_text(encoding="utf-8", errors="replace")))
        for path in files
        if path.suffix == ".gd"
    }
    # Files with the most tests first, so that they are dealt evenly.
    with_tests = sorted((p for p in counts if counts[p]), key=lambda p: (-counts[p], p))
    if len(with_tests) < 2:
        return [], f"fewer than two files under {test_dir} declare tests"
    shards = min(jobs, len(with_tests))
    # A file without `func test_` may still be a suite that inherits its tests, so it runs too.
    others = [p for p in counts if not counts[p]]
    return [
        (
            [f"res://{p.as_posix()}" for p in with_tests[n::shards] + others[n::shards]],
            [f"res://{p.as_posix()}" for p in with_tests[n::shards]],
        )
        for n in range(shards)
    ], ""


def report_problem(reports: Path, paths: list[str], with_tests: list[str]) -> tuple[str, int, list]:
    """(why the shard's reports do not prove its tests ran, or "", its test cases, and the files
    without `func test_` that no suite in them is named after)."""
    found = list(reports.rglob("results.xml"))
    if not found:
        return "wrote no test report", 0, []
    names, cases = Counter(), 0  # GdUnit4 names a suite after its file
    try:
        for report in found:
            for suite in ElementTree.parse(report).getroot().iter("testsuite"):
                ran = len(suite.findall("testcase"))
                if ran:
                    names[suite.get("name")] += 1
                    cases += ran
    except ElementTree.ParseError as error:
        return f"wrote an unreadable test report ({error})", 0, []
    if not cases:
        return "ran no tests", 0, []
    missing, silent = [], []
    # The files with tests claim their names first; another file cannot stand in for one.
    for path in with_tests + [p for p in paths if p not in with_tests]:
        stem = Path(path).stem
        if names[stem]:
            names[stem] -= 1
        else:
            (missing if path in with_tests else silent).append(path)
    problem = f"reported no suite for {', '.join(missing)}" if missing else ""
    return problem, cases, silent


def run_shards(godot: str, shards: list, extra: list[str]) -> int:
    shutil.rmtree(WORK, ignore_errors=True)  # an earlier run's reports must not count
    WORK.mkdir(parents=True)
    running = []

    def stop(signum, _frame):
        for process in running:
            process.kill()  # only the processes this run started
        sys.exit(128 + signum)

    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, stop)
    for number, (paths, _expected) in enumerate(shards, 1):
        # Its own user:// (Linux), so that shards do not delete each other's files.
        env = {**os.environ, "XDG_DATA_HOME": str(WORK.resolve() / f"{number}-data")}
        command = godot_command(godot, paths, extra) + ["-rd", f"res://{WORK}/{number}"]
        with (WORK / f"{number}.log").open("wb") as log:
            running.append(subprocess.Popen(command, stdout=log, stderr=log, env=env))
    statuses = [process.wait() for process in running]

    failed, total, unreported = [], 0, []
    for number, (paths, with_tests) in enumerate(shards, 1):
        status = statuses[number - 1]
        print(f"godot-tool: shard {number} of {len(shards)} (exit {status})", flush=True)
        sys.stdout.buffer.write((WORK / f"{number}.log").read_bytes())
        sys.stdout.flush()
        problem, cases, silent = report_problem(WORK / str(number), paths, with_tests)
        total += cases
        unreported += silent
        if status not in (0, 101):
            failed.append(finish(status))
            note(f"shard {number} failed (exit {failed[-1]})")
        elif problem:
            failed.append(1)
        if problem:
            note(f"shard {number} {problem}")
    print(f"godot-tool: {len(shards)} shards ran {total} test cases", flush=True)
    if unreported:
        note(f"no tests reported for {', '.join(sorted(unreported))} (no `func test_` there)")
    if failed:
        return 100 if 100 in failed else failed[0]
    return finish(101 if 101 in statuses else 0)


def main(argv: list[str]) -> int:
    godot, test_dir, *extra = argv
    shards, why = plan(test_dir, extra)
    if shards:
        return run_shards(godot, shards, extra)
    if why:
        note(f"tests not split into shards: {why}")
    return finish(subprocess.call(godot_command(godot, [test_dir], extra)))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
