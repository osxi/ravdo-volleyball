"""Release profile (ADR-0007): read-only plans and explicitly authorized publication."""

import json
import os
import sys
from pathlib import Path

from . import adapter, config, plugins

DEFAULT = "local"
TIMEOUT = 120  # Per call; publication is never retried, including after a timeout.
VERBS = ("capabilities", "plan", "publish")
RESULTS = {
    "plan": {"plan": dict},
    "publish": {"version": str, "target": str, "published": bool, "summary": str},
}


def identity_problem(value):
    if not isinstance(value, dict) or any(
        not isinstance(value.get(k), str) or not value[k].strip() for k in ("version", "target")
    ):
        return "version and target must be nonempty text"
    return ""


def plan_problem(plan):
    bad = identity_problem(plan)
    if bad:
        return bad
    actions = plan.get("actions")
    if (
        not isinstance(actions, list)
        or not actions
        or any(not isinstance(a, str) or not a.strip() for a in actions)
    ):
        return "plan actions must be a nonempty list of nonempty text"
    return ""


def input_problem(verb, args, payload):
    if verb not in VERBS:
        return "unknown verb", "unsupported-verb"
    if not isinstance(payload, dict) or args:
        return "input must be an object without arguments", "invalid-input"
    if verb == "publish" and payload.get("authorized") is not True:
        return "explicit human authorization is required for this plan", "invalid-input"
    if verb == "capabilities":
        bad = "capabilities takes no payload" if payload else ""
    elif verb == "plan":
        bad = identity_problem(payload)
    else:
        bad = plan_problem(payload.get("plan"))
    return (bad, "invalid-input") if bad else None


def handle(cfg, verb, args, payload):
    """The local default describes manual work and cannot perform publication."""
    bad = input_problem(verb, args, payload)
    if bad:
        return 1, {"error": bad[0], "code": bad[1]}
    if verb == "capabilities":
        return 0, {"protocol": 1, "name": DEFAULT, "verbs": list(VERBS), "publishes": False}
    if verb == "publish":
        return 1, {
            "error": "local adapter is plan-only; publish manually or select a publisher",
            "code": "unavailable",
        }
    return 0, {
        "plan": {
            "version": payload["version"],
            "target": payload["target"],
            "actions": [
                "Review release notes and artifacts for this version.",
                "Obtain human authorization, then publish manually to the target.",
            ],
        }
    }


class Release(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg,
            "release",
            name,
            path,
            required=VERBS,
            results=RESULTS,
            extra={"publishes": bool},
            timeout=TIMEOUT,
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            return handle(self.cfg, verb, args, {} if payload is None else payload)
        return super().exchange(verb, args, payload)

    def capabilities(self, complete=True):
        caps = super().capabilities(complete)
        if type(caps.get("publishes")) is not bool:
            raise self.fail("capabilities", "publishes must be boolean")
        return caps

    def call(self, verb, *args, payload=None):
        # Gate publication before negotiation or any executable call. Selection is not approval.
        bad = input_problem(verb, args, {} if payload is None else payload)
        if bad:
            raise self.fail(verb, *bad)
        out = super().call(verb, *args, payload=payload)
        if verb in ("plan", "publish"):
            result = out["plan"] if verb == "plan" else out
            bad = plan_problem(result) if verb == "plan" else ""
            expected = payload if verb == "plan" else payload["plan"]
            if bad or any(result[k] != expected[k] for k in ("version", "target")):
                raise self.fail(verb, bad or "result version/target does not match the request")
            if verb == "publish" and (out["published"] is not True or not out["summary"].strip()):
                raise self.fail(
                    verb, "publication must return published true and a nonempty summary"
                )
        return out


def resolve(cfg):
    value = cfg.get("release", "adapter", default=DEFAULT)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "release adapter must be an adapter name or executable path", "release"
        )
    name, path = adapter.locate(cfg, "release", value)
    return Release(
        cfg,
        name,
        path,
        in_process=value == DEFAULT and path == plugins.BUNDLED / "ravdo-release-local",
    )


def serve():
    try:
        payload = json.load(sys.stdin)
        cfg = config.Config(
            Path(os.environ["RAVDO_ROOT"]), json.loads(Path(os.environ["RAVDO_CONFIG"]).read_text())
        )
        rc, out = handle(cfg, sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], payload)
    except (ValueError, KeyError, OSError):
        rc, out = 1, {"error": "invalid release protocol input", "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)


USAGE = """usage: ravdo release plan <version> <target>
       ravdo release publish <approved-plan.json> --authorize-publish
       ravdo release conformance [name|path]
--authorize-publish asserts explicit human authorization for the exact plan in the file.
Adapter selection and a successful plan never grant publication permission."""


def main(cfg, args):
    if args[:1] == ["conformance"]:
        from . import release_conformance

        return release_conformance.main(cfg, args[1:])
    if (
        len(args) != 3
        or args[0] not in ("plan", "publish")
        or (args[0] == "publish" and args[2] != "--authorize-publish")
    ):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if args[0] == "plan":
            payload = {"version": args[1], "target": args[2]}
        else:
            path = Path(args[1])
            payload = {
                "plan": json.loads((cfg.root / path).read_text(encoding="utf-8")),
                "authorized": True,
            }
        out = resolve(cfg).call(args[0], payload=payload)
    except (adapter.AdapterError, OSError, ValueError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    print(json.dumps(out["plan"] if args[0] == "plan" else out, indent=2, ensure_ascii=False))
    return 0
