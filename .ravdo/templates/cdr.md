# CDR template

Run `.ravdo/ravdo records new cdr "Title"`. The tool generates this built-in format with
number, date and project prefix. This reference file is not loaded as configuration.
Fill the generated record and preserve its metadata.

```markdown
---
id: decision-cdr-<number>
title: 'CDR-<NNNN>: <Title>'
date: '<YYYY-MM-DD>'
status: proposed
---

# CDR-<NNNN>: <Title>

Status: proposed

**Context.**
**Decision.**
**Consequences.**
**Links.** <prefix>-n
**Acceptance.** Pending human review; record the date, evidence and linked task outcome here.
```

Use for consequential product, process, design or tooling choices. Explain the tradeoff and
link affected tasks and records. Keep both status fields aligned, obtain human acceptance,
then run `.ravdo/ravdo records sync` and `.ravdo/ravdo records check`. Supersede accepted
choices with a new record rather than silently changing them.
