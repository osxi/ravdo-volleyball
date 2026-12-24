# Changelog

Newest release first. One `## <version>` section per release; name every changed
ravdo.toml key. The shape check in `config_shape.py` enforces this.

## 0.6.0

- Records: git no longer tracks the links in `backlog/decisions/` and `backlog/docs/` that show
  records in the Backlog.md CLI. The managed `.gitignore` block names them, and `upgrade` takes them
  out of git in its commit and leaves them on disk; with a separate workflow repository it stages
  that there for you to commit. `ravdo backlog` and `ravdo doctor` make missing links first, so a
  clone or a new worktree needs no step. `records check` passes without the links and still fails on a
  stale one. `worker finish` and `worker commit` take out links that an older branch brings back.
  Your own files in the two folders stay as they are, and `records sync` no longer replaces a real
  file or removes a link of yours. Other board backends are not affected (`records.md`, "Links in
  the Backlog.md CLI"). No ravdo.toml key changed.
- Commands start faster: each loads only the modules it uses, and the bundled board, launcher,
  monitor, notifier and telemetry executables no longer load the installer or the conformance suites.
  `ravdo version` took 131 ms and takes 79 ms on one machine. A module that cannot be imported is
  named with its file and line, and other commands still work. `check` loads every module and fails
  when one cannot be imported. `upgrade`, `workflow` and `worker` load them all before they start,
  because they can replace the framework they run from. No ravdo.toml key changed.
- New: `ravdo framework pin` and `ravdo framework commit` switch any project between a pinned and a
  committed framework, in one commit. With a pin, git tracks three files in `.ravdo/` instead of about
  180; the board, records and `ravdo.toml` stay where they are. `framework commit` works offline. A
  switch that was killed is named by `check` and `doctor` and can be finished or undone. The guide says
  what a pin costs and how CI and an offline machine fill the cache. New installs stay committed, and
  `upgrade` names the command and never switches. A plugin called `ravdo-framework` now needs
  `[commands.override]`. No ravdo.toml key changed.
- Changed: `workflow internal` keeps the pin. Run `ravdo framework commit` after it to commit the
  framework, as it did before. `workflow external` works in a fresh clone of a pinned project.
- Pinned framework: older commits can be checked out and bisected, and `git add -A` there does not pick
  up unpacked files: unpacking adds a line to `.git/info/exclude`. `doctor` tells such leftovers from
  your edits. A merge conflict in `pin.json` is named, with the command that solves it. `check` also
  fails on a pin, ignore file or command that git does not track.
- `upgrade` commits framework files that an ignore rule hides, also those that an earlier upgrade left
  out. It refuses, with `--force` too, when `.ravdo/` has a file of yours that git does not track,
  because no commit would keep it.

## 0.5.1

- Security: a framework pin that names a commit now runs only when you name its source yourself.
  Projects with a pinned framework should upgrade. No ravdo.toml key changed.
- Pinned framework: several clones or CI jobs that start at once on an empty or damaged cache no
  longer fail with `[Errno 2]`. A good cache entry is never removed or replaced, and a damaged one is
  moved away whole. The fix is in the entry file, so a project gets it when its pin moves to this
  release. No ravdo.toml key changed.
- Language statistics: the managed `.gitattributes` block has `/.ravdo/** linguist-vendored`, so
  GitHub leaves ravdo's files out of a project's language bar and still shows their diffs.
  `upgrade` adds the line to an existing project. With `[project] changelog` set to `""` the block
  stays and holds only this line. No ravdo.toml key changed.
- Doctor: for a preset's `lint`, `format`, `format_check`, `test` and `test_full` it names the real tool
  (`ruff`, `eslint`, `cargo clippy`) in place of `sh` and says whether it runs. A tool that is missing
  or does not run, such as a version-manager shim with no version set, is now a problem: doctor
  exits 1 where it said `doctor: clean`. So is a missing GdUnit4 addon in a Godot project, which
  `test` cannot run without. A command that is not configured stays information. For
  Python it also says when `setup` will refuse, with the fix. The probes download nothing and
  change no project file (`presets.md`, "What doctor checks"). No ravdo.toml key changed.
- Changelog: the managed `.gitattributes` comment uses neutral wording about keeping both sides
  of changelog edits. New installs write it, and `upgrade` refreshes the old comment. No ravdo.toml
  key changed.
- Node licensing: with pnpm, yarn 4 and bun, an optional package for another system, processor or C
  library is printed as not judged on every check and no longer fails it. Under yarn 4 the same goes
  for a missing package that only such a package needs, such as `node-gyp` in a Vite project on
  Linux. A required, installed or otherwise unknown package still fails. Yarn 1 lockfiles do not
  name a package's system, so there they still fail (`licensing.md`, "Known limitations"). No
  ravdo.toml key changed.
- Privacy scan: with a separate workflow repository, `scan` and `check` also read that repository's
  files, with the same `[privacy]` settings, and a finding names the workflow folder and the file.
  `check` can now fail on what is already there, and it fails when the workflow folder is not a git
  repository of its own (`checks.md`, "Privacy scan"). Without one nothing changes. No ravdo.toml
  key changed.

## 0.5.0

- Python preset: `lint` leaves out `.ravdo/`, as `format` does. Newer ruff releases turn on more rules
  by default (seen with 0.17.8), so `lint` failed on ravdo's own files in a project with no ruff
  settings. No ravdo.toml key changed.
- Python preset: worktrees that share a virtual environment each test their own code. In a src
  layout without uv, `test`, `run` and `shot` put the checkout's own `src/` first on `PYTHONPATH`,
  and `setup` in a linked worktree no longer points the environment at that worktree when it names
  another checkout, so removing the worktree does not break main. If main fails with
  `ModuleNotFoundError` outside these commands, run `.ravdo/ravdo setup` there once. `src/` now
  also comes before an installed copy of the project. No ravdo.toml key changed.
- Doctor: when the worker sandbox cannot run (always on macOS), its line now says that `worker
  launch` will refuse Claude workers and names `sandbox = "off"` under `[worker]`. The README
  requirements say what that setting gives up. No ravdo.toml key changed.
- Telemetry: the evidence of `ravdo telemetry suggest` now shows bad results. `worker finish` records
  a failed `check --full`, and a new signal, `check_failures`, keeps the number after the pass that
  follows. `worker send` counts correction rounds in `corrections` until you record a number yourself.
  A row with some unpriced slices shows the average of the priced ones and how many there were, in
  place of `unknown cost`, and each row names the model versions behind it. Slices from before this
  have no failure count and show as not recorded. The ranking keys are the same, but a row with a
  partly known cost now ranks by it (`telemetry-store.md`, "Outcomes"). No ravdo.toml key changed.
- Python preset: `test` runs pytest when the project declares it in `requirements-dev.txt`, the
  `dev` extra, the `dev` dependency group or `[tool.uv] dev-dependencies`, not only when it
  configures it. Such a project ran unittest before, so pytest tests that already fail now fail
  `check`; declared but not installed pytest fails and names `.ravdo/ravdo setup`. A run that
  collects no tests now exits 0 and `check` ends with `no tests ran: test` in place of a pass, on
  every Python version. No ravdo.toml key changed.
- Check: an email finding now names `[privacy] allow_emails`, and a privacy scan finding no longer
  stops `check` at once: format, lint, tests and the other jobs run and report, then it fails.
  `ravdo scan` now honors `allow_emails` as `check` does. No ravdo.toml key changed.
- Workers: `ravdo worker finish` moves the base branch only to a commit that passed `check --full`.
  It used to merge first, so a slice that failed stayed on main. It now merges, runs `setup` and
  `format`, and checks in a temporary worktree beside the project, then fast-forwards. After a
  failure, correct the slice on its branch and run it again. You can claim tasks and edit the board
  meanwhile. **Changed:** resolve a conflict in the worktree that finish names, not in the main
  checkout; formatting changes land with the merge; and `[commands].setup` must make what a check
  needs from ignored folders such as `node_modules`, because the main checkout's are not used.
  Single ignored files (`*.local.*`, `.env`) are copied (`integration.md`, "The temporary
  worktree"). No ravdo.toml key changed.
- Workers: `ravdo resume` starts with the close-out steps still owed, each with the command that
  settles it: a launched worker whose task is not claimed, a complete handoff not merged, a merged
  task not Done, and handoff follow-ups not on the board. It works them out from git, the board,
  handoffs and telemetry, and says so when nothing is owed or it cannot tell. `--json` has them under
  `owed` (null when unknown). To stay within 40 lines, it now lists at most 4 tasks in progress, 3
  handoffs and 5 worktrees, also in `--json`. No ravdo.toml key changed.
- Check: a job whose command found nothing to run is no longer reported as passed. A Node project
  without test, lint or format scripts now ends with `Checks passed; not configured: format_check,
  lint, test.` in place of `All checks passed.`; the same goes for Python without ruff, Rails without
  rubocop and Godot without `.gd` files (`nothing to check`). The exit status stays 0. The worker
  contract and `AGENTS.md` say when a worker may hand off with that line. A command of your own can
  report a skip too (`checks.md`, "The result line"). No ravdo.toml key changed.
- Workers: `ravdo worker launch` now refuses a launch above `policy.max_workers` (default 3), or a
  Codex launch above `policy.max_codex` (default 1), before it creates a worktree, and names the
  workers that hold the slots. Both were only stated in the process docs. `0` allows no such worker.
  A custom launcher without a `[worker] monitor` holds a worker's slot until its worktree is removed.
  No ravdo.toml key changed.
- Workers: `ravdo worker finish` completes in a project without a `format` command, as the generic
  preset leaves it: it says so and goes on to `check --full`. It used to stop after the merge. Run
  it again for a task left that way. No ravdo.toml key changed.
- Telemetry: `harvest` now reads the branch the project merges to. It read `main` unless
  `[telemetry] base_branch` said otherwise, so a `master` project derived no outcomes. That key now
  defaults to empty, which follows `[policy] base_branch`, else the repository's default branch; an
  explicit value still wins. `harvest` warns when git does not know the branch.
- Telemetry: `telemetry prices` reads each provider's page on its own. A page that cannot be
  fetched or parsed no longer blocks the other provider's prices; it is named and the command exits
  1. OpenAI cells with short and long context prices parse, costed at the short price, which can
  underestimate. The shipped prices add `claude-opus-5-6` and `claude-sonnet-5-6`. No ravdo.toml
  key changed.
- Workflow: with a separate workflow repository, the code repository no longer holds the framework.
  `ravdo workflow external` and `ravdo init --workflow` leave three files in `.ravdo/`: the command, an
  ignore file and `pin.json` with the version and its checksum. The first command fetches that release
  with git once per version, keeps it in `~/.cache/ravdo` and refuses files that do not match. For a
  mirror or a private repository set `git config ravdo.source`, or `RAVDO_SOURCE` in CI. `upgrade`
  changes the pin, runs migrations on the workflow folder and refuses when that folder is not clean;
  `workflow internal` commits the framework again. A custom launcher gets `prepare` for every worker of
  such a project (`plugins.md`, "Pinned framework"; the guide). Other projects do not change. No
  ravdo.toml key changed.
- Workflow: `ravdo workflow external <path>` moves a project's board, records, process docs,
  `ravdo.toml`, plugins, telemetry and agent instructions into a separate private repository, and
  `ravdo workflow internal` moves them back. Both commit in both repositories, refuse a dirty
  checkout, a live worker or a stopped `worker finish` or `close`, and keep Git history as it is.
  `AGENTS.md` and `CLAUDE.md` become fixed stubs; `ravdo instructions` prints the full files.
  `ravdo init --workflow <path>` (also asked interactively, off by default) starts a project this
  way. In such a project `check` first fails on a workflow file that is tracked, staged or not
  ignored, on a changed stub and on a task id in an unpushed commit message. `upgrade` refreshes
  the instructions in the workflow folder. Without the option nothing changes (`plugins.md`,
  "Separate workflow folder"; the guide). No ravdo.toml key changed.
- Licensing: the `node` preset's `[commands].licenses` command now covers pnpm, yarn and bun
  lockfiles; it used to fail with them. They name no licenses, so it reads the installed packages:
  run `ravdo setup` before `check`. A locked package that is not installed, such as an optional one
  for another system, has an unknown license and fails the check. Plug'n'Play installs and
  `bun.lockb` are refused with a message (`presets.md`, `licensing.md`). No ravdo.toml key changed.
- Workers: while a sandboxed Claude worker exists, `ravdo worker` commands warn when `HEAD`, the index
  or a ref of the main checkout is not where git's own logs, the tags recorded at launch or your files
  say it should be. A worker command that was running while you used git there could have changed it
  (`worker-sandbox.md`). A worker launched before this version has no tag record, so its tags are not
  checked. No ravdo.toml key changed.
- Workers: a sandboxed Claude worker's shell can no longer read a credential file that was replaced
  while its command ran, such as `~/.claude.json`. The home folder is hidden and its other entries at
  launch are shown again, so what is added to it later is not visible to that worker. A shell write
  to a place in home or the main checkout that is not opened may no longer fail: it is dropped when
  the command ends (`worker-sandbox.md`). No ravdo.toml key changed.
- Workers: the shipped Claude settings ask before far fewer commands. With `[worker] sandbox = "off"`
  a Claude worker is asked about `ravdo changelog`, a bare `git commit`, `git commit --amend`,
  `--no-verify` and `-n`, and `git add --force` and `-f`; other spellings and options now run without
  a prompt. Deny rules and sandboxed workers are unchanged. No ravdo.toml key changed.
- Workflow: first part of keeping the workflow in a separate private repository (ADR-0009). With
  `git config ravdo.workflow <path>` in the code repository, or `RAVDO_WORKFLOW`, ravdo reads
  `ravdo.toml`, the board, records, telemetry and project plugins from that folder
  (`plugins.md`, "Separate workflow folder"). Without the link nothing changes. No ravdo.toml key
  changed.
- Workers: with a separate workflow repository, `ravdo worker` claims tasks and commits the board and
  records there, and the code repository gets only a merge whose message names no task or branch.
  `worker finish` pushes the code before the workflow, and running it again after a stop at any step
  does what is left. Sandboxed workers read the workflow folder and cannot write it
  (`integration.md`, "Separate workflow repository"). No ravdo.toml key changed.
- Adapters: every plugin and adapter also gets `RAVDO_CODE_ROOT`, the code checkout. The board, records
  and telemetry conformance suites now use separate folders for it and `RAVDO_ROOT`, and fail an
  adapter that writes in the code one. A Python board that finds `.ravdo/lib` through `RAVDO_ROOT`
  should use `RAVDO_CODE_ROOT`.
- Workers: `worker approve` judges only one simple command. A chain, pipe, redirect, substitution,
  variable (also `RAVDO_JOBS=4 ...`), glob, comment or backslash now escalates, whatever your lists
  say, and so does an option of `git`, `grep`, `sed` or `wc` that the policy does not list. Nothing that
  escalated before is allowed now. A denied command inside such a line, as in `git status && git push`,
  escalates instead of being denied, so `--once` can answer it: read the whole line. With
  `auto = true` the watch answers fewer prompts (`worker-approvals.md`). No ravdo.toml key changed.

## 0.4.0

- Licensing: a preset can report dependency licenses to the `licensing` check through the new
  optional key `[commands].licenses`. The `node` preset sets it (npm lockfiles only): with
  `[licensing] check = true`, a dependency with an unknown or unlisted license now fails a new
  install's check. It does nothing with the check off, and `upgrade` does not add the key; an
  existing Node project adds `licenses = "sh .ravdo/presets/node/node-tool licenses"`.
- Licensing: the default `[licensing] allowlist` now includes ISC, a permissive license common in npm
  packages. A list already in your `ravdo.toml` is not changed; add `"ISC"` there if you want it.
- Docs: `worker-approvals.md` is rewritten and a third as long. It says first that the OS sandbox is
  the worker's boundary and that permission rules and `worker approve` are convenience, and then which
  workers prompt at all. No ravdo.toml key changed.
- License: an installed copy now carries ravdo's MIT license as `.ravdo/LICENSE`; it covers the
  files in `.ravdo/`, not your project. No ravdo.toml key changed.
- Licensing: new command `ravdo licensing add <file> --license L --source S --author A` computes the
  file's hash and writes its registry entry and credits line (`licensing.md`).
- Presets: `[check.time_budget]` in a `python` project now works with pytest-xdist: listed tests are
  skipped in the workers, and the time report has every collected test once. No ravdo.toml key
  changed.
- Workers: waves no longer need Herdr. A new bundled launcher, `headless`, runs each worker as a
  background process (`claude -p` or `codex exec`) with the same worktree, permissions and sandbox.
  With `sandbox = "off"` it warns that a Claude worker is not contained and loads the worktree's
  settings and hooks without a folder-trust question.
  New commands `worker read <ID>` and `worker send <ID> "<message>"` show a worker's progress and
  give it a correction, with either launcher. `worker resume`, `finish` and `close` now work through
  launcher verbs, so a custom launcher can list `resume`, `send`, `stop` and `close`
  (`worker-launchers.md`). `worker conformance` exercises each optional verb a launcher lists and
  says which it skipped. **Changed defaults:** without `worker.launcher`, ravdo uses Herdr when it
  is installed and `headless` otherwise; without `worker.monitor`, the monitor follows the launcher.
  A project that names either keeps it. **A custom launcher without `stop`:** `worker finish` and
  `close` now refuse at once when `worker.monitor` is not set, and otherwise remove the worktree
  only when that monitor says the worker is gone.
- Presets: in a `node` project whose `format` or `format:check` script is just prettier over `.`
  (such as `prettier --write .`), `.ravdo/ravdo format` and `format_check` now leave out ravdo's
  files by appending patterns to the script; your `.prettierignore` is not touched. Running the
  script directly still reads them. No ravdo.toml key changed.
- Presets: the Godot preset can split its test run: `godot-tool test --shards` runs the suite files
  in `RAVDO_JOBS` parallel Godot processes. A shard that crashes or reports no tests fails the run.
  Off by default: add `--shards` to `test` under `[commands]` (`presets.md`, "Godot test shards").
  No ravdo.toml key changed.
- Board: the default Backlog.md version is now 2.0.5 (was 1.53.0). **Its first board command upgrades
  your board's files**, even `backlog task list`: commit your work, run
  `.ravdo/ravdo backlog task list`, review the diff and commit it. Finished tasks in
  `backlog/archive/tasks` move to `backlog/completed`, and old `project` values become labels.
  Stricter edits: Done needs every acceptance criterion ticked (or `--force`), an empty value no
  longer clears a list (use `--clear-assignees` and the like), and replacing another assignee needs
  the `--take-over` value it prints. Backlog.md no longer has an MCP server. The browser board now
  shows a setup wizard when it is opened through another host name (a proxy, a tunnel): open it
  as `localhost`. To stay on the old
  version, set `backlog_version = "1.53.0"` under `[board]`. Changed default: `board.backlog_version`.
- Spelling: two optional ravdo.toml keys, `spelling.words` (British word = American word, added
  to the bundled list) and `spelling.exclude` (path globs the lint skips). The bundled list now
  includes grey and artefact with their common forms, so **an existing `en-US` project may see new  <!-- spelling-ok -->
  findings**; mark a proper name `spelling-ok` or exclude the file (`checks.md`).
- Docs budgets: `docs-budget --baseline` records the CIRs and task descriptions that are already
  over budget in `.ravdo-docs-budget.json`, which the project commits; each passes until it grows,
  and new ones still have to fit. `docs-budget` now exits 2 on an unknown argument instead of
  ignoring it (`checks.md`). No ravdo.toml key changed.
- Records: a CIR is now written only when the work departed from its task or a decision, taught
  something surprising, accepted a risk or unverified result, or was a migration, release or
  incident (`records.md`); otherwise the task's Final Summary holds it. A handoff's `## CIR draft`
  says `Not needed.` or `Needed: <reason>` plus the draft, and `records new cir --from-handoff`
  refuses `Not needed`. Existing CIRs stay. **Existing projects:** if `definition_of_done` in your
  `backlog/config.yml` asks for a CIR, edit it yourself. No ravdo.toml key changed.
- Docs: `delegation.md` no longer says that a Codex worker can commit; the coordinator commits its
  changes. The guide in ravdo's repository says how to replace existing workflow tooling. No
  ravdo.toml key changed.
- Presets: in an rspec Rails app the `rails` preset's `test` now leaves out `spec/system`, so the
  fast check does not run system specs; `test --full` and `check --full` run everything. **A project
  whose ravdo.toml has no `commands.test_full` must add it on upgrade**, or its system specs no
  longer run at all: `test_full = "sh .ravdo/presets/rails/rails-tool test-full"`. `doctor` warns
  while the key is missing. No ravdo.toml key changed.
- Presets: without a lockfile, `node` `setup` now runs `pnpm`, `yarn` or `bun install` when
  `package.json` `packageManager` names that tool, instead of `npm install`, and fails when the
  tool is not on PATH. A missing or other value stays npm, and a lockfile still outranks the field.
  No ravdo.toml key changed; existing projects calling `node-tool setup` get this on upgrade.
- Telemetry: `telemetry harvest` tags each attempt `worker` or `planner` (a session in the main
  checkout), and `telemetry report` now shows workers only unless `--role planner|all` is given.
  New `--since YYYY-MM-DD`; a `quota` section shows the peak plan quota used per window where the
  provider logs it (Codex). `report` now refuses an unknown option or value with exit 2 instead of
  ignoring it (`telemetry-store.md`). No ravdo.toml key changed.
- Workers: on Linux, `worker launch` now runs a Claude worker in the OS sandbox (bubblewrap). It
  writes only in its worktree, has no network after `setup`, cannot move a git ref or change git's
  config and hooks, and cannot read common credential folders. **Launch refuses when the sandbox
  cannot run**: install `bubblewrap` and `socat`, or opt out with `[worker] sandbox = "off"` (macOS
  needs that). The worker commits on a detached HEAD, and `worker finish`, `close` and `refresh`
  move its branch, so run `worker refresh <ID>` before merging by hand. `doctor` runs a bubblewrap
  probe. Workers already running are not affected. A custom launcher must run the new `prepare`
  command of the launch request, and `worker conformance` checks it. See `worker-sandbox.md`. New
  optional ravdo.toml keys: `worker.sandbox`, `worker.sandbox_write`.
- Presets: the `python` preset's `test` now keeps the `[check.time_budget]` contract, with pytest
  or unittest, with uv or without, and no new dependency: `check` warns on a slow test and skips a
  listed one. A project whose `test` command is `python-tool test` gets this on upgrade. No
  ravdo.toml key changed.
- Records: the generated index now names its guide as `.ravdo/docs/process/records.md`, which
  exists in installed projects. The header changed, so an existing project's index is stale after
  upgrade: run `.ravdo/ravdo records sync` and commit it. No ravdo.toml key changed.
- Install: `init` on a folder whose `.ravdo/` has no `.ravdo/ravdo` and no `ravdo.toml` no longer
  says ravdo is installed; it refuses, deletes nothing and asks you to move or remove the folder.
  When `init` skips the kickoff task, its closing message no longer says to run the kickoff.
  No ravdo.toml key changed.
- Workers: a Codex worker with a finished handoff and uncommitted changes now counts as done.
  `worker watch` says `DONE, awaiting your commit` and returns 0 (notifier event `dirty`), and
  `worker finish` refuses before merging, naming the diff to read and the commit step. A Claude
  worker's dirty worktree behaves as before. No ravdo.toml key changed.
- Check: on macOS, and wherever there is no `/proc`, canceling or timing out a check now also kills a
  job's children that started their own session, and `check conformance` now fails a runner that
  leaves a timed-out job's child alive. Both list processes with `ps`. No ravdo.toml key changed.
- Presets: the `go`, `godot`, `node`, `python` and `rust` presets now set `format_check`, so `check`
  in a new project stops on unformatted files before `test`; `rails` already does through `lint`.
  The `python` and `node` helpers leave ravdo's own files out of `ruff format` and of the prettier
  run without a script, in `format` too. Upgrade adds no key to an existing project (`presets.md`,
  "Format check"). ravdo.toml key set by presets: `commands.format_check`.
- Board: `ready`, `check`, `tasks` and `resume` now print advisory board warnings as one line with
  their number, and the new `ready --warnings` lists each one. Board problems that fail `ready`
  still print in full. No ravdo.toml key changed.

## 0.3.1

- Doctor: when `npx` is on `PATH` but does not run, as with an asdf shim and no Node.js version set,
  `doctor` now says so with the reason instead of `ok`. Like a missing `npx`, it does not fail
  doctor. No ravdo.toml key changed.
- Process docs: `wave.md` no longer says to claim a task before `worker launch`, which claims it
  itself. No ravdo.toml key changed.

## 0.3.0
The first release meant for public use. The main changes since 0.2.0:

- Check: format and lint run before the tests, concurrent checks share the machine's CPUs, and
  optional time limits cover single tests (`check.time_budget`) and the whole suite
  (`check.suite_limit`).
- Presets: a new `rails` preset; the `godot` preset was run against Godot 4.7.2; `setup` in the
  `python`, `node` and `rust` presets honors lockfiles.
- Security: `SECURITY.md` says what is and is not a boundary. The permission rules for workers are a
  convenience, not a sandbox; `worker approve` is much stricter about what it allows by itself.
- Install and upgrade: a failed or interrupted run cleans up or names the command that restores the
  project, and the changelog merges without conflicts between parallel branches.
- Boards: a bundled `sqlite` backend.

Every change:

- Check: `check` now runs format and lint first and starts `test` and the other jobs only when both
  pass. It runs a new optional `[commands] format_check` (a command that fails on unformatted files;
  `check` never runs `format`, which rewrites them). A runner executable may now be called twice in
  one check. New ravdo.toml key: `commands.format_check`.
- Check: concurrent checks on one machine split its CPUs: while two or more run their tests, each
  gets `RAVDO_JOBS` set to its part (`checks.md`, "Sharing CPUs"). No ravdo.toml key.
- Check: optional `[check.suite_limit]` (off by default) caps the seconds of the whole `test` job,
  `fast` and `full`. A run over its limit fails only when it was uncontended (`checks.md`, "Suite
  time limits"). New ravdo.toml key: `check.suite_limit`.
- Presets: Python `setup` now installs `requirements-dev.txt` in a virtual environment without
  pip (such as one from `uv venv`) with `uv pip install`, and makes a src-layout project's `src/`
  importable after installing that file. No ravdo.toml key changed.
- Check: optional `[check.time_budget]` (off by default) caps each fast-tier test. `fast` is the
  limit in seconds: one overrun warns, the same test over it on the next fast run fails, and `hard`
  fails at once. `exceptions` names a TOML file of full-only tests, each with a one-line reason; an
  unknown test or a missing reason fails. `check --no-time-budgets` skips the limits. The `test`
  command must write the test times and honor the skip list (`checks.md`, "Per-test time
  budgets"); no preset does yet. New ravdo.toml key: `check.time_budget`.
- Board: `ravdo board conformance` now copies the project's `.tool-versions` into its scratch
  project, so the bundled `backlog-md` backend finds Node under asdf. No ravdo.toml key changed.
- Presets: the Godot preset's `godot-tool setup` now says to credit GdUnit4, and the preset docs
  name the author, license and source of GdUnit4 and gdtoolkit. No ravdo.toml key changed.
- Telemetry: `telemetry harvest` now imports the check and test timings recorded in the main
  checkout and in task worktrees, once per record, so `check_s` counts worker runs. New
  environment variable `RAVDO_TELEMETRY_DIR` redirects the bundled `jsonl` project store
  (`telemetry-store.md`). No ravdo.toml key changed.
- Security: `SECURITY.md` states the threat model, what is and is not a boundary until the OS
  sandbox lands, and private vulnerability reporting. The shipped Codex worker rules now hold only
  `forbidden` rules (push, remote, fetch, pull, clone, config, `gh`, and `git add`, `commit`,
  `rebase`, `merge`) and allow or prompt for nothing, so `.ravdo/ravdo` and git hooks no longer run
  outside the Codex sandbox. A Codex worker leaves its changes uncommitted; the coordinator reads
  the diff and commits (`delegation.md`, "Outside diffs", which also gates pushing contributed
  work on a human yes). `git push 2>&1` and `changelog accept 2>&1` under Codex run in the sandbox
  by design (RV-330). Already launched Codex workers keep their old rules. No ravdo.toml key
  changed.
- Process: `followups` now refuses a Follow-ups bullet without `why: user` or `why: security`,
  also in a handoff written before this change. The managed AGENTS.md block, worker contract,
  integration playbook and handoff template say that an edge case is a line under
  `## Known limitations` in the owning doc, and a task only for real user impact or the security
  boundary. No ravdo.toml key changed.
- Presets: the Godot preset's `smoke` now also exits 1 when a scene or script fails to load without
  a `SCRIPT ERROR:` line (a missing script or child scene, also through a `load()` that runs during
  smoke), which Godot itself reports with exit 0. No ravdo.toml key changed.
- Workers: `worker approve` now allows an allowed command whose comment leaves a quote open
  (`git status # don't`), and denies one that a deny rule matches (`git push # don't`), which it
  escalated before. A line with a `!` still escalates (`worker-approvals.md`). No ravdo.toml key
  changed.
- Presets: Python `setup` for a src-layout project with only `pyproject.toml` now makes `src/`
  importable in the active virtual environment (a `.pth` file; the project is not built), and
  installs its runtime dependencies even without dev dependencies. No ravdo.toml key changed.
- Workers: `worker-approvals.md` records an accepted risk: no Codex rule can see a command
  inside a `>&` target, or apply a `git` or `gh` rule to any script with a redirect, so only the
  `workspace-write` sandbox guards such a line. The rules are unchanged. No ravdo.toml key
  changed.
- Workers: `worker approve` now escalates a long option or a word with no dash that holds a path
  outside the worktree after punctuation (`--p=a,/etc/x`, `@/etc/x`, a URL), under any allow
  rule; `worker-approvals.md` says which commands and words are not affected. No ravdo.toml key
  changed.
- Presets: Python `setup` also installs legacy `[tool.uv] dev-dependencies` in a project
  with only `pyproject.toml`, alongside the runtime dependencies, `dev` extra and `dev` group.
  No ravdo.toml key changed.
- Workers: the shipped Claude worker settings now also prompt for `git status -v` and
  `--verbose`, and for short git letters after two flag letters (`git add -nvf x`,
  `git status -sbv`). `git commit` prompts for any cluster that starts with two flag letters
  (`-aie`), which includes the harmless `git commit -qam x` and `-asm x`; `-am x` and
  `git status -sb` do not prompt. No ravdo.toml key changed.
- Workers: `worker approve` now reads the message of `git commit --message /x` and
  `--message=/x` as text, not as a path outside the worktree, and a message after
  `--allow-empty-message`, `--no-status` and other long options that take no value
  (`worker-approvals.md` lists them) too. `--file /x` and `--author -m /x` are judged as before.
  No ravdo.toml key changed.
- Presets: Python `setup` for a project with only `pyproject.toml` now works in a virtual
  environment without pip, such as one made by `uv venv`: it installs with `uv pip install`,
  which reads uv's settings, not pip's (`pip.conf`, `PIP_*`). No ravdo.toml key changed.
- Workers: `worker-approvals.md` now says when text in a later command makes the shipped Claude
  `ask` rules for git prompt. The rules are unchanged. No ravdo.toml key changed.
- Workers: `worker approve` now denies, instead of escalating, a command with `$(` or a
  backtick that runs a denied command or names a path outside the worktree, in a substitution or
  beside it (`cat a $(git push)`, `git push origin $(date)`), so `--once` is refused for it. A
  substitution that bash does not run (single quotes, backslash, comment) is not read, and a
  command with a heredoc still escalates. No ravdo.toml key changed.
- Workers: the shipped Codex rules now prompt before `git commit --no-verify` and `git commit -n`
  when the hook-skipping option comes first. Later options, abbreviated long options and short
  flag clusters can still run unprompted; `worker-approvals.md` documents these limits. No
  ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a line that is allowed only with
  the words of a bash comment: with an allow rule `python3 *`, `python3 #x` runs `python3` alone.
  A line that is also allowed without its comment (`git status # check`) stays allowed. No
  ravdo.toml key changed.
- Install and upgrade: a Ctrl-C, SIGTERM or SIGHUP that arrives while ravdo is still starting a
  `git` now stops that `git` too, so it can remove its lock files; before, it was left running.
  No ravdo.toml key changed.
- Presets: init and upgrade add `/.godot/` to the managed `.gitignore` block for projects with
  the recorded `godot` preset, keeping generated import caches out of Git status even when
  the project starts without a `.gitignore`. No ravdo.toml key changed.
- Workers: the shipped Claude worker settings now prompt before exactly `git commit`, `git commit
  -a` and `git commit --all`, which open the editor. Other no-message forms (`git commit -q`) and
  the Codex rules still allow them; `worker-approvals.md` says why. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a path outside the worktree that
  follows punctuation in a short option, under any allow rule (`-Wl,/etc/x`, `-Wl,-L../x`):
  a value may start after any punctuation except `.`, `/` and `~`, also behind the letters of an
  option there. Some harmless words now escalate
  too (`git diff -B50%/70%`). No ravdo.toml key changed.
- Workers: the shipped Claude worker settings now also prompt for the short letters of
  `git add` (`-f`, `-e`, `-i`, `-p`) and `git commit` (`-e`, `-c`, `-t`, `-p`, `-S`, `-v`, `-n`),
  alone or after one flag letter (`git commit -ae -m x`, `git commit -n -m x`); `git add
  src/a-f.py` does not prompt. Clusters with two or more leading flag letters and `git status -v`
  stay unlisted. No `>&` rule is needed (Claude Code holds it). No ravdo.toml key changed.
- Presets: the Godot preset's `smoke` now exits 1 when Godot prints a `SCRIPT ERROR:` line (a parse
  error in the main scene's script), which Godot itself reports with exit 0; Godot's own nonzero
  exit code still passes through. Its output now prints after the run, not live. No ravdo.toml key changed.
- Workers: `worker approve` now allows, instead of denying, a `git commit` message in the word after
  `-m` that starts with `/`, `~` or holds `..` (`git commit -m "/api returns 404"`, `-am /x`). Only
  options known to take no value may come before the `-m`, so `git commit -F /etc/x`,
  `-F -m /x` and `--author -m /x` still deny. `--message /x` is unchanged. No ravdo.toml key changed.
- Docs: `worker-approvals.md` records a live probe of a quoted `>&` target (`git log >&'$''(echo ran)'`):
  the shipped Claude settings hold it, the shipped Codex rules let it run unprompted in a
  `workspace-write` sandbox. No behavior or ravdo.toml key changed.
- Presets: the `godot` preset now sets `[privacy] skip_prefixes = ["addons/gdUnit4/"]`, so a
  vendored GdUnit4 no longer fails the privacy scan on a new Godot project. An existing Godot
  project adds that entry itself; upgrade rewrites no `ravdo.toml`. Changed key: `privacy.skip_prefixes`.
- Workers: `worker approve` now escalates, instead of allowing, a `git commit` that can open the
  editor: one with no message (`-m`, `-F`, `-C`, `--message`, `--file`, `--reuse-message`,
  `--fixup`) and no `--no-edit`, dry run or help, such as `git commit` or `git commit -a`. The
  shipped worker settings are unchanged, so such a line may still run unprompted. No line is newly
  denied. No ravdo.toml key changed.
- Workers: `worker approve` now allows, instead of escalating, a `git commit` message attached to
  `-m` that holds a `/` (`git commit -madd/remove`, `-am/x`). Only flags without a value may come
  before the `m`; `git commit -F/etc/x` still escalates. No line is newly denied. No ravdo.toml key
  changed.
- Check: a tagged release heading changed to `##<version>` without its space now fails and names
  the line even without an acceptance-record entry. No ravdo.toml key changed.
- Presets: in the `python` preset, `setup` in a project with neither `uv.lock` nor
  `requirements-dev.txt` now installs the `dev` extra and `dev` dependency group of
  `pyproject.toml`, with the runtime dependencies, into the active virtual environment (pip
  refuses outside one). The project itself is not installed. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, `git commit --no-verify` and `-n`
  (also abbreviated or in a cluster, such as `-an`), which skip the `pre-commit` and `commit-msg`
  hooks. The shipped Claude worker settings now prompt for `--no-verify`; the short `-n` and the
  Codex rules still do not prompt. No line is newly denied. No ravdo.toml key changed.
- Check: when a section has no line its tag lacks but `.ravdo-changelog.json` still has an entry
  for it, `changelog accept` now names that entry to delete. It still writes nothing. No
  ravdo.toml key changed.
- Workers: `worker approve` now escalates a line it would otherwise allow when it quotes or escapes
  part of a `>&` target (`cat a >&'$''(cmd)'`): bash expands that word a second time, so it could run
  a command or write outside the worktree. No line is newly allowed or denied. No ravdo.toml key
  changed.
- Presets: in the `godot` preset, `lint` and `format` use `gdlint` and `gdformat` from PATH, else run
  them through `uvx` with `gdtoolkit==4.5.0` (override: the `GDTOOLKIT_SPEC` environment variable),
  else fail with one line naming the install command. `test` without the GdUnit4 addon now fails with
  one line before Godot runs, and `doctor` reports it. New, run only by hand:
  `sh .ravdo/presets/godot/godot-tool setup` downloads GdUnit4 6.2.3 into `addons/` and never
  overwrites an existing one. No ravdo.toml key changed.
- Check: `changelog accept` refuses when a tagged release heading is hidden in a code fence or
  HTML comment, names the hidden heading, and leaves the acceptance record unchanged. Repair the
  heading before accepting the section above it. No ravdo.toml key changed.
- Workers: `worker approve` now escalates a line it would otherwise allow when an output redirect
  target is a glob (`cat notes.txt >*`, `>^x`): zsh writes to every file that matches. Input
  redirects are unaffected, and no line is newly allowed or denied. No ravdo.toml key changed.
- Presets: the `godot` preset was run against Godot 4.7.2, GdUnit4 6.2.3 and gdtoolkit 4.5.0. `test`,
  `smoke`, `shot` and `run` now import the project first every time, not only when `.godot/` is
  missing, so a new `class_name` script no longer breaks them (`test` failed, and `smoke` exited 0
  with the script error). `test` now passes on GdUnit4's exit 101 (warnings only, such as orphan nodes) and
  says so on stderr. The import writes `reports/.gdignore` so Godot leaves reports and frames out.
- Workers: `worker launch` names a startup update prompt (Codex) as an update prompt, not a
  possible folder-trust prompt; it sends no keys and leaves that pane open. The new
  `worker resume <N> <kind> <model> <effort> "<refs>" "<notes>"` sends the rendered contract to
  the agent already running in the retained worktree and claims the task (Herdr launcher only).
  No ravdo.toml key changed.
- Workers: documented that the grep options `worker approve` reads behave the same under the ugrep that a Claude Code shell runs as `grep`; a test probes them when ugrep is installed. No behavior or ravdo.toml key changed.
- Presets: `test`, `lint`, `format`, `run` and `shot` in the `python` preset, and `test` and `lint` in
  the `rust` preset, now cover a uv or Cargo workspace member whose lockfile is at the workspace
  root: they run locked, so a stale lockfile fails them and stays unchanged. A member whose root has
  no lockfile runs as before. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`): a failed migration, file write or rejected commit before the
  upgrade commit now prints the same restore command as an interrupted upgrade. It works from
  any directory and removes the start marker; the ignored local price override keeps its earlier
  contents. No ravdo.toml key changed.
- Workers: `worker approve` now denies, instead of escalating, a line that sets one of the names it
  escalates at once (`GIT_DIR`, `PATH`, `LD_*`, `HOME`, ...) when a deny rule or the outside-the-
  worktree rule also matches it (`GIT_DIR=x git push`), so `--once` is refused for it; before, the
  name hid the deny. A line without such a match still escalates. No line becomes allowed. No
  ravdo.toml key changed.
- Presets: `format` and `shot` in the `python` preset (with `uv.lock` and uv) now run `uv run
  --locked`, like `test`, `lint` and `run`, so a stale `uv.lock` fails them and stays byte for byte
  unchanged; before, uv rewrote it. Run `uv lock` and commit it. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`) and `doctor`: after an upgrade that stopped with no visible
  output (closed terminal, SIGKILL), the next `upgrade` or `doctor` prints the command that
  restores the tree, not only "commit or stash". The upgrade notes its start commit in the git
  directory (`ravdo-upgrade-started`); the restore command removes it. No ravdo.toml key changed.
- Presets: `test`, `lint`, `format`, `run` and `shot` in the `python` preset now say on stderr that
  `uv.lock` was not used when there is one but uv is not on PATH; before, they ran the tool
  without a note. What they run and their exit status are unchanged. No ravdo.toml key changed.
- Workers: the shipped Claude worker settings now prompt for the git options that `worker approve`
  escalates, instead of allowing them: `git commit -m x --amend` (and `--edit`, `--gpg-sign`,
  `--verbose` and the other long options, also their short prefixes), `git add --force|--edit|
  --interactive|--patch`, and `--output`, `--ext-diff` and `--textconv` of `git diff|log|show`,
  through `ask` rules, which beat the `allow` rules for these commands. Short letters and clusters
  (`-e`, `-ae`, `-f`) are not matched, so they still run unprompted. New workers get the file at
  `worker launch`; a running one keeps its old settings. No ravdo.toml key changed.
- `init` and `upgrade` (also `--sync-agents`): with claude enabled, a `CLAUDE.md` that is the
  same file as `AGENTS.md` (a symlink in either direction or a hard link) now keeps the AGENTS.md
  ravdo block and the link. Before, the Claude block replaced the agents block through the link.
  A previously replaced block is repaired on the next release upgrade or `upgrade --sync-agents`.
  No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a line that sets any variable but
  `RAVDO_JOBS` (digits or empty) or `UV_CACHE_DIR` (after `env` without a glob), with or without
  `env`: others can make an allowed command run a program (`VISUAL=./x git commit`, `XDG_CONFIG_HOME=cfg git diff`,
  `RAVDO_ROOT=other .ravdo/ravdo test`). Harmless ones (`LC_ALL=C grep x f`) now need `--once`.
  It also escalates a quoted or escaped assignment without `env` (`'RAVDO_JOBS=1' ls`), which the
  shell runs as a command. This also applies under configured allow rules. No new deny. No
  ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a `$` form that zsh expands or
  drops and bash keeps as text: `$=`, `$^`, `$~`, `$+` and `$` before a character outside ASCII,
  unquoted or inside double quotes, in any word (`cat $=HOME/x`, `sed -n p $=''-i notes.txt`,
  `git commit $=''--amend`, `sed -n "$=" notes.txt`). To pass the text as it is, use single quotes
  or `\$`. This also applies under configured allow rules. No new deny. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a typed git option that writes a
  file, rewrites history or runs a program: `git add -f` (also `-e`, `-i`, `-p`),
  `git commit --amend` (also the editor, interactive, `-S` and `--trailer` options), and on
  `git diff`, `log` and `show` `--output`, `--ext-diff`, `--textconv`, `--submodule=diff`, options
  that run gpg, a merge driver or an alternate refs command, and, on `log` and `show`, `%G`
  formats; and `-v`/`--verbose` of `git status` and `git commit`, which can run a text conversion
  program. Abbreviations (`--amen`) and clusters (`-fv`) count, as does an unknown short letter of
  `add`, `commit` or `status`. Configuration and hooks are not judged. This also applies under
  configured allow rules. No new deny. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a line that zsh can turn into an
  option or an outside path through a glob: with `extendedglob`, `^` (`sed -n p ^x`,
  `git log ^main`), `#` after a first character (`a#-*`), and `~` that leaves only the text before
  it (`cat ../x~/../name*`); also without that option, a glob after `$^`, `$=` or `$~`
  (`$=''*`). `HEAD~1`, `HEAD^` and `grep ^foo file` stay allowed; quote other such words
  (`'^main'`). This also applies under configured allow rules. No new deny. No ravdo.toml key
  changed.
- `check` has a new `acceptance record` step, present when `.ravdo-changelog.json` exists: it
  fails on an entry that accepts a correction in a path that is no file in the project, for example
  after the file was deleted or moved, and names the path and versions: restore the file, or delete
  the entry if the removal was meant. It also fails on a record it cannot use. It runs with
  `[check] changelog_guard = false` and `[project] changelog = ""` too. A project that has such an
  entry or record fails `check` after upgrading. No ravdo.toml key changed.
- `docs-budget` (also in `check`): in a project whose agents do not include claude, a non-UTF-8
  `CLAUDE.md` without a ravdo begin marker is now skipped instead of failing. A readable
  `CLAUDE.md` still counts, and other unreadable documents still fail. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a path attached to a short option
  that can be outside the worktree: `grep -f/etc/passwd`, `git commit -F../x`, also in a cluster
  (`grep -rf/x`). It does not judge which options take a value, so a `/` after letters or digits
  counts too: `grep -fsub/patterns` and `git commit -madd/remove` escalate; give a relative value
  as a separate word. `sed -e` scripts and `grep -e` patterns read as patterns are unaffected.
  This also applies under configured allow rules. No new deny. No ravdo.toml key changed.
- The changelog guard now fails when `.ravdo-changelog.json` has an entry for a version without a
  `## <version>` section in that changelog, for example after an accepted section was deleted, and
  names the entry: restore the section, or delete the entry if the removal was meant. A line that
  names the version as a hidden or malformed heading is reported instead, without that advice. No
  tag is needed; the step stays silent about these while the headings fail. A project that has
  such an entry fails `check` after upgrading. No ravdo.toml key changed.
- Workers: `worker finish` now stops before merging when the branch changes
  `.ravdo-changelog.json` since its merge base, and names the file and the diff command. After
  reading the diff, rerun with the new `--changelog-reviewed` flag, which counts for that run
  only. A change on the main branch alone does not stop it. `worker close` and branches already
  merged are not checked. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`): an upgrade ended by Ctrl-C, SIGTERM or SIGHUP before its
  commit now prints the command that restores the tree (tracked files are not restored
  automatically) and keeps the local price override; after the commit it keeps the commit and
  names the index repair. It exits 128 plus the signal number (a closed terminal can give 120). This report
  comes from the release being installed. The installed side now waits for that release instead
  of killing it on Ctrl-C, and passes SIGTERM and SIGHUP on to it, from the first upgrade run by
  an install that holds this change. No ravdo.toml key changed.
- Workers: shipped Codex rules now prompt before `.ravdo/ravdo changelog` and
  `./.ravdo/ravdo changelog`, including `accept` with or without `--file`, overriding the
  broad ravdo allow rule. The rules apply to newly launched workers after upgrade;
  existing workers keep their copied rules. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`): when updating the git index fails after the commit, upgrade
  now names the command that repairs the index for the committed paths and keeps other staged
  changes. The commit stays, and the original error is still reported if the repair command
  cannot be named. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`): in a project whose agents do not include claude, a
  `CLAUDE.md` that is the same file as `AGENTS.md` (a symlink in either direction, or a hard link)
  is no longer treated as having a block to remove, so `AGENTS.md` keeps its ravdo block and the
  link stays. Before, upgrade removed that block. A block already lost this way comes back on the
  next release upgrade or `upgrade --sync-agents`. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a word in which zsh may replace
  `=name` with a command's path: an unquoted `=` first in a word (`git diff --output =ls`), also
  after empty quotes (`""=ls`) or after `$^`, `$=` or `$~` (`$^''=ls`), or after an `=` or,
  following one, a `:` (`A==ls`, `--output=x:=ls`; in arguments zsh does this with
  `magicequalsubst`). So `grep a==b file` escalates too; quote it. This also applies under
  configured allow rules. No new deny. No ravdo.toml key changed.
- `upgrade` (also `--sync-agents`): in a project whose agents do not include claude, a
  `CLAUDE.md` without a ravdo begin marker is no longer refused for not being UTF-8; upgrade leaves
  its bytes as they are. A non-UTF-8 one that holds the marker, and a directory or unreadable file
  there, are still refused before anything is written. No ravdo.toml key changed.
- `init` (also `init --self`) and `upgrade`: a directory or unreadable file at a text block path
  (`AGENTS.md`, `CLAUDE.md`, `.gitignore`) is now named and refused before anything is written,
  with instructions to make the path a readable file. Before, it could raise a traceback after
  writes had started. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a line with an unquoted redirect
  that dash, zsh or busybox sh reads differently from bash: `&>` and `&>>` (under dash
  `ls &>o curl` runs `curl`), a descriptor of two or more digits (`grep 12>o file`), `>!`, text
  right after `>&-` or `<&-`, `<->` or `<1-9>`, a target starting with `=`, and `{v} >out` (zsh
  drops `{v}` although a blank follows it). This also applies under configured allow rules. Write
  `>out 2>&1` for `&>out`. No new deny. No ravdo.toml key changed.
- Doctor: configured commands and extra checks with a bare assignment prefix now probe the
  tool after the assignments, so `UV_CACHE_DIR=.uv-cache uvx` reports a missing `uvx`.
  Quoted values and multiple assignments are supported. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, `ravdo changelog` commands,
  `changelog accept` with or without `--file` included, also under configured allow rules, and the
  shipped Claude worker settings list `.ravdo/ravdo changelog` and `./.ravdo/ravdo changelog`
  under `ask`, so Claude Code prompts before such a command although `.ravdo/ravdo` is allowed.
  The settings apply to workers launched after the upgrade. No
  new deny. No ravdo.toml key changed.
- `init`: when it fails or is stopped after its install commit, before the git index is updated, it
  now names the command that updates the index for the install's files and leaves other staged
  changes alone. The command reads a path list that init saves as `ravdo-install-paths` in the git
  directory. If git named an `index.lock`, remove it first as git says. No ravdo.toml key changed.
- Check: `ravdo changelog accept <version> --file <path>` accepts a reviewed correction in a file
  that a job running `changelog_check.py <path>` guards besides `[project] changelog`; before, only
  the project changelog could be accepted. The path is relative to the project root. Run as a
  script, the guard now prints the command with `--file`, and for a file outside the directory it
  runs in it prints no accept command. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a glob that can become an option of
  the command: `sed -n p *` (a file named `-e1e id` runs `id`), `wc *`, `git add *`, and, before a
  `/`, `grep x */x` or `git diff --output=*/x` (a folder named `--file=..` or `--output=..` reads
  or writes outside the worktree). `cat`, `head`, `ls`, `pwd`, `tail` and a `grep` glob without a
  `/` are unaffected, as is a word with a literal start (`./*`, `src/*.py`). This also applies
  under configured allow rules. No new deny. No ravdo.toml key changed.
- Check: the `changelog` step now fails when `.ravdo-changelog.json` still has an entry for a
  released section with no line that its tag lacks, for example after the released text came back;
  before, it passed, and the old correction could return unnoticed. Delete that version's entry and
  commit the file. A project that already has such an entry fails until then. No ravdo.toml key
  changed.
- Check: the `changelog` step now fails when a tagged release heading is hidden in a code fence or
  HTML comment, as two stray markers around it do; before, that section was not compared with its
  tag and nothing said so. It fails when no `## <version>` line of the version is outside a block
  and the changelog in its tag has one. Remove the stray marker, or give an example a version with
  no tag. No ravdo.toml key changed.
- Workers: `worker approve` now escalates, instead of allowing, a `sed` command unless its options
  and script are ones the policy trusts, so `sed -n '1e git push' notes.txt`, `w out`, `r ../x`
  and `-i` are no longer answered yes. Trusted scripts use only `p P l = d n N q Q` after
  addresses; `s///` and `{...}` escalate even when harmless. This also applies under a configured
  allow rule such as `sed`. No new deny. No ravdo.toml key changed.
- `init`: SIGTERM and SIGHUP now end an install the way an error or Ctrl-C does: before the install
  commit, what it wrote is removed and it can run again. It prints `ravdo: init stopped by SIGTERM`
  (or `SIGHUP`) and exits with 128 plus the signal number (143, 129). Before, the process was killed
  and `.ravdo/` and `ravdo.toml` stayed, so a retry was refused. When the terminal itself is gone,
  the message cannot be printed and the exit status can differ. An ignored signal (`nohup`) stays
  ignored. An interrupted `git` started by `init` or `upgrade` now gets SIGTERM and up to 5 seconds
  to remove its lock files before it is killed. `init --self` is unchanged. No ravdo.toml key
  changed.
- Workers: `worker approve` also allows, instead of denying, a quoted `grep` pattern that looks
  like an outside glob beside a redirect (`grep "/etc/[x]" notes.txt > out.txt`). Redirect targets
  and file arguments are checked as before. Some lines with such a pattern now escalate instead of
  being denied, because another rule now judges them, for example beside a named redirect
  (`{v}>out`) or a glob that can become an option (`grep "/etc/[x]" notes.txt * > out.txt`). No
  ravdo.toml key changed.
- Doctor: configured commands and extra checks beginning with `env NAME=value ...` now probe
  the wrapped tool, so a missing `uvx` is reported for `env UV_CACHE_DIR=.uv-cache uvx`.
  Quoted assignment values and multiple assignments are supported. No ravdo.toml key changed.
- Workers: `worker approve` also allows, instead of escalating, a path component that starts with
  `..?`, which cannot match `..`, as in `ls ..?*` and `ls ..??`, in a word with no quoting.
  `cat ..*/x` still escalates, and no deny verdict changed. No ravdo.toml key changed.
- Check: a deliberate, reviewed correction of a released changelog section can be accepted. The new
  command `ravdo changelog accept <version>` records the section's hash in `.ravdo-changelog.json`
  in the project root (commit it). The `changelog` step passes the section while it matches and
  compares it with its tag again after any other change, so a later entry in it still fails; a
  record file it cannot use fails the step. A project plugin named `ravdo-changelog` is now
  shadowed by this built-in. No ravdo.toml key changed.
- Check: the changelog guard no longer reads a `## ` line inside a code fence or an HTML comment
  as a heading, so an example `## Unreleased` there passes, and such a line no longer ends a
  released section in the tag comparison (lines after it are now compared). The fence or comment
  must open at the start of a line and be closed; with one left open, every `## ` line counts as
  before. No ravdo.toml key changed.
- `worker approve`: a `grep` pattern that would be an outside path if read as a file now escalates,
  instead of being allowed, beside a glob that can become an option (`grep /etc/passwd *`,
  `grep -e* -e /etc/passwd notes.txt`): with a file named `-e`, grep reads that file. Harmless
  searches whose pattern looks like an outside path, such as `grep -rn /api/ *`, escalate too;
  `grep TODO *` and `grep -rn --include=*.py /api/ src` are unaffected, and no deny verdict changed.
  No ravdo.toml key changed.
- `init`: an install that fails after it starts writing (an error or Ctrl-C) removes `.ravdo/`,
  `ravdo.toml` and the other files it added, gives the block files their old bytes, and removes a
  git repository and directories it created, so it can run again. Before, a retry was refused. After
  a failed commit, files a commit hook wrote and a hook's edits to tracked files other than the
  block files stay. Once the install commit exists, it is kept. A step that cannot be undone is
  named. `init --self` is unchanged. No ravdo.toml key changed.
- Development: this repository's `check` runs the changelog guard once, as its `[check.extra]`
  `changelog` job; its own `ravdo.toml` sets `check.changelog_guard = false`. No consuming-project
  behavior changed.
- `init` (also `init --self`) and `upgrade`: a block file that is not UTF-8 (`AGENTS.md`,
  `CLAUDE.md` or `.gitignore`) is named before anything is written, and the command exits 1. Before,
  it stopped with a traceback after writing part of the tree. `init` reads `CLAUDE.md` only when the
  agents include claude; for `upgrade` in a project without claude see the `CLAUDE.md` entry above.
  No ravdo.toml key changed.
- Check: the new optional key `check.changelog_guard` (`changelog_guard = false` in `[check]`)
  removes the built-in `changelog` step while `.gitattributes` keeps `merge=union` on
  `[project] changelog`. The default keeps the step. A value that is not `true` or `false` also
  keeps it, with a warning. No default or migration changed.
- `worker approve`: a line with a possible named redirect (`{v}>out`, `{a[0]}<in`) now escalates
  instead of being allowed. bash does not pass `{v}` to the command, so
  `grep -e {v}>out -e /etc/passwd`, allowed before, reads that file. Harmless uses such as
  `ls {v}>out` escalate too; deny verdicts are unchanged. No ravdo.toml key changed.
- `init` and `upgrade`: writing the managed block in `AGENTS.md`, `CLAUDE.md` or `.gitignore` keeps
  the file's line endings. Before, adding or refreshing a block turned every CRLF line into LF.
  Bytes outside a refreshed block now stay as they are; the block takes the line ending of its begin
  line, and a newly appended block is CRLF when the file has any CRLF. When `upgrade` removes the
  `CLAUDE.md` block of a project without claude, bytes outside the removed block stay unchanged,
  including surrounding blank lines and a missing final newline.
  No ravdo.toml key changed.
- Development: this repository's `setup`, `format` and `lint` set `UV_CACHE_DIR` to the ignored
  `.uv-cache/` inside each worktree so sandboxed Codex workers can write uv's cache. Each new
  worktree downloads the pinned ruff on first use. Only this repository's `[commands]` values
  changed; no ravdo.toml key or consuming-project behavior changed.
- Privacy: the scan now reports a Linux home directory at the end of a line without a trailing
  slash; existing placeholder directories remain allowed. No ravdo.toml key changed.
- Presets: `setup` in the `python` and `rust` presets now covers a uv or Cargo workspace member
  whose lockfile is at the workspace root: it runs locked, so a stale lockfile fails and stays
  unchanged. Before, the Python one skipped it (or used `requirements-dev.txt` with pip) and the
  Rust one could rewrite it. `test`, `lint` and `run` in a member are unchanged. A Python member
  that also has `requirements-dev.txt` now gets `uv sync --locked` instead of pip. No ravdo.toml
  key changed.
- Check: the `changelog` step now compares each `## <version>` section of `[project] changelog`
  with the same section in the git tag `v<version>` or `<version>`, and fails on a non-blank line
  the tag does not have, so a slice entry that a merge put in a released section is reported. A
  reworded released line fails too, and no setting allows it; removed lines and the heading line
  may differ. Without such a tag the section is not compared (a note names the newest one), so tag
  a release before merging more entries, and fetch tags in CI. No ravdo.toml key changed.
- Presets: `test`, `lint` and `run` in the `python` preset (with `uv.lock` and uv) and `test` and
  `lint` in the `rust` preset (with `Cargo.lock`) now use the locked mode, so a stale lockfile
  fails the command and stays unchanged; before, it could be rewritten. After changing
  dependencies, update the lockfile (`uv lock`, or `cargo build`). `format` and `shot` in the
  `python` preset are unchanged. No ravdo.toml key changed; the `rust` preset's `[commands] lint`
  and `test` values did. Upgrade rewrites no `ravdo.toml`: a Python project calling `python-tool`
  gets the new behavior, a Rust one keeps plain `cargo test` and `cargo clippy` until it sets
  `sh .ravdo/presets/rust/rust-tool test` and
  `sh .ravdo/presets/rust/rust-tool lint --all-targets -- -D warnings`.
- Check: `check` now has a `changelog` step that guards the headings of `[project] changelog`
  (default `CHANGELOG.md`), the file that gets the union rule. It fails on a second
  `## Unreleased` heading, on one that is not the first `## ` section, and on a `## ` heading with
  no blank line above it, so a changelog that passed before may now fail. A missing file passes.
  `changelog = ""` turns off the step and also removes the union rule at the next `upgrade` that
  applies. No ravdo.toml key changed.
- Workers: `worker approve` no longer denies a quoted or escaped `grep` pattern glob only because
  the line also has a carriage return or a quoted or escaped `<`, `>`, `;`, `|` or `&`: it now
  allows `grep -e ";" -e "/home/[x]" notes.txt` and `grep -E '/etc/[x]|y' notes.txt`. Such a
  line still has the pattern checked as a path when it also holds an unquoted glob. So does any
  line with a shell expansion, or a redirect other than `2>&1` and `2>/dev/null`. No ravdo.toml
  key changed.
- Presets: `setup` in the `python` preset now says on stderr that `uv.lock` was not used when uv
  is not on PATH and it installs `requirements-dev.txt` with pip instead; before, it did so
  without a note. What it installs and its exit status are unchanged. No ravdo.toml key changed.
- Init: `init --changelog <path>` writes `[project] changelog` into the new `ravdo.toml` and puts
  the union rule for that path in the install commit; `""` writes no rule. A path outside the
  project, or not valid UTF-8, is refused before anything is written. Without the flag nothing
  changes. No new ravdo.toml key.
- Init: a character above U+FFFF, such as an emoji, in the changelog path or another answer no
  longer writes an invalid `ravdo.toml` and stops the install part-way. No ravdo.toml key changed.
- Workers: `worker approve` now allows, instead of escalating, the hidden-file globs that cannot
  match `..`: a path component that starts with `.??` or `.[!.]`, as in `ls .??*` and
  `ls .[!.]*`, in a word with no quoting. `cat .?/x` still escalates. No ravdo.toml key changed.
- Workers: `worker approve` on a Codex pane with an older block above the live prompt now shows
  and judges only the live prompt's `Reason:` line, or none when it has none; before, the older
  one was shown and could deny the live command. No ravdo.toml key changed.
- Workers: `worker approve --deny` on a prompt with no parsed command now tells the worker the
  coordinator declined an unrecognized prompt, not an empty command, and the `ESCALATE` line for a
  folder-trust prompt points to the worker's pane instead of suggesting `--deny`, which was always
  refused. No ravdo.toml key changed.
- Doctor: the `fix: .ravdo/ravdo setup` hint for a missing ruff Python module now appears only
  when a configured command runs ruff as a module (`-m ruff`), no longer for any command that names
  ruff, such as `uvx ruff@<version>` or a `ruff` program. The self-mode `ruff` info line is gone.
  ravdo's own repository now runs a pinned ruff through `uvx`; consuming projects do not need uv.
  No ravdo.toml key changed.
- CLI: `test --help` and `test -h` print test usage and exit successfully without starting the
  project's test command. No ravdo.toml key changed.
- Presets: `setup` in the `python` and `rust` presets now uses the locked mode when a lockfile
  exists, so a stale one fails the command and stays unchanged: `uv sync --locked` with `uv.lock`,
  and `cargo fetch --locked` with `Cargo.lock` through `rust-tool setup`. Without a lockfile Rust
  setup fetches as before. No ravdo.toml key changed; the `rust` preset's `[commands] setup` value
  did. Upgrade rewrites no `ravdo.toml`: a Python project calling `python-tool setup` gets the new
  behavior, a Rust one keeps plain `cargo fetch` until it sets
  `sh .ravdo/presets/rust/rust-tool setup`.
- Workers: `worker approve` now escalates, instead of allowing, a command with an unquoted glob
  that can match `..`, such as `cat .?/x`, `cat .[.]/x` or `ls .*`; a deny rule still denies. No
  ravdo.toml key changed.
- Privacy: every home path on a line is now checked, so an allowed placeholder one no longer hides
  a later one; a line that passed before may now be reported. No ravdo.toml key changed.
- Privacy: the scan no longer reports the `git@host` of an `ssh://` git URL with an owner/repo
  path as an email; another address on the same line is still reported. No ravdo.toml key changed.
- Merges: `init` and `upgrade` put a managed block at the top of `.gitattributes` that sets
  `merge=union` on the project's changelog, so parallel branches that each add an entry merge
  without a conflict. Existing rules are not changed; the block goes above them, so they win.
  New optional ravdo.toml key `[project] changelog` (default `CHANGELOG.md`; `""` opts out);
  no default key changed.
- Workers: `worker approve` now splits a command as bash does: a quoted or escaped operator is an
  ordinary word, a number is a redirect's descriptor only when it is unquoted and touches the
  redirect, a `-` after `>&` or `<&` ends that redirect, and a carriage return does not end a word.
  A `grep` file outside the worktree hidden that way is now denied, and a quoted operator no longer
  escalates or splits an allowed command. No ravdo.toml key changed.
- Boards: a bundled `sqlite` board backend (stdlib `sqlite3`, `board/board.sqlite3`) with a
  versioned schema, atomic creates and `board export <dir>` / `board import <dir>` to and from the
  flat-files layout. Pick it with `ravdo init --board-backend sqlite` or `[board] backend =
  "sqlite"`. No ravdo.toml key changed.
- Records: `records new cir --from-handoff` drops a leading `# ` heading from the draft, so the
  record has only its `# CIR-NNNN: Title` heading. No ravdo.toml key changed.
- Workers: `worker approve` no longer takes an old Codex `$ <command>` line further up the pane as
  the command of a later prompt: only blank lines may separate it from the options. A Codex command
  shown on several lines is no longer judged by its first line; the prompt escalates, even when a
  deny rule would match, and only `--deny` answers it. No ravdo.toml key changed.
- Workers: `worker approve --once` and `--always` are now refused on a prompt with no parsed
  command, such as an unrecognized prompt, so nothing unjudged is answered yes; `--deny` still
  answers it. No ravdo.toml key changed.
- Presets: in a minitest app the `rails` preset's `test --full` and `check --full` now run
  `rails test:all`, which includes system tests and so needs their browser; `test` and the fast
  `check` still leave them out. rspec apps run `rspec` for both. No ravdo.toml key changed; the
  `rails` preset now sets `[commands] test_full`. Upgrade rewrites no `ravdo.toml`: an existing
  Rails project adds `test_full = "sh .ravdo/presets/rails/rails-tool test-full"` itself.
- Follow-ups: `followups` checks Backlog.md's configured type list before filing anything,
  accepting custom types and refusing unconfigured ones. Other board backends can advertise
  the optional `types` verb; those without it retain the six default types. No ravdo.toml key changed.
- Privacy scan: an SSH git remote (user `git`, a host, a colon, then `owner/repo` or a closing
  quote) is no longer reported as an email address, in any project. Every address on a line is now
  checked, so an allowed one no longer hides a later one; a line that passed before may now be
  reported. The `rails` preset no longer sets `[privacy] skip_prefixes`, so Rails' stock
  `.kamal/hooks/pre-deploy.sample` is scanned. Upgrade rewrites no `ravdo.toml`: an existing Rails
  project may delete that entry. No ravdo.toml key changed.
- Workers: `worker approve` no longer denies a `grep` pattern for a quoted or escaped `*`, `?`, `[`
  or `{`, such as `grep -E "/home/[^/]+" notes.txt`. Unquoted ones are still checked as paths, and
  so are quoted ones on a line the policy may misread (see worker-approvals.md). No ravdo.toml key
  changed.
- Workers: `worker approve` no longer allows a command whose shell expansion (`$VAR`, a brace list,
  a `~` after `=` or `:`) can hide a path outside the worktree; it escalates. Deny rules still deny.
  No ravdo.toml key changed.
- Presets: `setup` is now frozen when a lockfile exists, so it never rewrites a committed one and
  fails when it no longer matches the manifest. `node` runs `npm ci`, `pnpm` or `bun install
  --frozen-lockfile`, or `yarn install --immutable` (classic: `--frozen-lockfile`); `rails` runs
  `bundle install` with `BUNDLE_FROZEN=true` through `rails-tool setup`. Without a lockfile both
  install as before. No ravdo.toml key changed; the `rails` preset's `[commands] setup` value did.
  Upgrade rewrites no `ravdo.toml`: a Node project calling `node-tool setup` gets the new behavior,
  a Rails one keeps plain `bundle install` until it sets
  `sh .ravdo/presets/rails/rails-tool setup`.
- Follow-ups: `followups` gives each task a type (`feature`, or the bullet's new `type:` field) and
  the description "Follow-up from <task-id>.". An unknown type, or a handoff without a
  `# <task-id>: <title>` heading, now files nothing. No ravdo.toml key changed.
- Presets: a new `rails` preset, picked by default for a detected Rails app, which used to get
  `generic`. It tests with rspec when present, else `bin/rails test`, lints and formats with rubocop,
  sets `[commands] setup` to install gems and `run` to `bin/dev`, and adds database and
  Playwright screenshot rules to a new `AGENTS.md`. No ravdo.toml key changed and existing projects
  keep their settings.
- Telemetry: `harvest <ID>`, which `worker finish` and `close` run, now derives git outcomes for
  every stored task, so a later fix updates an older task's `post_merge_fixes` and `regression`. No
  ravdo.toml key changed.
- Adapters: `board conformance` and `records conformance` now run an `advertised paths` check that
  fails an adapter listing an absolute, `..`, backslash or empty `paths` entry. An adapter that lists
  none still passes. No ravdo.toml key changed.
- Presets: `ravdo init` with the `python`, `node`, `rust` or `go` preset writes a default
  `[commands] setup`; `godot` and `generic` leave it unset, and a preset may now set it. No
  ravdo.toml default changed and existing projects keep their settings.
- Workers: `worker approve` no longer takes the command of an old `Bash command` header for a later
  prompt; such a prompt is unrecognized and escalates. No ravdo.toml key changed.
- Workers: `worker approve` no longer denies a `grep` whose pattern looks like a path outside the
  worktree; file arguments are still checked. No ravdo.toml key changed.
- Workers: `worker approve` never answers with a "switch to auto mode" option, as once or always. A
  prompt offering no other yes escalates. No ravdo.toml key changed.
- Workers: `worker approve` reads Claude's command from between the dashed rules instead of taking a
  tip or description line as the command. Several lines there are never allowed automatically. The
  Herdr launcher waits for the worker to leave blocked before sending the deny message, and a prompt
  without a command is called folder-trust only when it is one. No ravdo.toml key changed.
- Telemetry: marking a task Done (`backlog task edit -s Done`, or the board's status update) with no
  telemetry attempt on record prints the `telemetry coordinator <ID>` command. Advisory: the edit still
  succeeds and no ravdo.toml key changed.
- Workers: `worker launch` confirms the agent left idle after the contract, presses Enter once if it
  did not, then reports `agent_not_ready`. `worker finish` and `close` answer Claude's "Background
  work is running" exit dialog with "Exit and stop tasks". No ravdo.toml key changed.
- Install: `install.sh` follows a symlink (or a chain of them) to the real checkout and runs
  under dash.
- Workers: `worker finish` and `close` copy the handoff to the main checkout's `reports/` and print
  its path before removing the worktree. No ravdo.toml key changed.
- Workers: the close-out commit takes its paths from the board and records adapters' optional
  `paths` capability (still protocol 1; default `backlog` and `docs/records`). New
  `worker commit <ID>` commits the CIR, criteria and Done edits made after the close-out.
- Install and upgrade: the managed `.gitignore` block now ignores the project-root
  `.records.lock/` directory. No ravdo.toml key changed.

## 0.2.0
- ravdo.toml keys: new `policy.codex_starts_per_hour` (default 2); `worker launch` refuses a Codex
  start over the cap and names the next free slot. `[project] agents` now selects the installed
  agent files: install, upgrade and worker launch follow it, so a Codex-only project gets no Claude
  files and the reverse. No key was removed or renamed, and there are no migrations.
- Install and upgrade: `install.sh` with a Python and git preflight; a full `doctor` (lock drift,
  unknown keys, tools, a newer tag, external backend capabilities); `upgrade --sync-agents`
  re-syncs agent files after `[project] agents` changes; `upgrade --force` lists the locally edited
  files it replaced.
- Presets: Godot 4 preset (real toolchain still unverified); a preset adapter profile with
  `capabilities` and `describe`, bring-your-own preset executables and a `preset conformance`
  command; `doctor` shows the recorded preset; end-to-end tests for stack-driven preset selection.
- Workers: `worker launch` claims the task on the base branch in one task-file commit; `worker
  finish` and `close` commit `backlog/` and `docs/records/` after close-out, and keep main's task
  file on a task-file-only conflict; the coordinator rebases and merges Codex branches.
- Board: `board get` may return an optional top-level `path` to the task file; `create` takes an
  optional `type`. Fresh installs seed typed tasks and configure Backlog.md task types, so the
  first `ready` no longer warns `has no type`.
- Telemetry: cost per slice from tokens and prices; dated session model ids map to price keys;
  refreshed prices live in `telemetry_prices.local.json` and survive upgrade;
  `telemetry coordinator <ID>` records slices the coordinator does itself, and `suggest` ignores
  them.
- Process: open questions are asked up front, and `ready` and `launch` enforce it; the automation
  audit is in `.ravdo/docs/process/automation-audit.md`.

## 0.1.0
- First tagged release; later upgrades start from this tag. No ravdo.toml keys changed since
  0.0.1, and there are no migrations yet.
- Install and upgrade: `ravdo init` for any directory, with stack detection and generic, Rust and
  Go presets; `ravdo setup`; `ravdo upgrade` with lock, hashes, migrations and changelog;
  `doctor`.
- Board and records: Backlog.md, flat-file and CLI-bridge board backends behind one conformance
  suite; ADR/CDR/CIR records with a synced index; `ready`, `resume`, `handoff` and `--brief` views.
- Check: one gate (`check --jobs N`, `--full`) with privacy scan, leak check, spelling, hotspot and
  docs budgets, licensing, and a result line that names skipped gates.
- Workers: `worker launch|watch|approve|finish|close` for Claude and Codex workers on Herdr,
  including the main-workspace pick on Herdr 0.9.5; pluggable launcher, monitor and notifier.
- Telemetry: harvest, outcomes, report, user store and `share`, and `suggest` for the approval
  table.
- Process playbooks: delegation, worker contract, gates, kickoff, wave, integration, lessons,
  licensing.

## 0.0.1
- Initial release.
