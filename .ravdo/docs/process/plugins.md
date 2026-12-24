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
  - `RAVDO_ROOT`: absolute path of the project root (for a board, records or telemetry adapter, of
    the [workflow folder](#separate-workflow-folder), where its data is).
  - `RAVDO_CODE_ROOT`: absolute path of the code checkout. The same folder as `RAVDO_ROOT` unless
    the project has a separate workflow folder.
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

## Separate workflow folder

A project can keep its workflow in a second repository, cloned outside the code checkout (ADR-0009).
`ravdo workflow external <path>` moves an existing project over and sets the link, `ravdo init
--workflow <path>` starts a project that way, and `ravdo workflow internal` moves it back. In another
clone, set the link yourself, once for all its worktrees:

```sh
git config ravdo.workflow /absolute/path/to/the/workflow/clone
```

`RAVDO_WORKFLOW=<path>` does the same for CI and wins over the git setting. A leading `~` is
expanded; a global git setting is ignored. Without a link nothing changes: both roots are the project.

| Read from the workflow folder | Stays with the code |
| --- | --- |
| `ravdo.toml`, the board, records, `docs/process/`, `docs/product/vision.md`, telemetry, `.ravdo-plugins/`, `.ravdo-docs-budget.json`, relative executable paths in `ravdo.toml` (`[commands.override]`, adapters), and the root agent entry files | `.ravdo/` (a [pin](#pinned-framework)), `[commands]` and check jobs, worktrees, `reports/`, and fixed stubs in place of the entry files |

The stubs say to run `ravdo instructions`, which prints the workflow folder's entry files
(`AGENTS.md` and, where the project has one, the second agent's); edit those. `ravdo upgrade`
refreshes their managed blocks there, for you to commit. The board and records paths are the ones
the adapters' `paths` capability names.

**Switching** refuses, before it changes anything, when either repository has uncommitted changes,
the code checkout is not on its base branch, a worker record or another worktree exists, a
`worker finish` or `close` stopped before its end (`reports/finish/`; run `worker finish <ID>`
again), or a file would be overwritten. It commits in both repositories, and a switch that fails
puts both back. Git history keeps the old copies; ravdo never rewrites it. The workflow folder's
ignore lines, with those for the record links, go in its `.gitignore`, which `upgrade` refreshes; the code repository's go in `.git/info/exclude`, and its
`.gitignore` block loses the lines that name workflow files.

With a link, `ravdo check` starts with a `workflow` step. It fails on a workflow file that is
tracked, staged or not ignored in the code repository, on a changed or missing stub, and on a task id
in the message of a commit that no remote has. Commits made before the switch are not read
(`ravdo.workflowSince` in git config marks where to start). The [privacy scan](checks.md#privacy-scan)
reads both repositories.

A link that is empty, not absolute, or names no folder with a `ravdo.toml` stops every project
command with one message; ravdo never reads the code checkout's files instead. `ravdo doctor` names
the folder in use. Board, records and telemetry adapters run in the workflow folder. Their
conformance suites use two scratch folders and fail an adapter that writes in `RAVDO_CODE_ROOT`.
How a wave runs across the two repositories is in
[integration](integration.md#separate-workflow-repository).

### Pinned framework

Any project can pin the framework (ADR-0011): `ravdo framework pin` replaces the committed files with
a pin in one commit, and `ravdo framework commit` commits the unpacked files again, without a network.
A project with a separate workflow folder has a pin after `workflow external` or `init --workflow`,
and `workflow internal` keeps it. Git then tracks three files in the code repository's `.ravdo/`: the
command `ravdo`, `pin.json` and `.gitignore`. The pin holds the version and a sha256 over all files of
that release, and a commit when the release's tag does not have the installed files. The first command
in a checkout fetches the release with git, checks it and unpacks it beside the three, so every path
under `.ravdo/` works as in a committed install. Every later command checks the files again and
refuses, with their names, when one was changed or added.

| Setting | Meaning |
| --- | --- |
| `git config ravdo.source <url or absolute path>` | Where to fetch from: a mirror, a private repository or a local clone. Per clone; a global setting is ignored. Default: ravdo's public repository, but a pin with a commit has no default |
| `RAVDO_SOURCE` | The same for CI; wins over the git setting |
| `RAVDO_CACHE` | The cache folder, an absolute path. Default: `$XDG_CACHE_HOME/ravdo`, else `~/.cache/ravdo` |

The fetch uses your existing Git login and never asks for one. It is needed once per version and
user: other checkouts unpack from the cache, and `worker launch` unpacks a worker's worktree before
its setup runs. Several checkouts can start at once on one cache; while it is empty, each fetches for
itself. A pin is written only when the source serves exactly the installed files.

A pin with a commit needs a source that you name with one of the first two settings; the public
address counts. Without one every command refuses before it fetches, unpacks or runs anything, also
when the files are already there, and prints how to move the pin to a release or name the source.
Such a pin is written only when its source is named, and then ravdo says what each clone and CI must
set. The fetch, `check` and `doctor` name the commit. The guide says what naming the public address
means and how to review a changed pin.

`ravdo upgrade` commits the new pin; it never switches between the two kinds. With a separate workflow
folder, migrations, instructions and `.ravdo/lock.json` change there, for you to commit; it must be
clean before. A project linked by hand keeps its committed framework; run `workflow internal`, then
`external`, to pin it.

**Switching** refuses what `workflow external` refuses, and an installed framework that its source
does not serve. A framework file that you edited is never replaced. An error, Ctrl-C or SIGTERM puts
everything back. A switch that was killed leaves a marker in the git directory: `check`, `doctor`,
`upgrade` and `workflow` name it, the same command finishes the switch, and the other one undoes it.
`.ravdo/ravdo` runs in every state between.

`ravdo check` starts with a `framework` step in a pinned project (with a separate workflow folder, the
`workflow` step does the same). It fails on a framework file that git tracks, on a pin, ignore file or
command that it does not track, and on a missing or changed `.ravdo/.gitignore`.

Beside a pin, `.ravdo/lock.json` is an ignored local file. It keeps the source commit for
`framework commit`; another clone reads it from git history.

Unpacking adds `/.ravdo/*` to `.git/info/exclude`, for all worktrees of the clone. Older commits have
no ignore file in `.ravdo/`, and without that line git stops at the unpacked files when it moves
between them. `ravdo upgrade` commits all framework files in spite of it, and refuses, with `--force`
too, when `.ravdo/` has a file that git does not track and that is not as `lock.json` has it.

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
| `records-sync [--check]` | `{"records": [{"kind", "id", "number", "title", "path"}]}` | `{"changes": n}`, or with `--check` `{"problems": [text]}`. Files it writes are the backend's own: ravdo ignores and untracks only the [links of the bundled board](records.md#links-in-the-backlogmd-cli) |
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
- Separate workflow folder: the spelling check reads only the code checkout.
- Separate workflow folder: only the root entry files move. Entry files in subfolders, the agents'
  settings folders and the `.gitattributes` block stay with the code.
- Separate workflow folder: of a tool `ravdo.toml` names by relative path, only that file moves, not
  what it loads. A relative path under `.ravdo/` or outside the project stops the switch.
- Separate workflow folder: ignored files move only from `telemetry/` and the board and records
  folders.
- Separate workflow folder: a branch made before the switch still holds the files; merging it brings
  them back, and `check` reports them.
- Separate workflow folder: `upgrade --sync-agents` that drops an agent leaves the managed block in
  that agent's entry file in the workflow folder.
- Pinned framework: in a worktree you make yourself, run any `.ravdo/ravdo` command once before you
  use another file under `.ravdo/`.
- Pinned framework: credentials set in the code repository's own git config are not used for the
  fetch; global ones are.
- Pinned framework: a worker may not get `RAVDO_SOURCE` from your shell. With a pin that has a commit,
  name the source with `git config`, which every worktree shares.
- Pinned framework: once a source is named, `upgrade` leaves a pin with a commit alone until a newer
  version is out. To move it to the release of its own version, unset the source and run the command
  that the refusal prints, with `--to` and that version.
- Pinned framework: Python's bytecode caches (`__pycache__`) in `.ravdo/` are not checked.
- Pinned framework: the file system must keep the executable bit, or the checksum never matches.
- Pinned framework: git leaves the unpacked files in place when it moves to a commit with a committed
  framework. `doctor` reports the files that commit lacks, such as another agent's worker file;
  `git clean -fdxq -e telemetry_prices.local.json -- .ravdo` clears them.
- Pinned framework: a file you add to a committed `.ravdo/` and never commit is removed by the first
  command after you pull a pin, when this clone never had one before.
- Pinned framework: after an upgrade, `framework commit` in a clone that did not run that upgrade
  leaves `source_commit` in the lock empty.
- Pinned framework: a read-only checkout runs only when it is unpacked already.
- Pinned framework: commits pinned to 0.5.x have a command that does not write the line in
  `.git/info/exclude`. A clone gets it when it first unpacks a later version.
- Separate workflow folder: a switch killed outright (SIGKILL, power loss) is not undone. Look at
  `git status`, `git log` and `git config ravdo.workflow` before you run it again.
- Separate workflow folder: the link is per repository, so two ravdo projects in one repository share
  it.
- Separate workflow folder: asdf and mise pick the board CLI's Node version from the workflow folder,
  which needs its own `.tool-versions`.
- Separate workflow folder: run ravdo from the code checkout. In the workflow folder it takes that
  folder for the whole project, and its commands run there.
- When git refuses to read the repository ("dubious ownership", common in CI containers), its link
  is not seen; set `RAVDO_WORKFLOW` there.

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
Add nothing else to the log: `check` reads its last line to tell a job that did nothing from a pass
([the result line](checks.md#the-result-line)); `rc` is 0 for both.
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
