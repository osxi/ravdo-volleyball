# CIR template

Workers draft this body in their handoff without allocating a number. The coordinator runs
`.ravdo/ravdo records new cir "Title"` when [records.md](../docs/process/records.md) calls for a
CIR and fills the record, including integration notes. The tool generates this built-in format; this reference file
is not loaded as configuration.

```markdown
---
id: doc-cir-<number>
title: 'CIR-<NNNN>: <Title>'
type: other
created_date: '<YYYY-MM-DD>'
---

# CIR-<NNNN>: <Title>

Status: done <YYYY-MM-DD> · Tasks: <prefix>-n · Decisions: ADR/CDR ids · Commits: abc1234

**Scope / outcome.**

**Changes** (significant only).

**Verification** (commands and real results; not verified: ...)

**Deviations.**

**Discoveries and limits.**

**Follow-ups** (task ids).

## Implementation notes (worker)

## Integration notes (coordinator)
```

Replace example links and commit id with real ones. Include exact check results, whether
RED was captured, full suite results, what was not verified, and fresh-start reachability.
Link follow-up tasks instead of hiding unfinished work. Finish with `records sync` and
`records check` through `.ravdo/ravdo`.
