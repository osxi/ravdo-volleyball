# Bring your own board

Reading tier: worker reference (on demand).

ravdo keeps its tasks in a board backend (ADR-0006). Backlog.md is the default. Any other tool
can be the board in one of two ways. Both pass `.ravdo/ravdo board conformance`, and the verbs and
the task shape are the ones in [plugins.md](plugins.md).

| You have | Use |
| --- | --- |
| A script or vendor CLI that can print JSON | `cli-bridge`: a few lines of `ravdo.toml`, no plugin |
| A board you want to code against an API | a Python backend on `ravdo.board_sdk` (or any language) |

## cli-bridge: map each verb to a command

```toml
[board]
backend = "cli-bridge"

[board.cli]
list = "tools/shell-board list"
get = "tools/shell-board get"
create = "tools/shell-board create"
update-status = "tools/shell-board update-status"
validate = "tools/shell-board validate"
milestones = "tools/shell-board milestones"
records-sync = "tools/shell-board records-sync"
```

Rules:

- A template is split like a shell line (nothing runs through a shell). ravdo appends the verb's
  arguments (`get AB-3` runs `tools/shell-board get AB-3`).
- The command runs in the project root (with a
  [separate workflow folder](plugins.md#separate-workflow-folder), in that one) with the protocol
  environment (`RAVDO_ROOT`, `RAVDO_CODE_ROOT`, `RAVDO_CONFIG`, `RAVDO_PROTOCOL`) plus
  `RAVDO_BOARD_VERB`. `create`, `records-sync` and `init` get their JSON on stdin.
- It prints one JSON object on stdout and exits 0. To refuse, print `{"error": "..."}` and exit
  1. A non-zero exit with no JSON reports the exit code and stderr; output that is not JSON,
  a missing command and a timeout each name the verb and the command.
- A path with a `/` that is not absolute starts at the project root (or `base`, see below).
- `capabilities` is answered by the bridge: the verbs you mapped. Map at least `list`, `get`,
  `create`, `update-status`, `validate`, `milestones` and `records-sync`; `init` (the install)
  refuses a bridge missing one and the conformance suite names them. `init` and `snapshot` are optional. `snapshot` saves `ready` two
  extra calls.
- `cli = "vendor-cli"` makes `ravdo backlog <args>` run it (stdio passes through, no JSON).
- Settings in the same table: `timeout` (seconds per call, default 60) and `base` (where
  relative paths start; `board conformance` sets it to your project root, so the same
  mapping works in the scratch project).

`jq` is the glue: `vendor list --json | jq '{tasks: map({id: .key, ...})}'` inside a script maps
a foreign shape onto the task shape (see the example below).

### Worked example in shell

`.ravdo/examples/board/shell-board` is a complete board in `sh` and `jq`: tasks sit in a JSON
file, `create` takes a lock so concurrent creates cannot share a roadmap id, and each verb is a
`case` arm. Copy it, point `[board.cli]` at the copy, then check it:

```sh
.ravdo/ravdo board conformance
```

The suite runs against a scratch project, so your real board is untouched. It must print
`conformance: all N passed`.

## Python: the SDK

`ravdo.board_sdk` gives you a `Board` base class. Override the verbs you support; `validate`,
`milestones` and `records_sync` have empty defaults and `snapshot` is built from `list_tasks`.

```python
#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lib"))  # the .ravdo/lib of your project

from ravdo.board_sdk import Board, Failure, serve

class MyBoard(Board):
    name = "mine"
    def list_tasks(self, drafts=False): ...        # normalized task dicts
    def get_task(self, task_id): ...
    def create_task(self, payload):
        with self.lock():                          # id check and write are one step
            ...
    def update_status(self, task_id, status): ...

serve(MyBoard)
```

Raise `Failure("message")` to refuse a call. `self.root` is the project root and `self.config`
the resolved `ravdo.toml`. `.ravdo/examples/board/python-board` is the full version.

Name the file `ravdo-board-mine` in `.ravdo-plugins/` (then `backend = "mine"`) or point
`[board] backend` at its path. The one-line check:

```sh
.ravdo-plugins/ravdo-board-mine --conformance
```

or `board_sdk.conformance(path)` from Python. Both print the same lines as
`ravdo board conformance` and exit 1 on any failure.

## A database: Postgres or another

The bundled `sqlite` backend (`lib/ravdo/sqlite_board.py`) is the pattern to copy. To back a
board with Postgres, MySQL or another server, keep its design and change the connection:

- **Driver.** Swap `sqlite3.connect` for your driver (for example `psycopg` for Postgres). The
  driver is your dependency, not ravdo's: install it where the backend runs and read the
  connection string from the environment, never from `ravdo.toml` in git.
- **Schema.** Keep the normalized tables and an ordered `MIGRATIONS` list. SQLite stores the
  version in `PRAGMA user_version`; elsewhere keep it in a one-row `schema_version` table,
  updated in the same transaction as the step. Refuse a version newer than the code.
- **Atomic create.** SQLite's `BEGIN IMMEDIATE` makes the database the lock. On Postgres take
  `LOCK TABLE tasks IN SHARE ROW EXCLUSIVE MODE` (or `pg_advisory_xact_lock`) at the start of
  the create transaction, keep the UNIQUE roadmap column, and number ids from the highest one
  under that lock.
- **Types.** Return `archived`, `draft` and each criterion's `done` as booleans and keep NULL as
  `null`, or the task shape check fails.
- **Export.** `export <dir>` reuses the flat-files writer, so any database board can hand its
  tasks to a plain-file board.

Run `.ravdo/ravdo board conformance <path>` against a scratch database before pointing a real
project at it; the suite creates tasks.

## Before you rely on it

- Statuses are exactly `To Do`, `In Progress` and `Done`; map your tool's states onto them.
- Ids come from your tool. ravdo never invents one.
- The suite checks concurrent creates; a backend with no lock fails it.
- Seen running: only the two examples above. A real vendor CLI may need its own auth and rate
  limits, which the bridge does not manage.
