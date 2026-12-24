# Telemetry store adapters

Reading tier: worker reference (on demand).

The optional `[telemetry] store` setting selects the store used by harvest, manual and git
outcomes, reports, command timings and check-job timings. Omit it for bundled `jsonl`.
Set it to a name (`ravdo-telemetry-<name>` in project plugins, bundled plugins, then PATH)
or an executable path relative to the folder of `ravdo.toml`. Missing or invalid selections are
errors, with no fallback. Doctor resolves the selection and checks executable health
without calling the adapter. A public telemetry command override does not replace timing
storage inside other bundled commands.

## Protocol 1 profile

Use ADR-0007's shared transport: one process per call in the project root, JSON object on
stdin and exactly one JSON object on stdout, diagnostics on stderr. The root is the
[workflow folder](plugins.md#separate-workflow-folder) when the project has a separate one.
`RAVDO_ROOT`, `RAVDO_CODE_ROOT`, `RAVDO_PROTOCOL=1` and temporary resolved JSON `RAVDO_CONFIG` are
supplied by the host.
The executable must not reparse TOML. Calls have a five-second timeout with process-group
cleanup, using `adapter.Adapter`. Required verbs:

| Verb | Arguments / input object | Success object |
| --- | --- | --- |
| `capabilities` | No arguments, `{}` | `{"protocol":1,"name":"jsonl","verbs":["capabilities","load","append"]}` (use your adapter's name) |
| `load` | No arguments, `{"collection":"attempts"}` | `{"records":{"synthetic":{"id":"synthetic","count":1}}}`; empty collection is `{ "records": {} }` |
| `append` | No arguments, `{"collection":"attempts","record":{"id":"synthetic","count":1}}` | `{"written":true}` or `{"written":false}` |

Collections are `attempts`, `outcomes` and `timings`. A record is a JSON object with a
nonempty text `id`. Loads return exactly one current record per id, with each key matching
its record's id. Additional record and result fields are preserved or ignored as appropriate.
Claude's `/advisor` calls run on another model and are missing from a message's top-level
usage; harvest sums their `advisor_message` iterations into an `advisor` object on the attempt
(model label -> token counts, absent when unused). `report` adds the `advisor_tokens` and
`cost_usd` columns (`unknown` when a model has no price in the active price file;
cache writes priced by TTL: `cache_write` at the 5-minute rate and `cache_write_long`
at the 1-hour rate). Harvest preserves these disjoint buckets for worker and advisor usage.
Older logs or stored records with only aggregate cache writes use the 5-minute rate;
harvest again to recover the split where the source logs provide it. A missing rate for
a nonzero bucket makes cost unknown.
Codex cumulative `cache_write_input_tokens`, when reported, populate `tokens.cache_write`
and use the model's short-write rate. Harvest subtracts both cache reads and writes from
Codex's inclusive input total so costs count each token once. Missing write counts stay zero;
harvest again to update previously stored Codex attempts.
Price lookup prefers the exact model id, then tries the base id after removing a trailing
`-YYYYMMDD` or `-YYYY-MM-DD` session date. Other suffixes remain unpriced.
A model listed with short and long context prices is costed at the short price: telemetry does
not split tokens by request size, so its cost can be an underestimate.
Each report slice sums the attempts' worker and advisor costs using the current price file,
in both table and JSON output. If any nonzero usage is unpriced, the slice shows `unknown`
instead of a partial total. These are API-equivalent estimates, not subscription charges.
`report` also shows `avg_model_minutes`, `avg_check_minutes`, `avg_tools_minutes` and
`avg_idle_minutes`, averaged over attempts that have a `time` record; attempts without one stay
out of the average, and a slice with none shows them blank (`null` in JSON), not zero. So the
parts need not add up to `avg_minutes`, which averages every attempt.
Harvest adds a `context` object when the log has per-request usage: `peak` and `avg` prompt
tokens per model request (Claude: input plus cache read and write; Codex: the last turn's
input), `requests`, and the session's `cache_read` and `cache_write` (`null` when the source
logs no cache writes). `report` averages them per attempt as `avg_context`,
`avg_peak_context`, `avg_cache_read` and `avg_cache_write` over attempts that record each,
blank otherwise; period rows add `context_delta`, the change from the last earlier period
with a value. `--by` takes a comma-separated list, such as `--by size,period`.
The shipped seed is `.ravdo/data/telemetry_prices.json`. `telemetry prices --apply` writes
`.ravdo/data/telemetry_prices.local.json`, which takes precedence for reports and suggestions.
The local file is gitignored by `*.local.*` and does not dirty the worktree. Upgrade preserves
it even with `--force`; the lock excludes it and installs never copy it from a
release checkout. Upgrade also moves a legacy refresh of the managed seed into the local
file (an existing local file takes precedence). Without a local file, upgraded seed prices
take effect normally. Delete the local file to return to the shipped prices.
Each provider's page is read on its own. When one cannot be fetched or parsed, the command
names it, leaves that provider's prices as they were, proposes or applies the other's and
exits 1. A model that a page no longer lists keeps its price.
The producers retain the existing count/label/id schemas: no prompts, paths, raw session or
account identifiers. BYO stores receive those same sanitized records; conformance fixtures
are synthetic. The transport validates the record envelope, not every producer-specific field.

Reads and capabilities must not change project state. Appending an identical current
record is a no-op returning false; changing an id's record returns true and makes that
record the latest value. Collections remain independent. Calls are not automatically
retried. After a successful append, a subsequent load must see it. The bundled JSONL
store retains its existing sequential append behavior and skips unreadable lines; this
profile adds no concurrent-write or crash-transaction guarantee. BYO implementations may
provide stronger guarantees. Invalid collections/record envelopes and unknown verbs must
fail without mutation: exit 1 with `{"error":"explanation","code":"invalid-input"}`
or `unsupported-verb`. Other failures use ADR-0007 errors. Explicit telemetry commands
report store errors and fail; recording a timing always remains best effort, including
selection, negotiation, malformed output, timeout, signal and storage errors. A failed
timing write preserves the command's result and never switches to JSONL.

## Attempt time

Harvest splits each attempt's wall time. `wall_s` is first-to-last log timestamp, which is
what `duration_s` meant before RV-30. `duration_s` is now active time: `wall_s` minus
`time.idle_s`. `time` holds `model_s`, `check_s`, `tools_s` and `idle_s`, which sum to `wall_s`.
A turn runs from a prompt (Claude: a real user message; Codex: `turn_context`) to the
last model reply or tool result before the next prompt. Gaps between turns are idle: waiting
for input, a resumed conversation, and the tail after the handoff, where hook and status lines
do not count as work. Tool calls pair by id (Claude `tool_use`/`tool_result`, Codex
`call_id`). A call is clipped to its turn, and overlapping calls are merged. A call without a
result ends at the next logged event. `check_s` is the overlap of those calls with the task's
`timings` records, taken as `[at - seconds, at]`. `tools_s` is the rest of the call time, and
`model_s` is the remainder of the turn. `active_s` appears only when the provider logs an API
duration (Claude's `totalAPIDuration`). Rerunning harvest recomputes stored attempts.
Each checkout records its command timings where it runs. Before reading sessions, `harvest`
imports into the selected store the records in `telemetry/timings.jsonl` of the main checkout
and of every worktree on a task branch: the harvested task's only with `<ID>`, all with
`--all`. A record id already stored is not written again. Only the timing fields are copied,
and unusable records are skipped. With a separate workflow folder every checkout records there
directly, so nothing is imported.

## Roles, date window and plan quota

Harvest tags each attempt `role`: `planner` for a session in the main checkout, `worker` for one
in another worktree, removed ones included. `report` shows `--role worker` by default; `planner`
and `all` select the others. An attempt without a role (harvested earlier, or a coordinator
slice) counts as `worker`. Harvesting again tags stored sessions that still have logs, so planner
sessions then leave the default report.

`report --since YYYY-MM-DD` keeps attempts that started, and timings recorded, on or after that
UTC date. `report` refuses any other option or value with a usage line and exit 2.

Codex logs its plan limits, so harvest stores on the attempt `quota`: the highest `used_percent`
per `window_minutes` that the session saw. When the selected attempts have any, `report` adds a
`quota` section with `peak_used_percent` per provider and window length. The percent is the
account's level, including use by other sessions and projects, so it is never summed and never
enters `cost_usd`. Claude session logs carry no plan quota.

## Store directory override

`RAVDO_TELEMETRY_DIR` moves the bundled `jsonl` project store from `telemetry/` to that
directory, for tests and CI; a relative value is relative to the folder of `ravdo.toml`. It does not
affect other store adapters or the user store, and `telemetry conformance` ignores it. The
harvest import still reads each checkout's own `telemetry/`.

## Known limitations

- With a separate workflow folder, a sandboxed worker cannot write there, so its command timings are
  not recorded and its attempts show no check time.
- With a separate workflow folder, the code's merge messages name no task. `worker finish` and
  `close` record `merged`, but harvest cannot derive `accepted`, the merge's subsystems and hotspots,
  post-merge fixes or `regression`; record `accepted` and `regression` by hand.
- Timings in a worktree removed before a harvest are lost. `worker finish` and `worker close`
  harvest first.
- A worktree on a non-task branch, or with a detached HEAD that `worker launch` did not record, is
  not read. A sandboxed worker's session whose worktree is gone before a harvest is lost.
- A timing whose job name contains `/`, `\`, `~` or `@` is not imported.
- `--since` leaves out attempts with no start time, which includes coordinator slices.
- Timings have no role, so `--role` does not filter the `timing` section.
- A peak quota row covers every window of that length in the selection; it does not list each
  window on its own. A session that starts before `--since` is left out whole.
- A correction typed into the worker's own pane is not counted, and two messages sent before the
  worker removes the handoff's last line count as two rounds. Record `corrections` by hand then.
- A slice that was running when the counts were introduced has no 0 to start from, so its count can
  miss earlier rounds and failures.
- Outcomes belong to the task: when two models worked on it, `suggest` shows them for both.

## Outcomes

`telemetry outcome <ID> <signal> <value>` records one coordinator signal: `check_full`,
`accepted`, `regression`, `handoff_complete` and `human_intervention` take true or false,
`corrections` and `check_failures` a whole number, `escalated_to` a model label and `merged` a commit id (7 to 40
hex digits). Optional flags: `--attempt N` (the nth attempt at the task), `--note TEXT` (up to
200 characters, no `/`, `\`, `~` or `@`) and `--jobs a,b` (failed check job names, only with
`check_full false`). Each record has id `<ID>:<signal>`, so the latest per task and signal wins,
and a `source`: `coordinator` for these, `auto` for derived ones (older stores say `manual` and
`git`, read as the same two).

Two signals are counted, with source `auto`, because only the latest `check_full` is kept and a pass
replaces the failure before it. `worker launch` (or `resume`) starts both at 0 when the task has none.
Once the coordinator records a number, it is kept and counting stops.

- `check_failures`: each `check_full false` adds one. `worker finish` records that itself, with the
  failed jobs, when its full check fails; do not record it again.
- `corrections`: each `worker send` after a complete handoff adds one. An earlier message, such as an
  answer or "continue", is not a correction round.

`accepted` only says that the slice was merged; `telemetry suggest` shows the failed full checks
beside it. A slice without a count, such as one from before the counts existed, is unknown, not clean.

Every harvest, `<ID>` or `--all`, derives outcomes from the base branch for every task with a
stored or harvested attempt or a stored outcome (and for `<ID>` itself), whether or not its
sessions still exist. So the harvest that `worker finish` and `worker close` run also updates an
older task when a fix for it has reached the base branch. The ID limits only which sessions are
recorded as attempts.

The base branch is `[telemetry] base_branch`, else `[policy] base_branch`, else the repository's
default branch. When git does not know it, or none can be found, harvest warns on stderr, derives
nothing from its history and still exits 0; harvest again after fixing the setting. `accepted`
is true once a merge or done subject names the task (`[telemetry] merge_subject`,
`done_subject`). The first first-parent merge subject naming it gives `merged` (its commit id),
`merge_subsystems` (subsystem labels) and `merge_hotspots` (hotspot count, both against the
merge's first parent), `post_merge_fixes` (later commits whose subject names the task and
matches `[telemetry] fix_subject`, default `\bfix(e[sd]|up)?\b`) and `regression` (fixes above
0). An unmerged task gets none of these. Derived records hold commit ids, counts and labels,
never paths, and never replace a coordinator record; an unchanged value is not rewritten.

## Conformance

Run `.ravdo/ravdo telemetry conformance [name|path]`. Omit the argument to test the selected
store. It creates and removes a fresh scratch project and exercises the executable through
the normal selector. Tests cover capabilities, read-only loads, append, duplicate no-op,
latest-id-wins, collection isolation, invalid input and unknown verbs.
`tests/test_telemetry_store.py` gates JSONL in process and as an executable and an independent
synthetic snapshot store. It also verifies harvest/report/outcome/check/test integration,
privacy preservation, selection precedence, malformed results and nonfatal timing failures.

## Slices the coordinator does itself

A slice done inline on the main branch has no worker session to harvest. Record it with
`.ravdo/ravdo telemetry coordinator <ID> [--seconds N]`: one attempt `coordinator:<ID>` with
`provider` and `source` `coordinator`, the task's category and size, no tokens, and the duration
if given; plus `accepted = true` with source `coordinator` unless an `accepted` outcome already
exists (a hand-set or derived one is kept). Run it again to update the duration. Marking a task
Done (`backlog task edit <ID> -s Done`) with no telemetry attempt on record prints this command as a
reminder; the edit still succeeds. A slice already recorded this way stays quiet. `report`
lists it under provider `coordinator`. `telemetry suggest` excludes every record whose `source`
is `coordinator`, so no model pick is learned from slices where no worker ran; the other
outcomes (`corrections`, `check_full`) still go through `telemetry outcome`.

## User store and sharing

`ravdo telemetry share [--yes]` copies this project's records (attempts, outcomes, timings, read
through the selected store) into a per-user store, so a new project starts with what your other
projects learned. The store is `~/.local/share/ravdo/telemetry/`; `RAVDO_TELEMETRY_HOME`
overrides the directory. It uses the bundled JSONL layout (`attempts.jsonl`, `outcomes.jsonl`,
`timings.jsonl`). Nothing is uploaded: the command only writes local files.

Each copied record keeps its fields and gains `source_id` (the original id), a `tags` object
(`project` from `project.name`, `kind` from `project.kind`, `stack` from `project.stack`; the
record's own `kind` field is untouched) and the id `<project>:<original id>`, so outcome ids that
repeat across projects stay apart. Sharing is idempotent: a second run writes nothing, and a
changed record replaces its earlier copy (latest wins).

`[telemetry] share` decides who triggers it: `ask` (default) prompts with the record count, and a
declined or non-interactive run exits 1 unless `--yes` is given; `auto` shares without asking and
`worker finish`/`worker close` run it right after harvest; `never` refuses (exit 1, `--yes`
does not override). Any other value is a usage error (exit 2).
