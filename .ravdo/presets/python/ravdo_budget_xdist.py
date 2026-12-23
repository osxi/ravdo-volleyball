"""The time budget contract inside a pytest-xdist worker; loaded by budget_runner.py with `-p`.

A worker is a new process without the runner's plugin object, and only it collects tests. The
runner hands it the skip list in `workerinput` and takes the collected ids back in `workeroutput`.
Without that input (the controller, or a run that is not distributed) these hooks do nothing.
"""

import pytest

SKIP = "ravdo_skip"  # workerinput: the ids to skip
FOUND = "ravdo_found"  # workeroutput: [collected id, id in this worker's reports] per test

items = []  # (collected id, item) of every test, also the ones deselected later


def pytest_itemcollected(item):
    asked = getattr(item.config, "workerinput", {})
    if SKIP not in asked:
        return
    items.append((item.nodeid, item))
    if item.nodeid in asked[SKIP]:
        item.add_marker(pytest.mark.skip(reason="full-only (time budget)"))


def pytest_sessionfinish(session):
    config = session.config
    if SKIP in getattr(config, "workerinput", {}):
        # The id is read again here: `--dist loadgroup` renames a test after collection.
        config.workeroutput[FOUND] = [[name, item.nodeid] for name, item in items]
