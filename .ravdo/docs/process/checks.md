# Wording, changelog and hotspot checks

Reading tier: worker reference (on demand).

These framework checks run before the project's parallel jobs in `ravdo check`.
They also have standalone commands: `.ravdo/ravdo spelling` and `.ravdo/ravdo hotspots`.

```toml
[project]
spelling = "en-US"  # default: "off"

[spelling]
scan_dirs = ["src", "docs"]  # default: ["."]
exclude = ["docs/vendor/*", "**/*.snap"]  # default: []

[spelling.words]  # British word = American word; default: none
programme = "program"  # spelling-ok

[hotspots.files]
"src/entry.py" = 250
```

The spelling check uses the explicit British-to-US word pairs in
`lib/ravdo/spelling.py`. It is a bounded wording lint, not a dictionary of all English
words. Matching ignores case and requires a nonletter boundary, so it also catches
words separated by underscores or hyphens. It checks file basenames and UTF-8 text
in git-tracked and untracked, unignored files under `scan_dirs`. Directory paths
are relative to the project root. Binary content and symbolic links are skipped.

`docs/records/` and `backlog/` are exempt, including their file names: historical
records and task quotations should remain intact. A line containing `spelling-ok`
is exempt, for example a fixture or a quoted external identifier. File names have
no inline exemption. Diagnostics show `file:line: word -> replacement`; line 0
identifies a file name. The check is added only when `project.spelling = "en-US"`.

`spelling.words` adds pairs to the bundled list; a pair for a bundled word replaces its
suggestion. A word is ASCII letters, with spaces, hyphens or apostrophes only inside it;
list each form (plural, past tense) you want found. In the root `ravdo.toml` only the
bundled words apply, so the table does not report itself. `spelling.exclude` skips the
contents and names of matching files. Globs match the path from the project root with
Python `fnmatch` rules: `*` also crosses `/` (`vendor/*` covers the whole tree), matching
is case-sensitive, and a leading `**/` also matches at the root. A value of another shape
fails the check with a message.

Hotspot budgets count physical lines, including blank and comment lines. A final
line without a newline counts too. A file exactly at its budget passes; an
oversized file reports its path, line count and budget. Missing or unreadable files
fail, as do budgets that are not nonnegative integers. An empty `hotspots.files`
table adds no step to `check`. Both standalone commands return a nonzero exit code
when they find issues.

## Changelog headings and released sections

`check` also reads `[project] changelog` (default `CHANGELOG.md`), the file `init` and `upgrade`
mark `merge=union` in `.gitattributes`. A union merge keeps both sides of a heading edit without a
conflict, so the `changelog` step fails on:

- a second `## Unreleased` heading (`## [Unreleased]` counts too, in any letter case);
- an Unreleased heading that is not the first `## ` section;
- a `## ` heading with no blank line above it.

A heading is a line that starts with `##` and a space, outside code fences (three or more
backticks or tildes) and HTML comments. Such a line inside one is ordinary text, for these rules
and for the release comparison below. A fence or comment hides headings only when it opens at the
very start of a line and is closed; an indented one, or one on a list item's line, hides none. A
`<!--` later in a line opens nothing. If a fence or comment opened at the start of a line is never
closed, every `## ` line in the file counts as a heading.

Two stray fence or comment markers can pair up and hide a release heading, whose section is then
not compared with its tag. The step fails when every `## <version>` line of a version is inside
such a block and the changelog file in tag `v<version>` or `<version>` has that line, hidden there
or not: remove the stray marker. An example inside a block passes when it names a version with no
tag, or one that also has a visible heading.

The step also fails and names the line when `##<version>` lacks the space after `##`, that
version has no readable section, and its tag's file has the release heading. Restore the space
and keep the heading outside code fences and comments. This requires no acceptance-record entry.

A missing file passes this step (an accepted correction in it fails `acceptance record`, below); a
file that cannot be read as UTF-8 fails.
`changelog = ""` removes the step and, at the next `upgrade --sync-agents` or release upgrade, the
union rule.

`changelog_guard = false` in `[check]` removes only the step: `.gitattributes` keeps `merge=union`
on the changelog, also after `upgrade`, and nothing in the built-in steps then catches a bad merge
of it. Leave the key out, or set `true`, to keep the step. Any other value, such as the text
`"false"`, keeps it too, and the step prints a warning. The key does not change a job of your own
in `[check.extra]`.

A merge can also leave normal headings and put a new entry in a released section: when the release
added a new Unreleased heading above the version, or the entry went at the end of the section. The
step therefore compares each `## <version>` section (`## v1.2.0` and `## [1.2.0]` count too) with
the same section in the git tag `v<version>` or `<version>`, and fails on a non-blank line the tag
does not have, naming the first one. It moves nothing: move each new entry under `## Unreleased`.
Removed lines, blank lines and the heading line itself may differ. A reworded or re-wrapped
released line fails as well, and no setting allows it; a reviewed correction is accepted one
section at a time.

### Accepting a reviewed correction

When a released section has to change on purpose (a wrong fact, a typo), review the edit, then run:

```sh
.ravdo/ravdo changelog accept 1.2.0
```

It prints the lines that differ from the tag and records a hash of the section in
`.ravdo-changelog.json` in the project root, by file path and version. Commit that file with
the changelog. `check` passes the section, and says so, while its non-blank lines match the hash in
order (the heading, blank lines, trailing spaces and line endings do not count). After any other
change, a new late entry included, the section is compared with the tag again, so the accepted
lines fail along with the new ones. Review again and rerun the command, or restore the section.

Before recording, the command refuses malformed headings or a tagged release heading hidden in
a code fence or HTML comment. It names the heading and leaves the record unchanged: repair the
heading first so the section under review ends at the right place.

An entry does not outlive its correction. When the section has no line the tag lacks (the released
text is back, lines were only removed, or the tag now holds the correction), `check` fails and
names the section: delete that version's entry from `.ravdo-changelog.json` and commit the file.
Otherwise the old correction could return and pass unreviewed. The step says this once the headings
pass, and only for a section it can compare: not without a tag that holds it.

An entry for a version the changelog has no `## <version>` section for fails too, once the
headings pass, with or without a tag. Restore the section, or, if it was removed on purpose, delete
the entry and commit the file. Where a line still names the version as its heading would (inside a
code fence or comment, or malformed, such as `##1.2.0` or `### 1.2.0`), the step names that line
instead and does not advise deleting the entry: make it a `## 1.2.0` heading, or reword it if the
section is gone (for a hidden heading of a tagged release, the message above about the stray marker
is the one shown). The sections of entries filed under another changelog path are judged only by a
job for that path.

An entry for a file that is gone fails `check` in its own step, `acceptance record`. The step runs
whenever `.ravdo-changelog.json` exists, also with `changelog_guard = false` or `changelog = ""`,
and needs no job for the file. It takes each path from the project root and names every one that
accepts a version but is no file in the project: a deleted or moved file, a directory, or a path
that is absolute or has `..` in it. Restore the file, or, if it was removed or moved on purpose,
delete that path's entry and commit the record. A path with no version under it passes. The step
reads no changelog: it does not compare sections, and it also fails on a record file it cannot use.

The command accepts the whole section as it stands: read every line it prints, so that no late
entry goes in with the correction. It is meant to run after the review, not to quiet a failing
check. It writes nothing when the section has no line the tag lacks, when no tag holds the section,
or while the headings fail. In the first case, if the record still has an entry for the section, it
names that entry to delete. `check` fails on a record file it cannot use, such as one with merge
conflict markers: resolve it, or restore it and accept again.

A delegated worker does not decide this alone: `worker approve` escalates the command, and the
shipped Claude worker settings refuse it, or prompt with `sandbox = "off"`
([worker approvals](worker-approvals.md)). Review
the section before answering yes, and review any change to `.ravdo-changelog.json` before
merging a branch: `worker finish` stops on such a branch until it gets `--changelog-reviewed`
([delegation](delegation.md#integration)).

The tag is what makes a section released:

- Tag the release commit before merging anything else. An entry merged before the tag was made is
  part of the tagged file and passes.
- A section with no tag that holds it is not compared; the step passes, with a note when that is
  the newest version section. A clone without tags (a shallow CI checkout) compares nothing.

After fixing the headings, check that each entry is in the right release section: without a tag
the step cannot tell.

### Another changelog file

To guard a file besides `[project] changelog`, give the guard script its own job. Check jobs run
in the project root, and the script reads `.ravdo-changelog.json` from the directory it runs in,
so do not change directory in the job:

```toml
[check.extra]
notes = "python3 .ravdo/lib/ravdo/changelog_check.py docs/NOTES.md"
```

Accept a reviewed correction in that file with `--file`, then commit it with the record:

```sh
.ravdo/ravdo changelog accept 1.2.0 --file docs/NOTES.md
```

The path is relative to the project root (an absolute path inside it works too), and `ravdo.toml`
need not name the file for this command. The failing job prints the command with the file. The
rules above apply to this file too. Its entries sit under its own path in the record, so they
accept nothing in another file.

## Privacy scan

`check` and `.ravdo/ravdo scan` report secrets and personal data as `file:line: possible <kind>`,
without the matched text, because CI logs can be public. An address that may stay goes in
`ravdo.toml`:

```toml
[privacy]
allow_emails = ["<address or @domain>"]
```

An entry matches the end of an address, whatever its case. It does not affect other kinds of finding.
A password or token in a URL reads as an address too; its finding does not name the setting.
A `privacy-ok` comment allows one line, in a file that has comments.

`skip_prefixes` under `[privacy]` leaves out files whose path starts with an entry, such as
`["vendor/"]` for third-party code. Paths count from the repository's root.

With a [separate workflow folder](plugins.md#separate-workflow-folder) the scan reads that
repository's files too, committed or not, except ignored ones. The same `[privacy]` settings apply:
a `skip_prefixes` entry counts from the root of each repository, so a file is treated the same
before and after a switch, and `docs/` also skips the records there. A finding starts with the
workflow folder: `<workflow folder>/<file>:<line>: possible <kind>`. The scan fails with `cannot scan
the workflow folder` and the reason when the folder is not the root of a git repository of its own,
or git cannot list its files. A missing folder stops `check` and `scan` before that, with the message
about the link.

A finding does not end the check: the other steps and jobs run and report first, then `check` fails
with `FAILED: privacy scan`. A later quick step or a `format_check`, `format` or `lint` failure
still ends it as usual.

## Format and lint first

The jobs run in two stages. `format_check`, `format` and `lint` go first; `test` and every other job
start only when those all pass. A failure there ends the check: it prints `not run:` with the jobs
it left out. `--jobs` caps each stage.

`check` never changes files, so it does not run `[commands] format`. Set `format_check` to the
command that fails on an unformatted file and `check` runs it without listing it in `[check] jobs`:

```toml
[commands]
format = "ruff format ."
format_check = "ruff format --check ."
```

A `format` you list yourself in `[check] jobs` or `[check.extra]` is run in the first stage too.

## The result line

The last line of a check that exits 0 is one of these:

- `All checks passed.` Every job ran something.
- `Checks passed; not configured: lint, test.` The named jobs did nothing: they have no command, or
  the command found no tool to run. `nothing to check: lint` means there was no file for the tool,
  and `no tests ran: test` that the test command collected none.

The second line is a pass too: a project without tests is not red, and a worker may hand off with it
unless its own change is why a job is named. For the project's owner it is a list of what `check`
does not cover yet.

A command says that it did nothing by exiting 0 with this as the last line of its output (stdout or
stderr):

```text
ravdo-skip: not configured: my-tool: no linter in this project
```

The first part is the reason, in lowercase letters and spaces: the result line groups the jobs by it.
The rest is the detail shown beside the job. The preset helpers print this line, and a command of
your own can. It never hides a failure: a job with a nonzero exit fails whatever it printed. It is a
line and not an exit code because a helper ends with the exit status of the real tool, which may use
any number.

## Sharing CPUs

Workers share one machine. While a check runs its second stage it holds a share of the CPUs; when
two or more checks of the same user hold one, each sets `RAVDO_JOBS` for its jobs to the CPUs
divided by the number of checks, rounded up, and says so:

```text
4 CPUs shared by 3 checks: RAVDO_JOBS=2
```

A smaller `--jobs` or `RAVDO_JOBS` of your own is kept. A check alone changes nothing, and no check
ever waits for another. Only a test command that reads `RAVDO_JOBS` is slowed down, so make yours
read it.

A share is a kernel lock (`flock`) on a file in `/tmp/ravdo-cpu-<user id>`, so it ends with the
check however that ends: success, a job timeout, a killed process or a reboot. The files stay and
count only while locked; do not delete them while a check runs. `RAVDO_CPU_DIR` names another
directory, or `off`. When the directory cannot be used, `check` says `cpu share: off` and runs
unshared.

## Suite time limits

Off unless `[check.suite_limit]` is set. It caps the seconds the whole `test` job may take:

```toml
[check.suite_limit]
fast = 120   # check
full = 300   # check --full (test_full)
```

Either key may be left out. A run over its limit fails (`FAILED: suite limit`) only when the run
was uncontended, because a busy or slower machine says nothing about the suite. Otherwise the line
says why it was not failed, and the check passes. A run is judged only when all of these hold:

- the `CI` environment variable is unset or empty: a hosted runner can be slow while idle;
- the `test` job had every CPU: no share taken by another check, and no `--jobs` or `RAVDO_JOBS`
  below the CPU count;
- other processes used at most 10% of the machine's CPU time while the second stage ran. `check`
  reads the machine's busy time (virtual machine steal included) from `/proc/stat` and takes away
  its own and its jobs'. A system without `/proc/stat`, macOS included, is never judged.

`--no-time-budgets` does not touch these limits; it is for the per-test budgets below.

## Per-test time budgets

Off unless `[check.time_budget]` is set:

```toml
[check.time_budget]
fast = 2                           # seconds a test may take in the fast tier
hard = 10                          # optional: over this fails at once
exceptions = "tests/full-only.toml"  # optional: full-only tests
```

The exceptions file maps a test id to a one-line reason, with the id in quotes:

```toml
"tests.test_server.BootTest.test_cold_start" = "boots a real server"
```

A test over `fast` warns; if the previous recorded fast run had the same test over `fast` too, the
check fails (`FAILED: time budget`). Over `hard` fails on the first run. A listed test is skipped in
the fast tier and runs under `--full`, where no limit applies. Every `check` fails on an entry with
no one-line reason or one that names a test the run did not report.

`check --no-time-budgets` skips the two limits, for slower hosted machines, and leaves the record
alone. Listed tests stay skipped and the exceptions are still validated.

### What the test command must do

ravdo runs no test itself, so the command behind `[commands] test` (and `test_full`) does its part:

- When `RAVDO_TEST_TIMES` is set, append one JSON line to that file for every test it discovers:
  `{"test": "<id>", "secs": 0.12}`, with `"secs": null` for a test it did not run. Skipped tests
  must be listed too, or an exception naming one counts as unknown.
- When `RAVDO_SKIP_TESTS` is set, it names a file with one test id per line: do not run those.
- Remove both variables from the environment of the tests it starts, so a test that runs ravdo or a
  nested test run does not write into the outer report.

`check` sets both on its `test` job (the second only on fast runs) through the command string, so
any check runner passes them on. `ravdo test` sets only the skip list. A command that writes no
times fails the check. Times are judged only when the `test` job passes.

The `python` preset's `test` command already does all of this, with pytest or unittest, under uv
or not: `python-tool` runs `budget_runner.py` for unittest, and for pytest when either variable is
set. Its test ids are the runner's own, `tests/test_server.py::BootTest::test_cold_start` under pytest and
`tests.test_server.BootTest.test_cold_start` under unittest.

The times of the last fast run are kept in `reports/check/test-times.json` (ignored by git), so a
fresh worktree starts with warnings only.

## Agent-facing document budgets

`check` always runs `docs-budget` before project jobs. Run `.ravdo/ravdo docs-budget`
alone for a concise result. Limits count whitespace-separated words, including Markdown
and frontmatter; equality passes. Overruns and invalid limits fail with a diagnostic
showing the document, actual count, category and budget. Defaults:

```toml
[docs_budget]
entry = 1200
handoff = 1500
cir = 1200
task_description = 1500
```

Entry means each root `AGENTS.md` and `CLAUDE.md`, including project-owned content.
Handoffs are `reports/**/*handoff*.md`, even though reports are gitignored; use that
filename convention for coordinator-supplied handoff paths. Other diagnostics are excluded.
CIRs are `docs/records/cir/*.md`. Missing documents and symbolic links are skipped;
unreadable existing documents, non-UTF-8 ones included, fail. One exception: when
`[project] agents` omits claude, a non-UTF-8 `CLAUDE.md` without a ravdo begin marker is
skipped. A readable `CLAUDE.md` still counts.

Task descriptions use the normalized board backend's `body` field, including drafts, archived
and completed tasks. This may include task sections beyond the description depending on the
backend. A backend failure fails the lint too.
All four limits must be nonnegative integers; zero permits only empty text. Override a
limit in `ravdo.toml` when the project needs a different budget, keeping worker entry docs
short and moving coordinator instructions into their marked playbooks.

**Documents that already exist.** `.ravdo/ravdo docs-budget --baseline` writes the word count of
every CIR and task description now over budget to `.ravdo-docs-budget.json` in the project root;
commit that file. A listed document passes while it has no more words than recorded; an unlisted
one must fit the budget. Entry docs and handoffs are never listed. Running the command again
replaces the file from what is over budget then: it drops entries that now fit, and also accepts
new or grown ones, printing each, so review the diff. It writes nothing when a record or task
cannot be read. `check` only reads the file, and fails when it cannot use it. It names the command
when there is no file yet or a listed document grew, not for an unlisted one beside a file.

## Known limitations

- Time budgets and suite limits cover only the job named `test`.
- Only the last line of a job's output counts as its skip line. A command that joins several tools is
  named when the last one skipped, even if the others ran, and not when only an earlier one skipped.
- The docs-budget baseline compares word counts by CIR number or task id: a rewrite that is no
  longer passes, and a renumbered document loses its entry.
- Without `format_check` (an existing project, or the `generic` preset), `check` does not see
  format. The bundled stack presets set it or cover it with `lint` (`presets.md`, "Format check").
- The first check to start keeps its wider `RAVDO_JOBS` when others arrive, and the rounding up
  can put a little more work on the machine than it has CPUs.
- `ravdo test` takes no share and is not limited; checks do not see it, except as other load.
- A check killed with SIGKILL releases its share, but the jobs it started keep running.
- Checks in sandboxes with a private `/tmp`, or of another user, do not see each other.
- Suite limits see CPU load only: slow disk or network can fail an otherwise idle run. A job's
  process that outlives its parent counts as other load, so that run is not judged.
- Canceling or timing out a check finds a job's own-session children through their parents. It misses
  one whose parent had already exited, or one started while the job was being killed.
- Without `/proc` (macOS), the process list comes from `ps`. Where `ps` is missing or blocked, cancel
  and timeout reach only the job's process group, and `check conformance` fails its timeout check
  because it cannot tell whether the child is still alive.
- A test skipped, or not run, in one fast run drops from the record, so its next overrun only warns.
- A failed budget still records its times, so rerunning a check that warned fails if the test is
  still slow. Two runs in a row on a busy machine can fail a test that is fast enough elsewhere.
- After the markers that hid a heading are removed, an older tagged version whose tag file still hides
  its heading is not compared, and `check` does not say so.
- A changelog moved since its release tag is not compared for sections no tag holds at the new path.
- When a job changes directory before it runs `changelog_check.py`, the accept command in the failure
  hint can be wrong. Run the script from the project root.
- `worker close` does not mention a `.ravdo-changelog.json` change in a branch you merged by hand.
- The spelling lint does not recognize proper names or URLs (a surname "Grey", for example): mark  <!-- spelling-ok -->
  the line `spelling-ok`, or exclude the file.
