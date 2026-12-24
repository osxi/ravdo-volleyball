"""SDK for writing a ravdo board backend in Python (RV-46; contract in docs/process/plugins.md).

Subclass `Board`, override the verbs your board supports and end the file with `serve(MyBoard)`.
The file is then a complete `ravdo-board-<name>` executable, and `./my-board --conformance`
runs the conformance suite against it. Raise `Failure("message")` to refuse a call.

    sys.path.insert(0, os.path.join(os.environ.get("RAVDO_CODE_ROOT", "."), ".ravdo", "lib"))
    from ravdo.board_sdk import Board, serve

    class MyBoard(Board):
        name = "mine"
        def list_tasks(self, drafts=False): ...
    serve(MyBoard)

Tasks are dicts in the normalized shape (`ravdo.taskshape.FIELDS`). Wrap writes in `lock()`.
`snapshot` defaults to list + milestones + validate; `validate`, `milestones` and `records_sync`
default to "nothing to report".
"""

import contextlib
import json
import os
import sys
import time
from pathlib import Path

from . import plugins

STALE_LOCK_SECONDS = 60  # a lock dir older than this was left by a killed process
PAYLOAD_VERBS = ("create", "records-sync", "init")
METHODS = {  # verb -> Board method
    "list": "list_tasks",
    "get": "get_task",
    "create": "create_task",
    "update-status": "update_status",
    "validate": "validate",
    "milestones": "milestones",
    "records-sync": "records_sync",
    "init": "init",
}


class Failure(Exception):
    """A call the board refuses; its message reaches the user. `code` is an optional error code."""

    def __init__(self, message: str = "", code: str | None = None):
        super().__init__(message)
        self.code = code


class Board:
    name = "python-board"

    def __init__(self):
        self.root = Path(os.environ.get("RAVDO_ROOT") or ".")

    @property
    def config(self) -> dict:
        """The resolved ravdo.toml (what `ravdo config --json` prints)."""
        with open(os.environ["RAVDO_CONFIG"], encoding="utf-8") as fh:
            return json.load(fh)

    @contextlib.contextmanager
    def lock(self, wait: float = 30):
        """A cross-process lock for writes; creates must hold it from the id check to the write.

        A lock dir older than STALE_LOCK_SECONDS (a killed holder) is reclaimed, so keep the
        critical section well under that."""
        path = self.root / ".board.lock"
        deadline = time.monotonic() + wait
        while True:
            try:
                path.mkdir()
                break
            except FileExistsError:
                if reclaim_stale(path):
                    continue
                if time.monotonic() > deadline:
                    raise Failure("board lock is busy") from None
                time.sleep(0.01)
        try:
            yield
        finally:
            with contextlib.suppress(FileNotFoundError):
                path.rmdir()

    def list_tasks(self, drafts: bool = False) -> list[dict]:
        raise NotImplementedError

    def get_task(self, task_id: str) -> dict:
        raise NotImplementedError

    def create_task(self, payload: dict) -> dict:
        raise NotImplementedError

    def update_status(self, task_id: str, status: str) -> dict:
        raise NotImplementedError

    def validate(self) -> list[str]:
        return []

    def milestones(self) -> list[dict]:
        return []

    def records_sync(self, records: list[dict], check: bool = False) -> int | list[str]:
        """Changes made, or with check=True the problems found."""
        return [] if check else 0

    def init(self, name: str, prefix: str) -> list[str]:
        """Optional: scaffold the board; return the paths created."""
        return []

    def snapshot(self) -> dict:
        return {
            "tasks": self.list_tasks(),
            "milestones": self.milestones(),
            "problems": self.validate(),
        }

    def verbs(self) -> list[str]:
        """The verbs this board serves: the ones it overrides, plus the defaulted ones."""
        defaulted = ("validate", "milestones", "records-sync")
        served = [
            v
            for v, m in METHODS.items()
            if v in defaulted or getattr(type(self), m) is not getattr(Board, m)
        ]
        if "list" in served:
            served.append("snapshot")
        return ["capabilities", *served]

    def call(self, verb: str, args: list[str], payload: dict) -> dict:
        if verb == "capabilities":
            return {
                "protocol": plugins.PROTOCOL,
                "name": self.name,
                "verbs": self.verbs(),
                "passthrough": False,
            }
        if verb not in self.verbs():
            raise Failure(f"unknown verb {verb!r}")
        if verb == "list":
            return {"tasks": self.list_tasks("--drafts" in args)}
        if verb == "get":
            return {"task": self.get_task(need(args, 1, "get <id>")[0])}
        if verb == "create":
            return {"task": self.create_task(payload)}
        if verb == "update-status":
            return {"task": self.update_status(*need(args, 2, "update-status <id> <status>"))}
        if verb == "validate":
            return {"problems": self.validate()}
        if verb == "milestones":
            return {"milestones": self.milestones()}
        if verb == "records-sync":
            done = self.records_sync(payload.get("records", []), "--check" in args)
            return {"problems": done} if "--check" in args else {"changes": done}
        if verb == "init":
            return {"created": self.init(payload.get("name", ""), payload.get("prefix", ""))}
        return self.snapshot()


def reclaim_stale(path: Path) -> bool:
    """Remove a lock dir older than STALE_LOCK_SECONDS; True when it is gone."""
    try:
        age = time.time() - path.stat().st_mtime
    except FileNotFoundError:
        return True
    if age < STALE_LOCK_SECONDS:
        return False
    with contextlib.suppress(FileNotFoundError):
        path.rmdir()
    return not path.exists()


def need(args: list[str], count: int, usage: str) -> list[str]:
    if len(args) != count:
        raise Failure(f"usage: {usage}")
    return args


def read_payload() -> dict:
    """The JSON object on stdin; anything else is an invalid-input failure."""
    try:
        payload = json.loads(sys.stdin.read() or "{}")
    except ValueError as err:
        raise Failure(f"stdin is not valid JSON: {err}", "invalid-input") from None
    if not isinstance(payload, dict):
        raise Failure("stdin must be one JSON object", "invalid-input")
    return payload


def serve(board_class: type, argv: list[str] | None = None) -> None:
    """The entry point of a backend file: one verb per call, or `--conformance`. Exits."""
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--conformance"]:
        sys.exit(conformance(sys.argv[0]))
    verb, args = (argv[0], argv[1:]) if argv else ("", [])
    try:
        payload = read_payload() if verb in PAYLOAD_VERBS else {}
        print(json.dumps(board_class().call(verb, args, payload)))
    except Failure as err:
        print(json.dumps({"error": str(err), **({"code": err.code} if err.code else {})}))
        sys.exit(1)
    sys.exit(0)


def conformance(path: str) -> int:
    """Run the conformance suite against the backend executable at `path`; the exit code."""
    from . import board_conformance  # here: a board call does not need the suite

    return board_conformance.report(board_conformance.run(str(Path(path).resolve())))
