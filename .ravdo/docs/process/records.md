# Records: ADR, CDR, CIR

Reading tier: worker reference (on demand).

Project memory, written with judgment, not ceremony. The bundled Markdown store uses
`docs/records/{adr,cdr,cir}/NNNN-slug.md`
with a generated index (`docs/records/README.md`) and links in Backlog.md (Decisions and Documents
views).

Copyable references for the tool's built-in formats: [ADR](../../templates/adr.md),
[CDR](../../templates/cdr.md), [CIR](../../templates/cir.md). `records new` supplies numbering,
frontmatter, date, project prefix, links and index; these Markdown references are not runtime
configuration. Use the [task](../../templates/task.md) and
[handoff](../../templates/handoff.md) templates manually. Start a project with
[kickoff.md](kickoff.md).

Use [decisions.md](decisions.md) for spikes, planning proposals and human acceptance.
`.ravdo/ravdo records template spike` prints the [spike template](../../templates/spike.md)
with the project prefix for task creation. Proposed ADRs/CDRs appear as waiting on the human
in the index and `ready`; acceptance is recorded in both the record and its task.

- **ADR** (Architecture Decision Record): boundaries, persistence, consequential dependencies.
  Rare. Context, decision, alternatives, consequences.
- **CDR** (Change Decision Record): a design, product, tooling or policy choice someone could
  accidentally undo. Occasional.
- **CIR** (Change Implementation Record): one per meaningful *completed* slice: scope, changes,
  verification with real results, what was NOT verified, deviations, follow-ups (as task ids).

Investigation findings live in research notes under `docs/research/` (see
[kickoff.md](kickoff.md)). A record cites its research note by path instead of repeating the
findings, so the evidence is written once.

Create with `.ravdo/ravdo records new <adr|cdr|cir> "Title"`; `records check` runs inside `check`
and `records sync` rebuilds the index and the Backlog links. After editing a record's status,
use `.ravdo/ravdo records sync --check` to rebuild and validate in one command; commit the
record and generated changes together. Accepted records are authoritative:
supersede (new record + `superseded by ADR-NNNN` in the old one), never rewrite. Never fabricate
verification. Workers draft CIRs in their handoff; the coordinator numbers and commits them with
`## Integration notes (coordinator)`.

## Selecting a store

Markdown remains the default. Set `[records] store = "name"` to select
`ravdo-records-name` from the project plugin directory, bundled plugins, then PATH;
or use an executable path relative to the project root. A missing selection fails without
fallback. Public `records`, internal `check`, `ready`, and scaffold sync all use this store.
Doctor reports the selection and executable health without invoking it.

Run `.ravdo/ravdo records conformance [name|path]` in a fresh synthetic scratch project.
The same suite gates the bundled executable and an independent JSON fixture in
`tests/test_records_store.py`. It includes the RV-59 shared checks, per-kind numbering,
concurrent creates, statuses, read-only calls, sync idempotence and board views.

## Records profile (protocol 1)

Use ADR-0007's shared transport: one executable call per verb, JSON object on stdin and
stdout, root working directory, `RAVDO_ROOT`, `RAVDO_PROTOCOL` and temporary resolved
`RAVDO_CONFIG`. Capabilities are negotiated before domain calls. Calls time out after
120 seconds with shared child cleanup. Unknown result fields are ignored.

| Verb and arguments | Input object | Result object |
| --- | --- | --- |
| `capabilities` | `{}` | `protocol: 1`, `name: string`, `verbs: string[]` containing all six verbs; optional `index: relative path` |
| `list [adr\|cdr\|cir]` | `{}` | `records: metadata[]`, optionally filtered by kind |
| `get <id>` | `{}` | `record: metadata` plus `body: string`; missing id fails with `not-found` |
| `create` | `kind`, nonempty single-line `title`; optional `body`, `date`, `prefix`, `status` strings | `record: metadata` plus `body: string` |
| `validate` | `{}` | `problems: string[]`, including stale store index and invalid content |
| `sync` | `{}` | `changes: nonnegative integer`; optional `index: relative path`, `created: relative path[]` |

Metadata has `kind` (`adr`, `cdr`, `cir`), positive integer `number`, `id`
(`decision-adr-N`, `decision-cdr-N`, `doc-cir-N`), nonempty `title`, `date` string and
`status`. ADR/CDR statuses are `proposed`, `accepted`, `superseded`, `deprecated`,
`rejected`; CIR status is the empty string. New decisions default to proposed, CIRs to
empty status, dates to today, and bodies to the store's scaffold when omitted. Supplied
bodies round-trip exactly. Numbers start at one independently per kind; creates allocate
the next number atomically under concurrent writers. Reads never mutate; invalid creates
and unknown verbs fail without mutation. Non-idempotent writes are never retried by the host.

`path` is optional metadata, a project-relative readable Markdown view. Stores without it
need only return metadata and body: the host builds disposable board copies in
`reports/records/`, then uses the board's existing `records-sync` contract. These copies are
generated views, not canonical records. `sync` converges the store index and board views;
`check` reports staleness without repairing it. The board schema is unchanged. Proposed
decisions appear in `ready` by metadata, even when no local canonical file exists.

The bundled implementation keeps existing filenames, frontmatter, index text and tracker
symlinks. It publishes complete new records atomically under a project `.records.lock`
directory, with a 30-second bounded wait; an interrupted lock needs manual inspection.
The optional capabilities index lets install preserve an existing index without assuming
the store's layout. No new dependencies are required.
