"""Bundled status probe for the headless launcher's workers, independent of core's READY policy.

A headless worker's process ends with its turn, so it is `working` or `gone`; a finished handoff
makes a gone worker READY in core. It never waits for an approval (`blocked`) or for input (`idle`).
"""

from pathlib import Path

from . import headless, monitor, worker_state

STATUSES = ("working", "gone")


def status(cfg, req):
    agent = worker_state.agent(cfg.root, Path(req["worktree"]))
    if agent is None or agent["worker"] != req["worker"]:
        return {"status": "gone"}
    if headless.alive(agent):
        return {"status": "working"}
    _, said = headless.outcome(headless.events(cfg.root, agent))
    task = agent.get("task", "<ID>")
    return {
        "status": "gone",
        "hint": f"its turn ended: {said}; see `{cfg.cli} worker read {task}`, continue it with "
        f'`{cfg.cli} worker send {task} "<message>"`',
    }


def handle(cfg, verb, args, payload):
    if verb == "capabilities":
        verbs = list(monitor.VERBS)
        return 0, {"protocol": 1, "name": "headless", "verbs": verbs, "statuses": list(STATUSES)}
    if verb != "status":
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    bad = monitor.problems(payload)
    if bad or args:
        return 1, {"error": bad or "status takes no arguments", "code": "invalid-input"}
    try:
        return 0, status(cfg, payload)
    except (RuntimeError, OSError, KeyError, TypeError, ValueError) as err:
        return 1, {"error": f"headless status probe failed: {err}"}
