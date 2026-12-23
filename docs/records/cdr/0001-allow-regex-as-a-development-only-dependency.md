---
id: decision-cdr-1
title: 'CDR-0001: Allow regex as a development-only dependency'
date: '2026-12-23'
status: accepted
---

# CDR-0001: Allow regex as a development-only dependency

Status: accepted

**Context.** gdtoolkit, the lint and format tool, needs `regex`. Its license is "Apache-2.0 AND
CNRI-Python". CNRI-Python is an old permissive license that is not on the project's allowlist.

**Decision.** Allow `regex` only, and only as a development tool that `.ravdo/ravdo setup`
downloads. It is never committed or shipped with the game. The allowlist stays unchanged, so any
other CNRI-Python package still needs its own decision.

**Alternatives.** Dropping gdtoolkit would leave the project without automatic linting and
formatting.

**Consequences.** `CREDITS.md` lists the package and its license. Builds must leave out `.venv/`.

**Links.** RV-2, ADR-0001

**Acceptance.** Accepted by the human on 2026-12-23, answering the question raised in RV-2.
