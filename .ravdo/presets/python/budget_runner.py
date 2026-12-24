"""python-tool `test`: unittest runs and the time budget contract (.ravdo/docs/process/checks.md).

    python budget_runner.py pytest|unittest [the runner's args]

python-tool always runs unittest through this, and pytest only when RAVDO_TEST_TIMES or
RAVDO_SKIP_TESTS is set. A successful unittest run with no test run or skipped exits 5, as pytest
does, on every Python version; a failed one exits 1.

Test ids are pytest node ids, or unittest's dotted `test.id()`. Both variables are removed before
any test module is imported. Standard library only; pytest is imported in pytest mode alone.
"""

import importlib.util
import json
import os
import sys
import time
import unittest

NO_TESTS = 5  # pytest's exit status for a run that collected nothing


class Times:
    """The skip list, and {test id: seconds, or None for a test that did not run}."""

    def __init__(self):
        self.report = os.environ.pop("RAVDO_TEST_TIMES", "")
        skip = os.environ.pop("RAVDO_SKIP_TESTS", "")
        self.skip = set()
        if skip:
            with open(skip, encoding="utf-8") as handle:
                self.skip = set(handle.read().splitlines())
        self.found = {}

    def write(self):
        if not self.report:
            return
        with open(self.report, "a", encoding="utf-8") as handle:
            for name, secs in self.found.items():
                handle.write(json.dumps({"test": name, "secs": secs}) + "\n")


def merge(found, phases, skipped, aliases):
    """Time each test that ran under its collected id; `aliases` maps a renamed id back."""
    for name, spent in phases.items():
        if "call" in spent and name not in skipped:
            found[aliases.get(name, name)] = sum(spent.values())


def load_in_workers(args):
    """With pytest-xdist installed, `args` that also load ravdo_budget_xdist in its workers."""
    if not importlib.util.find_spec("xdist"):
        return args
    # Appended, so no project module is shadowed. Set before pytest is imported: local workers
    # get a copy of this path.
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    return ["-p", "ravdo_budget_xdist", *args]  # in front: a `--` may end the options


def run_pytest(times, args):
    args = load_in_workers(args)
    import pytest

    phases = {}  # test id -> {phase: seconds}; the longest, so subtests do not add up
    skipped = set()
    aliases = {}  # id in a worker's reports -> collected id

    class Plugin:
        # The two xdist hooks are optional: without it pytest would reject them as unknown.
        @pytest.hookimpl(optionalhook=True)
        def pytest_configure_node(self, node):
            node.workerinput["ravdo_skip"] = sorted(times.skip)

        @pytest.hookimpl(optionalhook=True)
        def pytest_testnodedown(self, node, error):
            # A crashed worker has no output; the others collected the same tests.
            for name, reported in getattr(node, "workeroutput", {}).get("ravdo_found", []):
                times.found.setdefault(name, None)
                aliases[reported] = name

        def pytest_itemcollected(self, item):
            # Listed here, before -k or -m deselect, so every discovered test is reported.
            times.found.setdefault(item.nodeid, None)
            if item.nodeid in times.skip:
                item.add_marker(pytest.mark.skip(reason="full-only (time budget)"))

        def pytest_runtest_logreport(self, report):
            spent = phases.setdefault(report.nodeid, {})
            spent[report.when] = max(spent.get(report.when, 0), report.duration)
            # A skipped subtest is reported under its test's id, before the test's own call
            # report, so the last one decides. An xfail is reported as skipped too, but it ran.
            if report.when == "call":
                skipped.discard(report.nodeid)
                if report.skipped and not hasattr(report, "wasxfail"):
                    skipped.add(report.nodeid)

    code = pytest.main(args, plugins=[Plugin()])
    merge(times.found, phases, skipped, aliases)
    return int(code)


def tests_in(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from tests_in(test)
        else:
            yield test


def without(suite, names, removed):
    """Take the named tests out of the suite, so no fixture is set up for them alone."""
    kept = []
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            without(test, names, removed)
        elif test.id() in names:
            removed.append(test)
            continue
        kept.append(test)
    suite._tests = kept


def run_unittest(times, args):
    removed = []

    class Result(unittest.TextTestResult):
        started = None  # (test id, start time) of the test that is running
        was_skipped = False

        def startTestRun(self):
            super().startTestRun()
            # Counted as skips: with no test run and none skipped, Python 3.12+ exits 5.
            for test in removed:
                self.addSkip(test, "full-only (time budget)")

        def startTest(self, test):
            self.started, self.was_skipped = (test.id(), time.perf_counter()), False
            super().startTest(test)

        def addSkip(self, test, reason):
            # A skipped subtest has its own id and leaves its test timed.
            if self.started and test.id() == self.started[0]:
                self.was_skipped = True
            super().addSkip(test, reason)

        def stopTest(self, test):
            name, start = self.started
            if not self.was_skipped:
                secs = time.perf_counter() - start
                times.found[name] = max(secs, times.found.get(name) or 0)
            self.started = None
            super().stopTest(test)

    class Runner(unittest.TextTestRunner):
        resultclass = Result

        def run(self, test):
            for case in tests_in(test):
                times.found.setdefault(case.id(), None)
            without(test, times.skip, removed)
            return super().run(test)

    argv = ["python -m unittest", "discover", *args]
    sys.argv = argv
    runner = Runner if times.report or times.skip else None
    try:
        result = unittest.main(module=None, argv=argv, testRunner=runner, exit=False).result
    except SystemExit as done:
        return done.code
    # unittest's own status differs by version: 3.11 exits 0 with no tests, and some 3.12
    # releases exit 5 when setUpClass failed and so no test ran.
    if not result.wasSuccessful():
        return 1
    return 0 if result.testsRun or result.skipped else NO_TESTS


def main(runner, args):
    # As with `python -m`: the project folder is importable, this folder is not.
    if not getattr(sys.flags, "safe_path", False):
        sys.path[0] = os.getcwd()
    times = Times()
    run = run_pytest if runner == "pytest" else run_unittest
    code = run(times, args)
    times.write()
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
