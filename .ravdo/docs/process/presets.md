# Presets

Reading tier: worker (read when you author or change a preset).

A preset is a TOML file in `.ravdo/presets/<name>.toml` (or any path) holding a stack's starting
`ravdo.toml` values, or an executable that describes the same content (the profile below).
`ravdo init` picks one and lays it between the defaults and your answers:
**defaults < preset < answers**. `--preset <name|path>` chooses it; without the flag the preset named
like the stack is used, else `generic` (with a note on stderr). Init records the name (never a
path) in the `# Preset: <name>` line at the top of `ravdo.toml`; `doctor` reports that line and the
bundled presets, without running any adapter.

## Format

Ordinary `ravdo.toml` tables plus a `[preset]` table:

```toml
[preset]
name = "generic"           # matches the file name
description = "one line"
project_rules = "text"     # appended to a new AGENTS.md under Project rules
gate_wording = "text"      # appended after the rules

[commands]                 # a command is a non-empty string, or left out
setup = "..."              # optional: what `ravdo setup` runs
test = "..."
[check]
jobs = ["lint", "test"]
[board]
lanes = ["core"]
[board.roadmap_categories]
EN = "engineering"
[hotspots.files]           # path = line budget
```

Rules, enforced by `presets.problems` on load and by `tests/test_presets.py` for every bundled preset:

- Only keys from `config.DEFAULTS`, `commands.setup` and `commands.licenses` (plus any key under
  `board.roadmap_categories`, `hotspots.files`, `check.extra`, `commands.override` and the other
  free-form tables). Values match the default's type.
- Command strings (`[commands]`, `[check.extra]`) are non-empty or absent.
- Keys `init` always answers (`project.*`, `board.backend`, `policy.base_branch`,
  `policy.push_after_integrate`, `licensing.mode`, `ravdo.*`) are refused: the answer would win anyway.
- Project rules reach a new `AGENTS.md` only; an existing one belongs to the project.
- `preset.name` is a simple name (letters, digits, `.`, `_`, `-`).

## Setup defaults

`[commands].setup` is what `.ravdo/ravdo setup` runs; no other command runs it. A preset sets it
only when the stack has a sensible default; otherwise it stays unset and `setup` says so.

| Preset | Default |
| --- | --- |
| `python` | `uv sync --locked` with `uv.lock` and uv; else `requirements-dev.txt` into the active virtual environment (pip refuses outside one; ravdo creates none; in a virtual environment without pip, `uv pip install` does it; a src layout, as below, also gets the `.pth` file, but no dependencies from `pyproject.toml`), saying that `uv.lock` was not used when there is one but no uv; with neither file, the runtime dependencies, `dev` extra, `dev` dependency group and legacy `[tool.uv] dev-dependencies` of `pyproject.toml` (Python 3.11+; the project itself is not installed; in a src layout, with Python files in `src/` or one folder below and a `[project]` table, a `.pth` file in the virtual environment makes `src/` importable and the runtime dependencies are installed even with nothing dev declared; a name with a `[tool.uv.sources]` entry fails; in a virtual environment without pip, such as one from `uv venv`, `uv pip install` does it, with uv's own settings and options); with none, a note and exit 0. A uv workspace member uses the workspace root's `uv.lock` (needs uv and the member's `pyproject.toml`) |
| `node` | the lockfile's package manager, frozen: `npm ci`, `pnpm`/`bun install --frozen-lockfile`, `yarn install --immutable` (classic: `--frozen-lockfile`); without a lockfile, the plain install of the `pnpm`, `yarn` or `bun` named in `packageManager` (not on PATH: exit 2), else `npm install`; needs `package.json` |
| `rust` | `cargo fetch`, with `--locked` when `Cargo.lock` exists here or, in a workspace member, at the workspace root |
| `go` | `go mod download` |
| `rails` | `bundle install`, with `BUNDLE_FROZEN=true` when `Gemfile.lock` exists; gems only, the database is not prepared |
| `godot`, `generic` | unset |

A frozen or locked install never rewrites a committed lockfile; when the lockfile no longer
matches the manifest it fails. After changing dependencies, run the package manager's plain install
(`uv lock` for uv, any build such as `cargo build` for Cargo) and commit the lockfile. A `frozen`
setting in a project's own `.bundle/config` outranks `BUNDLE_FROZEN`.

The `python` preset's `test`, `lint`, `format`, `format_check`, `run` and `shot` (with `uv.lock`
and uv) and the `rust` preset's `test` and `lint` (with `Cargo.lock`) are locked the same way: a
stale lockfile fails them and stays unchanged. In a uv or Cargo workspace member whose lockfile is
at the workspace root, they run locked against that one (uv needs the member's `pyproject.toml`).
With a `uv.lock` but no uv, the `python` preset's `test`, `lint`, `format`, `format_check`, `run`
and `shot` run the tool directly and say on stderr that `uv.lock` was not used; the exit status is the tool's.

Init writes the default into a new `ravdo.toml`. Upgrade does not add it to an existing one.
An existing Rust project keeps plain `cargo test` and `cargo clippy` until it sets
`test = "sh .ravdo/presets/rust/rust-tool test"` and
`lint = "sh .ravdo/presets/rust/rust-tool lint --all-targets -- -D warnings"` under `[commands]`.

## Python test runner

The `python` preset's `test` runs pytest when the project configures it (`[tool.pytest` in
`pyproject.toml`, `pytest.ini`, `[pytest]` in `tox.ini`, a `conftest.py`) or declares it: `pytest`
in `requirements-dev.txt`, the `dev` extra, the `dev` dependency group or `[tool.uv]
dev-dependencies`. Otherwise it runs unittest discovery. Declared but not installed pytest fails and
names `.ravdo/ravdo setup`. A run that collects no tests passes, and `check` names it (`no tests
ran: test`) in place of `All checks passed.`.

In a src layout with a `[project]` table, `test`, `run` and `shot` put this checkout's own `src/`
first on `PYTHONPATH` when they run without uv, so worktrees that share a virtual environment each
use their own code. The `.pth` file that `setup` writes there names one checkout: `setup` in a
linked worktree leaves it alone while it names another existing checkout, and `setup` in the main
checkout takes it back. With a `uv.lock` and uv, each worktree has its own environment.

## Format check

`[commands].format_check` fails on an unformatted file, and `check` runs it before `test`
([checks.md](checks.md), "Format and lint first"). It never rewrites a file, and a missing
formatter ends it as it ends `format`.

| Preset | `format_check` |
| --- | --- |
| `go` | `sh .ravdo/presets/go/go-tool format-check`: fails when `gofmt -l .` lists a file |
| `godot` | `sh .ravdo/presets/godot/godot-tool format-check`: `gdformat --check` |
| `node` | `sh .ravdo/presets/node/node-tool format-check`, described below |
| `python` | `sh .ravdo/presets/python/python-tool format-check`: `ruff format --check`; skips without ruff |
| `rust` | `cargo fmt --all --check` |
| `rails`, `generic` | unset. The Rails check form is plain `rubocop`, which is `lint`, and `lint` already runs before `test` |

The Node `format-check` never runs the `format` script, which rewrites files. It runs a
`format:check` script when there is one. Else, when the `format` script is exactly
`prettier --write .`, `prettier . --write` or `prettier -w .`, or there is no `format` script and
prettier is configured, it runs `prettier --check`. With any other `format` script it prints a
note and passes, and the result line of `check` names `format_check` as not configured: add
`format:check`. In place of a `format` script it installs nothing
(`npm exec --no`), and under bun, where `bun x` would fetch a missing prettier, it skips with the
same note.

`.ravdo/` is left out by `ruff check` and `ruff format` in the `python` helper. Prettier run by the `node` helper
leaves out `.ravdo/`, `backlog/`, `docs/records/`, `docs/process/charter.md`, `AGENTS.md` and
`CLAUDE.md`, in `format` and `format-check`. That includes a `format` or `format:check` script that is
just prettier over `.` (`prettier --write .`, `prettier . --write`, `prettier -w .`; to check,
`--check` or `-c`): the helper appends the same patterns to it. Any other script runs as written.

Upgrade does not add the key. An existing project adds its preset's line from the table under
`[commands]` in `ravdo.toml`, then runs `.ravdo/ravdo format` once.

## What doctor checks

For `lint`, `format`, `format_check`, `test` and `test_full`, `doctor` names the tool a bundled preset
runs. It asks the wrapper itself (`sh .ravdo/presets/<name>/<name>-tool resolve <command>` prints the
command line and runs nothing), then makes one harmless call, such as `ruff --version`.

| Line | Meaning | Fails doctor |
| --- | --- | --- |
| `ok` | the tool runs; or it was found and the line says what was not run | no |
| `MISSING` | the tool is missing or does not run (with its first error line), so `check` fails too | yes |
| `info` | not configured, nothing to check, or not checked because a run may download or install first | no |

A probe installs nothing, changes no project file and uses no network. Downloads are turned off in
Corepack, pnpm, rustup, Go, uv, mise, proto and Bundler, a tool that still tries to connect through
the proxy variables is stopped, and each probe ends after 20 seconds. Volta shims, `uv run`, `uvx`, a
Rails `bin/` stub and tools of a `package.json` script other than eslint, prettier, vitest and jest are
not run.

For Python, `doctor` also says when `setup` will refuse, for example with no active virtual
environment. That line alone does not fail it, since `check` may work with tools from elsewhere.
Commands of your own keep the plain line that names their first word, and so does a preset command
joined with `||`, `;` or a pipe.

## Dependency licenses

A preset may set `[commands].licenses`. Only the `licensing` check step runs it, so only with
`[licensing] check = true`. It runs in the project root with `[check].timeout` and prints only this
JSON on stdout:

```json
{"dependencies": [{"name": "left-pad", "version": "1.3.0", "license": "MIT"}]}
```

`license` is `null` when the command cannot tell; it reads what is installed or locked on disk,
never the network, and never guesses. ravdo applies the allowlist
([licensing.md](licensing.md), "The check"). A command that cannot list every dependency exits
non-zero and says why on stderr.

An absent optional Node package whose lockfile explicitly excludes this OS, CPU or Linux libc is
reported with `"license": null` and `"not_judged": "optional dependency for another system"`. The check
prints its name, version and reason every time and passes that finding. Under yarn 4, so is a missing
package that only such a package needs. Other unknown licenses still fail. This is a finding within a
running check, not a `ravdo-skip:` command result (CDR-0048).

Only the `node` preset sets it (`sh .ravdo/presets/node/node-tool licenses`); `python`, `rust`,
`go`, `rails`, `godot` and `generic` do not report dependency licenses. Upgrade does not add the
key: an existing Node project adds that line under `[commands]`.

| Node lockfile | Where the license comes from |
| --- | --- |
| `package-lock.json`, `npm-shrinkwrap.json` | the lockfile; the installed package where it names none |
| `pnpm-lock.yaml` (versions 5, 6 and 9), `yarn.lock` (yarn 1, and 2 and newer), `bun.lock` | the installed `package.json` of the locked name and version: these lockfiles name no license, so run `.ravdo/ravdo setup` first |

The command fails with nothing installed, a Plug'n'Play install (`.pnp.cjs`), a binary `bun.lockb`
(`bun install --save-text-lockfile` writes the text one), a lockfile it cannot read in full, or one
that misses a dependency `package.json` declares.

## Selection

`--preset <value>`, resolved before init writes anything (any failure refuses the install):

1. A path ending in `.toml` (relative to the current directory): a preset file.
2. Any other path: an executable preset adapter, asked for the first preset it lists.
3. A name: `ravdo-preset-<name>` in the project plugin directory (`.ravdo-plugins/`), then the
   bundled `presets/<name>.toml`, then `ravdo-preset-<name>` on PATH. Nothing found is an error;
   there is no fallback to another preset.

## Adapter profile (protocol 1)

The shared transport in [adapters.md](adapters.md) (ADR-0007): one process per call in the project
root, a JSON object on stdin and stdout, `RAVDO_ROOT`, `RAVDO_PROTOCOL=1`, `RAVDO_CONFIG` (the
default configuration at init time), the 120-second timeout. When init installs into a directory
that does not exist yet, describe runs in an empty scratch directory. No verb takes arguments.

| Verb | Input | Successful result |
| --- | --- | --- |
| `capabilities` | `{}` | `{protocol: 1, name, verbs: ["capabilities", "describe"], presets: [name, ...]}` |
| `describe` | `{name}` | `{preset: {name, description?, project_rules?, gate_wording?}, config: {tables}}` |

`presets` (required) lists the names the adapter describes, first the default. `describe` is
read-only. The host validates every result as it validates a TOML file: `preset.name` equals the
requested name, `config` holds no `preset` table and passes the rules above. Unknown result fields
are ignored. Errors are `{error, code?}` with exit 1:
`not-found` for a name it does not describe, `unsupported-verb`, `invalid-input`.

The bundled TOML presets are served by `ravdo-preset-toml` (in process when bundled; the executable
gives identical results). A bundled preset therefore passes the same suite as any adapter.

## Helper files

A preset that needs a script of its own (a wrapper around the project's tools, for example) keeps
it in `framework/presets/<name>/`, beside `framework/presets/<name>.toml`. Install copies all of
`framework/` to `.ravdo/`, so the directory lands at `.ravdo/presets/<name>/` with its file modes.
The preset's `[commands]` call a helper as `sh .ravdo/presets/<name>/<tool> <args>`; `sh` runs the
file, so it needs no executable bit. The Godot preset is the reference: `framework/presets/godot/godot-tool`
is called as `sh .ravdo/presets/godot/godot-tool test`. The Python preset's `python-tool` is a smaller
example: it picks pytest or unittest and uv or the active environment when the command runs. With
`[check.time_budget]` set, its `test` runs the same runner through `budget_runner.py` beside it
([checks.md](checks.md), "Per-test time budgets"); it needs nothing beyond the standard library and
the project's own runner.

The Godot preset has three prerequisites. Godot 4 is yours to install (on PATH, or `GODOT`).
GdUnit4 is a project addon committed under `addons/gdUnit4/`: copy a release there, or run
`sh .ravdo/presets/godot/godot-tool setup` once, which downloads GdUnit4 6.2.3 (MIT) and never
overwrites an existing addon; `ravdo setup` does not run it. Without the addon `test` fails before
Godot starts, and `doctor` says the same and exits 1. `lint` and `format` use `gdlint` and `gdformat` from PATH
(Godot 4 needs gdtoolkit 4.x), else run them through `uvx` as `GDTOOLKIT_SPEC` (default
`gdtoolkit==4.5.0`), else fail naming the install command.
The tools are GdUnit4 by Mike Schulze (MIT, https://github.com/MikeSchulze/gdUnit4) and gdtoolkit by
Pawel Lampe (MIT, https://github.com/Scony/godot-gdscript-toolkit). Your project commits GdUnit4, so
credit it in your `CREDITS.md`; gdtoolkit is only run, not copied into the project.
For a project with the recorded `godot` preset, init and upgrade add `/.godot/` to the managed
`.gitignore` block so Godot's generated import cache stays out of Git status.

**Godot test shards** are off until a project asks, by setting this under `[commands]`:

```toml
test = "sh .ravdo/presets/godot/godot-tool test --shards"
```

The `.gd` files under `GODOT_TEST_DIR` are then dealt over `RAVDO_JOBS` parallel Godot processes
(unset: all CPUs), no more than there are files with a `func test_`, after one import. Each file
goes to one shard. A shard fails the run when it exits other than 0 or 101, writes no report, ran
no test case, or reports no suite named after one of its files with a `func test_`. Reports are
`reports/godot-shards/<n>/report_1/results.xml`, replaced by each run, not GdUnit4's
`reports/report_<n>/`. The run is not split, and says why, with C# files under the test folder,
fewer than two files with tests, a test folder that is not under `res://`, no python3, or an
argument other than `-c` or `--continue`. With one job it runs once and says nothing.

The Node helper prefers `package.json` scripts. Without a script, it detects tool config
files or top-level `eslintConfig`, `prettier`, and `jest` keys in `package.json`. An empty
config object counts as configured. It parses JSON with Python's standard library; nested
keys and text mentioning config names do not configure tools. Existing Vitest config-file
detection takes precedence over Jest. Unconfigured tools skip with a note and exit zero, and `check`
names the job on [its result line](checks.md#the-result-line).

The Rails helper picks rspec (`.rspec`, `spec/rails_helper.rb` or `rspec-rails` in
`Gemfile.lock`) over `rails test`, and a `bin/` stub over `bundle exec`, when the command runs.
Without rubocop, lint and format skip with a note, and `check` names `lint` on its result line.

In a minitest app `test` runs `rails test`, which leaves out system tests, and `test_full`
(`test --full`, `check --full`) runs `rails test:all`, which includes them. They need the browser
that `test/application_system_test_case.rb` drives; ravdo installs none. `test:all` always runs
every test file, so a path after `test --full` does not narrow the run.

In an rspec app `test_full` runs `rspec` with whatever its configuration selects, and `test` leaves
out `spec/system` (`--exclude-pattern`) unless an argument names a path under it. When there are no
specs elsewhere under `spec/`, `test` says so on stderr. An existing project gets the full run by
adding `test_full = "sh .ravdo/presets/rails/rails-tool test-full"` under `[commands]`; without
that key `test --full` and `check --full` run `test`, so an rspec app's system specs do not run.
`doctor` warns with that line while the key is missing and `test` is the preset's.

The Rails preset sets `run = "bin/dev"` and no `shot`: its project rules give a Playwright
screenshot command to run against the started app.

Ravdo does not read the directory when it runs a command. `ravdo preset conformance` does check
the "helper files" item: each `.ravdo/presets/<name>/<tool>` a command names must exist under the
bundled `presets/`, or beside a preset given by path. A missing one fails and names the path.

## Conformance

`ravdo preset conformance [name|path]` (default: the recorded preset, else `generic`) selects the
preset as init does and runs it in a scratch project with synthetic answers: describe changes
nothing, known keys, command values, init loads it, merge order (`install.config_text` keeps
defaults < preset < answers), and project-file ownership (`init.apply_blocks` leaves an existing
`AGENTS.md` and other project files alone and adds rules only below the managed block of a new
one). Executable adapters also get the shared capabilities and unknown-verb checks.
Init records only the preset name, so an adapter selected by path may not be found by name
later. If no-argument conformance fails for a recorded preset, it explains how to retry with
`ravdo preset conformance <path>`; pass the original adapter path explicitly.
`tests/test_preset_profile.py` gates every bundled preset (in process and through the executable),
the independent `tests/fixtures/ravdo-preset-synthetic` adapter and a synthetic TOML file, and
proves the suite catches broken presets.

## Known limitations

- `doctor` can miss a preset tool that fails later: it does not judge a tool's own configuration,
  the Go version `go.mod` asks for, a uv environment, a `package.json` script beyond its first
  command, or a pytest that is there but broken.
- `doctor` stops a download only in a tool that honors its off switch or the proxy variables; a
  version manager that ignores both could still fetch a version.
- Rails with rspec: the fast `test` leaves out `spec/system` only, so system specs elsewhere run. Its
  `--exclude-pattern` replaces one set in `.rspec`, and `./spec` as an argument still runs
  system specs.

- Python `test` does not look for a declared pytest in other dependency groups (`test`, for one),
  other extras, runtime dependencies, `-c` files, or a uv workspace root's `pyproject.toml`; a
  plugin alone (`pytest-cov`) does not count. Add a `[tool.pytest.ini_options]` table there.
- Python `test`: a pytest declared with a marker that excludes this machine still selects pytest.
- Python with `[check.time_budget]` and no tests: `check` still fails, as no test times were written.
- Python time budgets with pytest-xdist: only workers on this machine are supported; with `--tx`
  ssh or socket workers, which lack the preset's files, the run fails.
- Python time budgets: a test's time leaves out `setUpClass` and `setUpModule` under unittest;
  under pytest it includes the fixtures set up for that test, also module or session ones.
- Python time budgets with unittest: a test that `-k` filters out is not reported, so an exception
  naming it counts as unknown.
- Python `setup` with a `requirements-dev.txt` installs that file only: a src-layout package that
  imports a `pyproject.toml` runtime dependency the file does not list fails to import, and a src
  layout without a `[project]` table is not linked.
- Python worktrees that share a virtual environment also share its installed dependencies, and only
  `test`, `run` and `shot` use a worktree's own `src/`: a tool started without them (plain pytest,
  an editor, a `[check.extra]` job) imports the checkout the `.pth` file names, normally main. When
  main never ran `setup`, that is a worktree, until `setup` runs in main.
- Python `test`, `run` and `shot` without uv use `src/` before an installed copy of the project and
  the standard library: compiled modules that exist only in the installed copy are not found, and a
  module in `src/` named like a standard one replaces it.
- On Python before 3.11, `setup` with a `requirements-dev.txt` installs the file but does not link a src
  layout, and prints no note.
- Python `setup` in a virtual environment without pip installs with uv, which does not read
  `pip.conf` or `PIP_*`: a private index named only there is not used.
- Python, in a uv workspace member: without uv on PATH, setup does not say that the `uv.lock` at the
  workspace root was not used; a failing `uv workspace dir` is not reported; and no test runs setup
  in a member from a fresh install.
- Node `test`, `lint`, `format` and `format_check` pick the package manager from the lockfile
  only: without one they use npm, whatever `packageManager` says, until setup's install writes one.
- A Node `format` or `format:check` script that is more than plain prettier over `.`, or any script
  run directly (`npm run format`, an editor), also reads ravdo's files; `.prettierignore` can leave
  them out.
- Go `format` and `format_check` also read `vendor/`.
- Python `format` and `format_check` pass inline TOML to `ruff --config`, which old ruff releases
  refuse.
- Godot `smoke` exits 0 when a script extends a type its node is not, or when a scene names a missing
  resource that is not a scene or script, such as a texture or `.tres`.
- Godot test shards get their own `user://` through `XDG_DATA_HOME`, which only Linux honors:
  elsewhere shards share it, and tests that write there can disturb each other. Ports and files
  under `res://` are shared everywhere. A `godot` shim that finds its install under
  `XDG_DATA_HOME` (mise) does not start in a shard.
- Godot test shards read `func test_` from the text, so a file that has one but is not a suite
  GdUnit4 reports (an abstract base, or a suite with every case removed) can fail its shard.
  Shards are balanced by test count, not by time.
- A suite that only inherits its tests and does not load in a shard does not fail it: the text
  cannot tell it from a helper. The run names the files without `func test_` that reported none.
