"""Bundled default notifier. `ravdo worker watch` already prints each event line on stdout, so
this sink adds no destination: it accepts the event and reports it delivered."""

import json
import sys

from . import notifier


def handle(verb, args, payload):
    if verb == "capabilities":
        return 0, {"protocol": 1, "name": "stdout", "verbs": list(notifier.VERBS)}
    if verb != "notify":
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    bad = notifier.problems(payload)
    if bad or args:
        return 1, {"error": bad or "notify takes no arguments", "code": "invalid-input"}
    return 0, {"delivered": True}


def serve():
    try:
        rc, out = handle(
            sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], json.load(sys.stdin)
        )
    except (OSError, ValueError, TypeError) as err:
        rc, out = 1, {"error": str(err), "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)
