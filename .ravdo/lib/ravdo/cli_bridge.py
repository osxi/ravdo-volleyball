"""The bundled cli-bridge board backend: any command line serves a board verb (RV-46, ADR-0006).

`[board] backend = "cli-bridge"` plus a `[board.cli]` table maps verbs to command templates:

    [board.cli]
    list = "mytool list --json"
    get = "mytool get"

Each template is split like a shell line (no shell runs) and the verb's arguments are appended.
The command gets the verb's JSON payload on stdin and the protocol environment plus
RAVDO_BOARD_VERB, runs in RAVDO_ROOT and prints one JSON object, so `jq` fits in the middle.
Relative paths in a template start from `base` (default: the project root). `timeout` is
seconds per call (default 60). `cli` maps `ravdo backlog <args>`; it is not JSON. Contract:
docs/process/plugins.md.
"""

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import taskshape

NAME = "cli-bridge"
SETTINGS = ("base", "timeout")
TIMEOUT = 60
PAYLOAD_VERBS = ("create", "records-sync", "init")


class Failure(Exception):
    pass


def table(env: dict) -> dict:
    with open(env["RAVDO_CONFIG"], encoding="utf-8") as fh:
        return ((json.load(fh).get("board") or {}).get("cli")) or {}


def argv_for(verb: str, args: list[str], mapping: dict, env: dict) -> list[str]:
    template = mapping.get(verb)
    if not template:
        raise Failure(
            f'{verb} is not mapped: add [board.cli] {verb} = "<command>" to ravdo.toml'
            if mapping
            else f'no [board.cli] table in ravdo.toml: add [board.cli] {verb} = "<command>"'
        )
    try:
        words = shlex.split(str(template))
    except ValueError as err:
        raise Failure(f"[board.cli] {verb} is not a command line: {err}") from None
    if not words:
        raise Failure(f"[board.cli] {verb} is empty")
    if "/" in words[0] and not os.path.isabs(words[0]):
        words[0] = str(Path(mapping.get("base") or env["RAVDO_ROOT"], words[0]).expanduser())
    return [*words, *args]


def run_verb(verb: str, args: list[str], payload: str, mapping: dict, env: dict) -> dict:
    argv = argv_for(verb, args, mapping, env)
    try:
        done = subprocess.run(
            argv,
            input=payload,
            capture_output=True,
            text=True,
            cwd=env["RAVDO_ROOT"],
            env={**env, "RAVDO_BOARD_VERB": verb},
            timeout=float(mapping.get("timeout") or TIMEOUT),
            check=False,
        )
    except FileNotFoundError:
        raise Failure(f"{verb}: command not found: {argv[0]}") from None
    except OSError as err:
        raise Failure(f"{verb}: cannot run {argv[0]}: {err.strerror}") from None
    except subprocess.TimeoutExpired:
        raise Failure(
            f"{verb}: {argv[0]} timed out after {mapping.get('timeout') or TIMEOUT}s"
        ) from None
    try:
        out = json.loads(done.stdout)
    except json.JSONDecodeError:
        out = None
    if done.returncode:
        if isinstance(out, dict) and out.get("error"):
            raise Failure(f"{verb}: {out['error']}")
        detail = (done.stderr or done.stdout).strip()[:300]
        raise Failure(
            f"{verb}: {argv[0]} exit {done.returncode}" + (f": {detail}" if detail else "")
        )
    if out is None:
        raise Failure(
            f"{verb}: {argv[0]} output is not JSON: {(done.stderr or done.stdout).strip()[:300]}"
        )
    if not isinstance(out, dict):
        raise Failure(f"{verb}: {argv[0]} output is not a JSON object")
    return out


def passthrough(args: list[str], mapping: dict, env: dict) -> int:
    try:
        argv = argv_for("cli", args, mapping, env)
        return subprocess.call(argv, cwd=env["RAVDO_ROOT"], env={**env, "RAVDO_BOARD_VERB": "cli"})
    except Failure as err:
        print(f"ravdo: board backend {NAME}: {err}", file=sys.stderr)
    except OSError as err:
        print(f"ravdo: board backend {NAME}: cannot run: {err.strerror}", file=sys.stderr)
    return 1


def handle(verb: str, args: list[str], stdin: str, env: dict) -> tuple[int, dict]:
    mapping = table(env)
    try:
        if verb == "capabilities":
            verbs = [
                v
                for v in (*taskshape.VERBS, "init", "snapshot")
                if v == "capabilities" or mapping.get(v)
            ]
            return 0, {
                "protocol": int(env["RAVDO_PROTOCOL"]),
                "name": NAME,
                "verbs": verbs,
                "passthrough": bool(mapping.get("cli")),
            }
        if verb not in (*taskshape.VERBS, "init", "snapshot"):
            raise Failure(f"unknown verb {verb!r}")
        return 0, run_verb(verb, args, stdin if verb in PAYLOAD_VERBS else "{}", mapping, env)
    except Failure as err:
        return 1, {"error": str(err)}


def protocol_main(argv: list[str]) -> int:
    verb, args = (argv[0], argv[1:]) if argv else ("", [])
    env = dict(os.environ)
    if verb == "cli":
        return passthrough(args, table(env), env)
    stdin = sys.stdin.read() if verb in PAYLOAD_VERBS else ""
    try:
        if stdin and not isinstance(json.loads(stdin), dict):
            raise ValueError("stdin must be one JSON object")
    except ValueError as err:
        print(json.dumps({"error": f"stdin is not valid JSON: {err}", "code": "invalid-input"}))
        return 1
    rc, out = handle(verb, args, stdin, env)
    print(json.dumps(out))
    return rc
