# Changelog

Newest release first. One `## <version>` section per release; name every changed
ravdo.toml key. The shape check in `config_shape.py` enforces this.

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
