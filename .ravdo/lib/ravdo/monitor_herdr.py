"""Bundled Herdr status probe, independent of the core's READY policy."""

import json
import subprocess
import sys

from . import monitor
from .launcher_herdr import herdr


def status(req):
    done = herdr("agent", "get", req["worker"])
    if done.returncode:
        return {"status": "gone"}
    value = json.loads(done.stdout)["result"]["agent"]["agent_status"]
    if value not in monitor.STATUSES:
        raise ValueError(f"unknown Herdr agent status {value!r}")
    return {"status": value, "hint": f"herdr agent read {req['worker']}"}


def handle(verb, args, payload):
    if verb == "capabilities":
        return 0, {"protocol": 1, "name": "herdr", "verbs": list(monitor.VERBS)}
    if verb != "status":
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    bad = monitor.problems(payload)
    if bad or args:
        return 1, {"error": bad or "status takes no arguments", "code": "invalid-input"}
    try:
        return 0, status(payload)
    except (
        RuntimeError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ) as err:
        return 1, {"error": f"Herdr status probe failed: {err}"}


def serve():
    try:
        rc, out = handle(
            sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], json.load(sys.stdin)
        )
    except (OSError, ValueError, TypeError) as err:
        rc, out = 1, {"error": str(err), "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)
