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
- **CIR** (Change Implementation Record): only for *completed* work that holds what a reader cannot
  find elsewhere: it departed from its task or a decision in a way that matters, taught something
  surprising or ruled out an approach, accepted a risk or an important unverified result, or was a
  migration, release or incident. Otherwise the task's Final Summary says in two or three lines
  what shipped, the merge commit, how it was checked and what was not verified. Decisions still get
  a CDR or ADR.

Investigation findings live in research notes under `docs/research/` (see
[kickoff.md](kickoff.md)). A record cites its research note by path instead of repeating the
findings, so the evidence is written once.

Create with `.ravdo/ravdo records new <adr|cdr|cir> "Title"`; for a CIR add
`--from-handoff <file>` to seed the body from the handoff's `## CIR draft` section, wrapped in
the numbered title heading and trailing worker/coordinator notes headings. A leading `# ` title
heading in the draft is dropped before seeding; the store supplies the numbered title.
`records check` runs inside `check`
and `records sync` rebuilds the index and the Backlog links. After editing a record's status,
use `.ravdo/ravdo records sync --check` to rebuild and validate in one command; commit the
record and the index together (git ignores the links). Accepted records are authoritative:
supersede (new record + `superseded by ADR-NNNN` in the old one), never rewrite. Never fabricate
verification. Workers say in their handoff whether a CIR is needed and draft it; the coordinator
numbers and commits it with `## Integration notes (coordinator)`. `--from-handoff` refuses a draft
that says `Not needed`.

## Links in the Backlog.md CLI

The bundled board shows each record through a symbolic link in `backlog/decisions/` (ADR, CDR) or
`backlog/docs/` (CIR). The links are made locally and git does not track them:

- **Making them.** `ravdo backlog` and `ravdo doctor` first make the ones that are missing, without a
  message; `records sync`, `worker finish`, `close` and `commit` also correct stale ones. A clone, a new
  worktree or a pull therefore needs no step. Where the board can only be read, as for some
  sandboxed workers, nothing is made and nothing fails.
- **Checking them.** `records check` passes when links are missing. It fails on a stale one: a link to
  the wrong file, or to a record that is gone. `records sync` corrects it.
- **Your own files** in these folders stay visible to git. The managed `.gitignore` block names only
  `decision-adr-N - *.md`, `decision-cdr-N - *.md` and `doc-cir-N - *.md`; Backlog.md calls its own
  files `decision-N` and `doc-N`. Do not use ravdo's three names for a file: git would ignore it, so
  `records check` fails and asks you to rename it. One that git already tracks stays tracked.
- **Older branches.** `upgrade` takes the links out of git. A branch from before that can bring some
  back: `worker finish` leaves them out of the merge, and after a merge by hand `worker commit` or
  `close` takes them out again.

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
stdout, root working directory, `RAVDO_ROOT`, `RAVDO_CODE_ROOT`, `RAVDO_PROTOCOL` and temporary
resolved `RAVDO_CONFIG`. The root is the [workflow folder](plugins.md#separate-workflow-folder) when
the project has a separate one, and record paths are relative to it. Capabilities are negotiated
before domain calls. Calls time out after 120 seconds with shared child cleanup. Unknown result
fields are ignored.

| Verb and arguments | Input object | Result object |
| --- | --- | --- |
| `capabilities` | `{}` | `protocol: 1`, `name: string`, `verbs: string[]` containing all six verbs; optional `index: relative path`; optional `paths: relative path[]` (the records' files, committed by `worker finish`, `close` and `commit`; default `["docs/records"]`; conformance fails an absolute, `..` or backslash path) |
| `list [adr\|cdr\|cir]` | `{}` | `records: metadata[]`, optionally filtered by kind |
| `get <id>` | `{}` | `record: metadata` plus `body: string`; missing id fails with `not-found` |
| `create` | `kind`, nonempty single-line `title`; optional `body`, `date`, `prefix`, `status`, `cir_draft` strings | `record: metadata` plus `body: string` |
| `validate` | `{}` | `problems: string[]`, including stale store index and invalid content |
| `sync` | `{}` | `changes: nonnegative integer`; optional `index: relative path`, `created: relative path[]` |

Metadata has `kind` (`adr`, `cdr`, `cir`), positive integer `number`, `id`
(`decision-adr-N`, `decision-cdr-N`, `doc-cir-N`), nonempty `title`, `date` string and
`status`. ADR/CDR statuses are `proposed`, `accepted`, `superseded`, `deprecated`,
`rejected`; CIR status is the empty string. New decisions default to proposed, CIRs to
empty status, dates to today, and bodies to the store's scaffold when omitted. Supplied
bodies round-trip exactly. `cir_draft` is an alternative to `body`, valid only for CIRs:
the store trims surrounding whitespace and wraps the draft in `# CIR-NNNN: Title`, a blank
line, and trailing `## Implementation notes (worker)` and `## Integration notes (coordinator)`
headings separated by blank lines. Stores must support this create field for `--from-handoff`.
Numbers start at one independently per kind; creates allocate
the next number atomically under concurrent writers. Reads never mutate; invalid creates
and unknown verbs fail without mutation. Non-idempotent writes are never retried by the host.

`path` is optional metadata, a project-relative readable Markdown view. Stores without it
need only return metadata and body: the host builds disposable board copies in
`reports/records/`, then uses the board's existing `records-sync` contract. These copies are
generated views, not canonical records. `sync` converges the store index and board views;
`check` reports staleness without repairing it; a missing view or link is not stale, so a fresh clone passes `check` before `sync`. The board schema is unchanged. Proposed
decisions appear in `ready` by metadata, even when no local canonical file exists.

The bundled implementation keeps existing filenames, frontmatter, index text and tracker
symlinks. It publishes complete new records atomically under a project `.records.lock`
directory (ignored by the managed `.gitignore` block), with a 30-second bounded wait; an
interrupted lock needs manual inspection.
The optional capabilities index lets install preserve an existing index without assuming
the store's layout. No new dependencies are required.

## Known limitations

- After a pull or checkout that renames or removes a record, its old link is stale and `check` fails
  until `.ravdo/ravdo records sync`.
- `worker refresh` rebases without leaving links out. When a branch from before the upgrade renamed a
  record's link, it reports a conflict and undoes the rebase. `worker finish` can still merge that
  branch; to refresh it, rebase by hand in its worktree and `git rm` the link when git stops.
- Changing `[board] backend` to `backlog-md` in an installed project does not add the ignore lines
  until the next `upgrade` (or `upgrade --sync-agents`). Until then only `records sync` makes links,
  and git shows them as new.
- The spelling check skips `docs/records` and `backlog` by name. Records a store keeps elsewhere are
  checked like any other file.
