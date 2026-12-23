# Spike task template

A time-boxed question ending in a proposed record, not a feature. Run
`.ravdo/ravdo records template spike` to print this template with the project prefix.
Fill placeholders and pass the description to `.ravdo/ravdo backlog task create`; use the
configured roadmap category, milestone, priority, size and lane. The board assigns the task id.

```markdown
## Objective
<Resolve one uncertainty for the next planning decision.>

## Question
<One question, options and what evidence would distinguish them.>

## Time box
<Duration and stop condition; at expiry record unknowns without silently extending.>

## Scope
<Evidence gathering and disposable experiments.>

## Out of scope
<Production implementation and unrelated questions.>

## Verification
<Reproducible experiment, evidence paths and relevant checks; report actual results.>

## Record outcome
<Proposed ADR/CDR with findings, recommendation, alternatives, consequences and unknowns.
Link the spike ({prefix}-n), evidence and follow-ups. Human acceptance is a separate step.>
```

Add separate `--ac` values for gathering the named evidence within the time box and producing
the linked proposed record, including an inconclusive outcome if needed. Set `-m <milestone-id>`
and `-l P1,size-S,lane-<configured-lane>` as appropriate. Read back the returned task and run
`.ravdo/ravdo ready`. Use `needs-decision` only when waiting on human judgment.
Follow [decisions.md](../docs/process/decisions.md) for proposal review and acceptance.
