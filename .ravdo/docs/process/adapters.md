# Swappable parts: seam inventory

Reading tier: worker reference (on demand).

RV-49 audits the implementation at this slice. Accepted ADR-0007 defines the common target
contract, building on accepted ADR-0005 and ADR-0006. RV-59 implements its shared transport
(`ravdo/adapter.py`) and shared conformance checks (`ravdo/adapter_conformance.py`); the board
runs on both. The table
distinguishes today's BYO route from a proposed profile; a whole-command override does not
replace internal callers. Follow-ups are in milestone m-9. No missing adapter is implemented
by this inventory.

| Seam and interface evidence | Bundled default today | BYO path today | Conformance status and gap |
| --- | --- | --- | --- |
| Board: `board_backend.Backend.call`, `resolve`; fixed JSON verbs and normalized task shape | `backlog-md`, in process; executable `ravdo-board-backlog-md` | `[board] backend`: name resolves `ravdo-board-<name>` in project, bundled, PATH order, or explicit executable path; bundled `cli-bridge` and `ravdo.board_sdk` ([guide](bring-your-own-board.md)) | `ravdo board conformance [name\|path]` (board checks plus the shared ones; listed `paths` must be project-relative), `tests/test_board_backend.py`; host transport, negotiation, error, timeout and no-fallback tests in `tests/test_adapter.py` (RV-59) |
| Records store: `records_store.Store.call`, `resolve`; `records` routes new/validate/sync/proposed; board `records-sync` handles tracker views | `markdown-files`, Markdown records and generated index | `[records] store`: `ravdo-records-<name>` in project, bundled, PATH order, or executable path; internal callers use the selection ([profile](records.md)) | `ravdo records conformance [name\|path]`, shared harness plus records semantics; listed `paths` must be project-relative; `tests/test_records_store.py` gates bundled and independent synthetic JSON stores (RV-60) |
| Telemetry store: `telemetry/store.py:resolve`, `AdapterStore.load/append`; shared by harvest, outcomes, reporting and timing | `jsonl`, in process; executable `ravdo-telemetry-jsonl`; append-only `telemetry/*.jsonl`, latest record per id wins | Optional `[telemetry] store`: `ravdo-telemetry-<name>` in project, bundled, PATH order, or executable path; no fallback ([profile](telemetry-store.md)) | `ravdo telemetry conformance [name\|path]`; `tests/test_telemetry_store.py` gates bundled in-process/executable and independent synthetic JSON stores (RV-61); [user store and `telemetry share`](telemetry-store.md#user-store-and-sharing) is RV-14 |
| Check runner: `check.run`, `check.execute`, `check_runner.run` | Python quick gates, then the bundled `shell` runner (in process; executable `ravdo-check-shell`): bounded parallel shell jobs, logs, timeout. `check` calls `run` once for format and lint, then once for the rest | `[check] runner`: a name (`ravdo-check-<name>`) or an executable path, no fallback; `[commands.override] check` replaces the whole command | `ravdo check conformance [name\|path]` (shared checks plus the `run` profile), `tests/test_check_runner.py` runs the same tests on the bundled runner (in process and as an executable) and a synthetic BYO one (RV-62) |
| Test/format commands: `check.command_for`, `passthrough` | No default tool; project shell strings in `[commands] test`, `test_full`, `format`; full falls back to test | Set those strings or override public `test`/`format` commands; check jobs call shell settings directly and bypass command overrides (decided, RV-63) | `ravdo command conformance` (arguments, root cwd, exit status, `test_full` fallback, `RAVDO_JOBS`, public-override and check boundary), `tests/test_command_conformance.py` (RV-63) |
| Worker launcher: `worker.launch`, `launcher.Launcher.call` | Bundled Herdr when installed, else bundled headless; in process or executables `ravdo-launcher-herdr` and `ravdo-launcher-headless` | `[worker] launcher`: `ravdo-launcher-<name>` or executable path; [profile and Git/tmux guide](worker-launchers.md); a sandboxed launch adds `prepare` | `ravdo worker conformance [name\|path]`, `tests/test_launcher.py` gates Herdr, headless and synthetic plain Git/tmux; existing launch regressions in `tests/test_worker.py` (RV-64) |
| Worker monitor: `worker.watch`, `monitor.Monitor.call` | Bundled Herdr or headless status, following the launcher; in process or executables `ravdo-monitor-herdr` and `ravdo-monitor-headless`; Git/readiness policy in core | Optional `[worker] monitor`: `ravdo-monitor-<name>` or executable path, no fallback; [profile and Git/tmux guide](worker-monitors.md) | `ravdo worker monitor conformance [name\|path]`, `tests/test_monitor.py` gates Herdr and synthetic Git/tmux status/event tests; existing watch regressions in `tests/test_worker.py` (RV-65) |
| Notifier: `worker.watch`, `notifier.Notifier.call` | Event lines on stdout (BLOCKED, READY, dirty handoff, idle, gone); bundled `stdout` notifier adds no sink, in process or executable `ravdo-notifier-stdout` | Optional `[worker] notifier`: `ravdo-notifier-<name>` or executable path, no fallback; sinks are opt-in ([profile](worker-notifiers.md)) | `ravdo worker notifier conformance [name\|path]`, `tests/test_notifier.py` gates bundled `stdout` and a synthetic BYO sink; printed-event regressions in `tests/test_worker.py` (RV-66) |
| Presets: `presets.locate`, `describe`, `load`, `choose`; used by `init` | Bundled TOML presets in `presets/`, served in process or by executable `ravdo-preset-toml` | `ravdo init --preset <name\|path>`: a `.toml` file, an executable path or `ravdo-preset-<name>`/bundled name, no fallback; defaults < preset < answers ([profile](presets.md)) | `ravdo preset conformance [name\|path]`, `tests/test_preset_profile.py` gates every bundled preset and a synthetic BYO adapter (RV-67); loader tests in `tests/test_presets.py`; license findings are a preset command, not a verb ([profile](presets.md)) |
| Release/publish: `release.resolve`, `Release.call` | `local`, in process or executable `ravdo-release-local`; read-only manual plan, publication unavailable | Optional `[release] adapter`: `ravdo-release-<name>` or executable path; explicit human authorization for the approved plan ([profile](release-adapters.md)) | `ravdo release conformance [name\|path]`, `tests/test_release.py` gates bundled and synthetic BYO adapters (RV-68); RV-26 still owns the human release decision |

## Profiles and remaining gaps

All structured profiles share `capabilities`, protocol 1 environment, JSON objects and
error semantics from ADR-0007, through `adapter.Adapter` (`adapter.resolve(cfg, seam, value)`
finds `ravdo-<seam>-<name>` or a path, with no fallback). A seam suite runs
`adapter_conformance.first` and `last` around its profile checks. Shared transport/board
and records/telemetry are implemented (RV-59, RV-60, RV-61). The other rows are starting contracts for the linked implementation
tasks; selectors and complete field schemas must ship with those tasks.

| Profile | Domain verbs / payload and result | Required semantic conformance | Gap task |
| --- | --- | --- | --- |
| Shared transport / board (implemented) | Keep all existing board verbs and shapes in `plugins.md`; board negotiates `capabilities` where it reads them, so `ready` stays one process | Existing board semantics plus transport validation, timeout cleanup and no fallback | RV-59 |
| Records store (implemented) | `list`, `get`, `create`, `validate`, `sync`; full schema in [records.md](records.md) | Unique numbering, status validation, store index and normalized tracker view; pathless stores get disposable local views | RV-60 |
| Telemetry store (implemented) | `load` (`{collection}` -> `{records: {id: record}}`), `append` (`{collection, record}` -> `{written: bool}`); [full profile](telemetry-store.md) | Latest-id-wins, duplicate append is a no-op, counts only; timing failure remains nonfatal | RV-61 |
| Check runner (implemented) | `run` (`{specs: [{name, cmd, log}], timeout, jobs, full}` -> `{success, jobs: [{name, rc, secs, log}]}`); see [plugins.md](plugins.md#check-runners) | Quick gates (host) before jobs, format and lint in a first call (host), a shared `RAVDO_JOBS` in the `cmd` string, `test_full` selection (host), concurrency cap, logs at the given path, failed-job status, timeout from job start with child cleanup | RV-62 |
| Project commands (implemented) | Host command profile over existing shell strings/overrides; no JSON requirement for raw tools. `ravdo test`/`format` append the extra arguments (shell-quoted), run in the project root, pass the exit status, and `--jobs N` sets `RAVDO_JOBS` (unset otherwise). `--full` selects `test_full`, else `test`. A public `[commands.override]` replaces the command and runs in the caller's directory (ADR-0005). `check` jobs never go through dispatch: they run the `[commands]`/`[check.extra]` strings directly, so an override does not change them, and `check --jobs N` caps the runner and the bundled runner gives each job `RAVDO_JOBS=N` (a BYO runner should too) | Extra arguments, root cwd, exit status, `test_full` fallback, `RAVDO_JOBS`, public-override vs check boundary: `ravdo command conformance` | RV-63 |
| Worker launcher (implemented) | `launch` (task/branch/provider/model/effort/contract/permissions -> worker/worktree/handoff/base); [complete profile](worker-launchers.md) | Both providers, permissions and contract delivered, launch/trust/rejection failure, real scratch Git worktrees, synthetic plain Git/tmux without Herdr | RV-64 |
| Worker monitor (implemented) | `status` (`{worker, worktree}` -> `{status, hint?}`); [complete profile](worker-monitors.md) | Five normalized statuses, read-only probes, missing workers, shared core READY/dirty/BLOCKED/idle/gone events over real Git and handoffs | RV-65 |
| Notifier (implemented) | `notify` (`{event, worker, summary, task?}` -> `{delivered}`); [complete profile](worker-notifiers.md) | Event shape, once-per-event routing, visible failures that never change readiness; stdout default, external sinks opt-in | RV-66 |
| Presets (implemented) | `describe` (`{name}` -> `{preset, config}`); [complete profile](presets.md) | Known keys and valid commands, defaults < preset < answers through init's writer, project-owned files preserved, read-only describe | RV-67 |
| Release/publish (implemented) | `plan` (version/target -> proposed actions), `publish` (approved plan plus explicit authorization -> result); [complete profile](release-adapters.md) | Local plan-only default; host and executable reject unauthorized effects; synthetic local success/failure and result validation | RV-68 |

## Observing a project

Run `.ravdo/ravdo doctor`. The board, records and telemetry lines report the resolved adapters and executable
health. Additional `info` lines list the actual stores, runner, test/full-test/format
command sources, launcher, monitor, notifier, presets and release/publish status. They
are descriptive, not capability probes: doctor does not launch workers, send events or
publish. Unavailable future features do not make doctor fail. Existing plugin/override
validation still flags missing configured executables. The one exception to "no probes" is a
non-bundled board backend: doctor calls its `capabilities` verb and reports a failure.

Doctor also checks that the managed files under `.ravdo/` match `.ravdo/lock.json` (or the
[pin](plugins.md#pinned-framework), whose source it then asks for a newer release), that `ravdo.toml`
has no unknown keys, and reports (never fails on) a newer release at the lock's source and the
presence of herdr, claude and codex.

Command overrides appear for the entry points they replace. `[commands.override] records`
does not affect `[records] store`, which bundled `check`, `init` and `ready` use.
`[commands.override] telemetry` does not affect the store used by command/check timings;
those use `[telemetry] store`. Likewise the notifier line describes the bundled
worker; a whole-worker override makes the notifier unknown because its internals are unknown.
Inspect the override lines as well as the seam summary.
