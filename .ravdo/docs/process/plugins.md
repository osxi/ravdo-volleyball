# Plugins and overrides

Reading tier: worker reference (on demand).

Any `ravdo` command can be an executable in any language (ADR-0005), the way `git foo` runs
`git-foo`. Use it to add a command, or to replace a built-in one without touching the rest.

## Where ravdo looks

`ravdo <cmd> [args]` runs the first match:

1. **Override**: `[commands.override] <cmd> = "<path>"` in `ravdo.toml`. The path is relative to
   the project root (absolute paths work too). It replaces the built-in for this project only, and
   only the override runs. A missing file is an error (exit 127); ravdo does not fall back.
2. **Built-in**: the Python command that ships with ravdo (`doctor`, `check`, `records`, ...).
3. **Project plugin**: `ravdo-<cmd>` in `.ravdo-plugins/` at the project root. Set
   `[plugins] dir = "<path>"` to use another directory. Project plugins live outside `.ravdo/`
   so `ravdo upgrade` never touches them.
4. **Bundled plugin**: `ravdo-<cmd>` in `.ravdo/plugins/` (part of the framework; replaced on
   upgrade).
5. **PATH**: `ravdo-<cmd>` anywhere on `PATH`.

Nothing found: `unknown command` with the places searched, exit 2. A plugin named after a
built-in never runs; `ravdo doctor` flags it (use an override instead). Command names with path
parts (`/`, a leading `.`) are never looked up. `--help`, `help` and no arguments always print
the built-in usage. Plugins and overrides need a project (`ravdo.toml`); `version` and `init` work
without one.

`ravdo doctor` prints the protocol, every plugin found in the project and bundled directories,
and every override (a missing or non-executable override counts as a problem). A board backend
that is not bundled gets its `capabilities` verb called; an error or missing required verbs is a
problem. It also lists current backend choices and unavailable seams. See the
[adapter inventory](adapters.md) for defaults, BYO paths, conformance coverage and gap tasks.

## The protocol (v1)

The default config records `protocol = 1` under `[ravdo]`. v1 is deliberately small:

- **Arguments**: everything after `<cmd>`, unchanged.
- **Environment**: the caller's, plus
  - `RAVDO_ROOT`: absolute path of the project root.
  - `RAVDO_PROTOCOL`: the protocol version ravdo speaks (`1`).
  - `RAVDO_CONFIG`: path to the resolved config as JSON (the same text as `ravdo config --json`).
    It is a temp file that ravdo deletes when the call ends; copy it if you need it later.
- **Working directory**: the caller's (like `git`), so relative path arguments work. Use
  `RAVDO_ROOT` for project paths.
- **Result**: stdout, stderr and the exit code pass straight through; the plugin's exit code is
  ravdo's exit code (a signal death becomes 128+N). Commands with structured output accept
  `--json`.
- **Timing**: plugin and override calls append a telemetry timing under the command name, with
  elapsed seconds and success (exit 0). Paths and arguments are not recorded; `full` is false
  because plugin arguments pass through unchanged.
- **Errors from ravdo itself**: 126 when the file is not executable or cannot start (no shebang,
  missing interpreter), 127 when an override points at a missing file.

`ravdo config --json` is the only `ravdo.toml` parser a plugin needs: the defaults merged with the
project's file, keys sorted, TOML dates as ISO text, no timestamps, so the output is the same on
every run. Read `RAVDO_CONFIG` inside a plugin; call `ravdo config --json` from anything else.

A change to the protocol needs a new number, a migration and a CHANGELOG entry (ADR-0002).

## Writing one

```sh
#!/bin/sh
# .ravdo-plugins/ravdo-hello
echo "hello from $RAVDO_ROOT (protocol $RAVDO_PROTOCOL): $*"
```

```python
#!/usr/bin/env python3
# .ravdo-plugins/ravdo-name
import json, os
with open(os.environ["RAVDO_CONFIG"], encoding="utf-8") as fh:
    print(json.load(fh)["project"]["name"])
```

`chmod +x` the file. To replace a built-in, point an override at it:

```toml
[commands.override]
scan = "tools/scan"
```

## Board backends

The board is a backend too (ADR-0006). `[board] backend` in `ravdo.toml` picks it:

- `"backlog-md"` (the default; nothing to configure): the bundled Backlog.md backend. It runs
  in process; `.ravdo/plugins/ravdo-board-backlog-md` serves the same verbs as an executable.
  Set `RAVDO_BACKLOG_CLI` to a command line to replace `npx --yes backlog.md@<version>`.
- Any other name: `ravdo-board-<name>`, found the same way as a plugin (project plugin
  directory, `.ravdo/plugins/`, `PATH`).
- A value with a `/`: a path to the executable, relative to the project root.
- `"flat-files"` (bundled): the minimal reference backend, one JSON file per task under
  `board/tasks/`, no dependencies. Read `lib/ravdo/flat_files.py` before writing your own.
- `"sqlite"` (bundled): the board in one SQLite database, `board/board.sqlite3`, with the Python
  standard library only. The schema is versioned and migrates on open; `ravdo board export <dir>`
  writes the board in the flat-files layout under `<dir>` and `ravdo board import <dir>` loads
  one into an empty sqlite board. Read `lib/ravdo/sqlite_board.py` before backing a board with a
  database.
- `"cli-bridge"` (bundled): maps each verb to a command in `[board.cli]`, so any script or vendor
  CLI can be the board. See [Bring your own board](bring-your-own-board.md).

A backend gets the protocol environment above and is called once per verb:
`<exe> <verb> [args]`, in the project root. Verbs that take input read one JSON object on stdin.
The result is exactly one JSON object on stdout (diagnostics go to stderr): exit 0 on success,
or exit 1 with `{"error": "..."}` and an optional `code` (`invalid-input`, `not-found`,
`conflict`, `unsupported-verb`, `unavailable`). This is the shared adapter transport of ADR-0007
(`ravdo/adapter.py`): any other exit code, a signal, output that is not one JSON object, a
result missing the keys in the table below, or a call slower than 120 seconds (the backend and
everything it started are killed) is an error naming the backend and verb. A selected backend
that is missing or broken is an error; ravdo never falls back to another board.
`capabilities` is checked where ravdo reads it (install, `init`, `ravdo backlog`, conformance):
protocol 1, a `name`, a `verbs` list holding every verb below that is not marked optional.

| Verb | Input | Result |
| --- | --- | --- |
| `capabilities` | | `{"protocol": 1, "name", "verbs": [...], "passthrough": bool}`, plus an optional `"paths": [relative path]` (the board's files; `worker finish`, `close` and `commit` commit them; default `["backlog"]`; conformance fails an absolute, `..` or backslash path) |
| `list [--drafts]` | | `{"tasks": [task, ...]}`, archived tasks included and flagged |
| `get <id>` | | `{"task": task}`, plus an optional `"path"` (the task file, relative to the root; `worker launch` commits it when claiming); an unknown id fails |
| `create` | `{"title", "status"?, "labels"?, "milestone"?, "dependencies"?, "priority"?, "type"?, "criteria"?: [text], "body"?}` | `{"task": task}` |
| `update-status <id> <status>` | | `{"task": task}` |
| `validate` | | `{"problems": [text]}`: what only the backend can see |
| `snapshot` (optional) | | `{"tasks", "milestones", "problems"}`: `list`, `milestones` and `validate` in one call; `ready` asks for it first and falls back to the three verbs when it fails |
| `milestones` | | `{"milestones": [{"id", "title"}]}` |
| `types` (optional) | | `{"types": [text, ...]}`: the configured task types; `followups` validates every item against this list before creating any tasks |
| `records-sync [--check]` | `{"records": [{"kind", "id", "number", "title", "path"}]}` | `{"changes": n}`, or with `--check` `{"problems": [text]}` |
| `init` (optional) | `{"name", "prefix"}` | `{"created": [path]}`: the backend's own scaffold |
| `cli <args>` (when `passthrough`) | | not JSON: serves `ravdo backlog <args>` directly |

`create` is atomic: it takes the backend's lock, refuses a title whose roadmap id (`[EN-012]`)
any task already uses (drafts and archived included) and writes the task. Statuses are exactly
`To Do`, `In Progress` and `Done`; a backend maps its own states onto them. `type` is kept by a
backend that types tasks, as Backlog.md does, and ignored by one that does not; it is not part
of the task shape. Backlog.md's `types` verb reads its configured list through `config get types`.

`validate` and `snapshot` may also answer `"warnings": [text]`, advisory lines that never fail a
command. `ready`, `check` and `tasks` print their count; `ready --warnings` prints each one.
For backends without `types`, `followups` retains the defaults (`feature`, `bug`, `chore`,
`spike`, `docs`, `human`). A failing advertised `types` verb aborts filing; it never falls back.

`ravdo init` calls `init` once when it installs into a project, then seeds the first tasks
(`[HU-001]` kickoff on `m-2`, plus `[EN-001]` on `m-1` for an existing project) through `create`.
`init` never overwrites a file and keeps an existing board. A failed `create` is a warning, not
a failed install. Every file a backend writes during the install lands in the install commit; an
install that fails removes the new files and restores clean tracked ones.

A task has exactly these keys: `id`, `title`, `status`, `lane`, `labels`, `milestone`,
`dependencies`, `priority` (`high`, `medium`, `low` or null), `size`, `criteria` (a list of
`{"text", "done"}`), `body`, `archived` and `draft`. `lane`, `milestone` and `size` may be null.
ravdo computes the ready list, gates and board checks from this shape only.

`ravdo board conformance [name|path]` runs every verb against a fresh scratch project,
concurrent creates included, and prints one line per check. The scratch project gets a copy of
the project's `.tool-versions`, so asdf or mise pick the same Node and Python there. A `create` whose stdin is not one JSON
object must exit 1 with `code: invalid-input` and change nothing (the Python SDK does this for you). The shared adapter checks
(`ravdo/adapter_conformance.py`) open and close it: valid capabilities, a `capabilities` call
that changes no file, and an unknown verb refused with exit 1, an error and no change.
A backend is done when it passes.
`ravdo board <verb> [args]` calls one verb and prints its JSON, for debugging.

## Trust

A plugin or override is code the project already chose to run, the same as `[commands]`. ravdo
runs executables only from the project, `.ravdo/` and `PATH`.

## Windows

Untested. ravdo starts the file directly, so it needs something Windows can execute (an `.exe`,
or a script with a registered file association); shebang lines are not honored there. In the
plugin directories the name must be exactly `ravdo-<cmd>` (no extension); on `PATH` the usual
`PATHEXT` extensions apply.

## Known limitations

- `ravdo board conformance` copies only the `.tool-versions` in the project root. Versions set in
  a parent directory's file, or only in `.nvmrc`, `mise.toml` or another file, do not reach the
  scratch project.

## Check runners

`ravdo check` runs the quick gates (privacy scan, records, board, docs budget, ...) itself, picks
each job's shell command (`test_full` under `--full`, otherwise `test`; `[commands]`, then
`[check.extra]`) and hands the jobs to a runner (ADR-0007). `[check] runner` picks it:

- `"shell"` (the default): the bundled runner, in process. `.ravdo/plugins/ravdo-check-shell`
  serves the same verbs as an executable; select it with its path to check it like any other.
- A name: `ravdo-check-<name>` (project plugin directory, `.ravdo/plugins/`, `PATH`).
- A value with a `/`: a path to the executable, relative to the project root.

A missing runner fails the check (`FAILED: check runner`); ravdo never falls back to another one.
The runner gets the adapter transport (one call per verb, JSON in and out, exit 0 or 1 with
`{"error": "..."}`) and answers `capabilities` (protocol 1, `verbs` holding `run`) and:

| Verb | Input | Result |
| --- | --- | --- |
| `run` | `{"specs": [{"name", "cmd", "log"}], "timeout": seconds per job, "jobs": cap or null, "full": bool}` | `{"success": bool, "jobs": [{"name", "rc", "secs", "log"}]}` in spec order |

Run each `cmd` as a shell string in the project root (the runner calls the configured strings
directly, not through `ravdo test` or a `[commands.override]`; `ravdo command conformance` pins this), writing stdout and stderr to the root-relative `log` path.
At most `jobs` run at once (all when null); a non-null cap is also each job's `RAVDO_JOBS`. A job still running `timeout` seconds after it
started is killed with its children, the log ends with `timed out after Ns`, and `rc` is nonzero.
A job that fails does not stop the others. One `check` calls `run` up to twice: format and lint,
then, only when those pass, the other jobs ([checks.md](checks.md#format-and-lint-first)). The second
call's `cmd` strings may start with `export RAVDO_JOBS=N;`, which wins over `jobs`
([sharing CPUs](checks.md#sharing-cpus)). `ravdo` waits for the runner `timeout` seconds per
wave of jobs plus a minute. A bundled runner prints each job as it ends; for a runner executable
`ravdo` prints the jobs after it exits. `ravdo check conformance [name|path]` runs the suite;
`tests/fixtures/ravdo-check-synthetic` is a stdlib-only example. `ravdo doctor` names the
effective runner and checks the file, without calling it.

## Worker launchers

`[worker] launcher` selects `ravdo-launcher-<name>` or an executable path; `herdr` and `headless` are
bundled, and without the key ravdo uses Herdr when it is installed.
`ravdo worker conformance [name|path]` checks the same launch-result and failure profile against
Herdr and BYO launchers. See the [profile, conformance fixtures and Git/tmux guide](worker-launchers.md).
