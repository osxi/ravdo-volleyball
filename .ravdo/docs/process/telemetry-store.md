# Telemetry store adapters

Reading tier: worker reference (on demand).

The optional `[telemetry] store` setting selects the store used by harvest, manual and git
outcomes, reports, command timings and check-job timings. Omit it for bundled `jsonl`.
Set it to a name (`ravdo-telemetry-<name>` in project plugins, bundled plugins, then PATH)
or an executable path relative to the project root. Missing or invalid selections are
errors, with no fallback. Doctor resolves the selection and checks executable health
without calling the adapter. A public telemetry command override does not replace timing
storage inside other bundled commands.

## Protocol 1 profile

Use ADR-0007's shared transport: one process per call in the project root, JSON object on
stdin and exactly one JSON object on stdout, diagnostics on stderr. `RAVDO_ROOT`,
`RAVDO_PROTOCOL=1` and temporary resolved JSON `RAVDO_CONFIG` are supplied by the host.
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
Price lookup prefers the exact model id, then tries the base id after removing a trailing
`-YYYYMMDD` or `-YYYY-MM-DD` session date. Other suffixes remain unpriced.
Each report slice sums the attempts' worker and advisor costs using the current price file,
in both table and JSON output. If any nonzero usage is unpriced, the slice shows `unknown`
instead of a partial total. These are API-equivalent estimates, not subscription charges.
The shipped seed is `.ravdo/data/telemetry_prices.json`. `telemetry prices --apply` writes
`.ravdo/data/telemetry_prices.local.json`, which takes precedence for reports and suggestions.
The local file is gitignored by `*.local.*` and does not dirty the worktree. Upgrade preserves
it even with `--force`; the lock excludes it and installs never copy it from a
release checkout. Upgrade also moves a legacy refresh of the managed seed into the local
file (an existing local file takes precedence). Without a local file, upgraded seed prices
take effect normally. Delete the local file to return to the shipped prices.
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
exists (a hand-set or git-derived one is kept). Run it again to update the duration. `report`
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
