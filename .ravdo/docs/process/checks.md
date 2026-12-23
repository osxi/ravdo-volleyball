# Wording and hotspot checks

Reading tier: worker reference (on demand).

These framework checks run before the project's parallel jobs in `ravdo check`.
They also have standalone commands: `.ravdo/ravdo spelling` and `.ravdo/ravdo hotspots`.

```toml
[project]
spelling = "en-US"  # default: "off"

[spelling]
scan_dirs = ["src", "docs"]  # default: ["."]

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

Hotspot budgets count physical lines, including blank and comment lines. A final
line without a newline counts too. A file exactly at its budget passes; an
oversized file reports its path, line count and budget. Missing or unreadable files
fail, as do budgets that are not nonnegative integers. An empty `hotspots.files`
table adds no step to `check`. Both standalone commands return a nonzero exit code
when they find issues.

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
unreadable existing documents fail. Task descriptions use the normalized board backend's
`body` field, including drafts, archived and completed tasks. This may include task sections
beyond the description depending on the backend. A backend failure fails the lint too.
All four limits must be nonnegative integers; zero permits only empty text. Override a
limit in `ravdo.toml` when the project needs a different budget, keeping worker entry docs
short and moving coordinator instructions into their marked playbooks.
