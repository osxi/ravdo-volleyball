# ADR template

Run `.ravdo/ravdo records new adr "Title"`. The records tool generates this format with the
next number, current date and configured project prefix. This is a copyable reference to
the built-in template, not a configurable template loader. Fill the generated record;
preserve its generated frontmatter and numbering.

```markdown
---
id: decision-adr-<number>
title: 'ADR-<NNNN>: <Title>'
date: '<YYYY-MM-DD>'
status: proposed
---

# ADR-<NNNN>: <Title>

Status: proposed

**Context.**
**Decision.**
**Alternatives.**
**Consequences.**
**Links.** <prefix>-n
**Acceptance.** Pending human review; record the date, evidence and linked task outcome here.
```

For stack/layers, describe responsibilities and dependency direction. For retroactive
decisions, cite observed evidence and unknown rationale in Context. Replace the task link
and add related records. Keep both status fields aligned. Acceptance is a human decision;
supersede accepted choices instead of rewriting them. After edits run
`.ravdo/ravdo records sync` and `.ravdo/ravdo records check`.
