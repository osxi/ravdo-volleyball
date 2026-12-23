# Handoff template

Write to the coordinator-supplied path under gitignored `reports/`; never force-add it.
Fill every section with facts or an explicit “None”. The coordinator supplies the standing
rules from the [worker contract](../docs/process/worker-contract.md); workers need not read
that coordinator playbook separately. Keep this file within `docs_budget.handoff` words.

```markdown
# <task-id>: <slice title>

## Changes (files)
<Paths, changes, and user outcome.>

## Verification
<Exact commands, exit status, actual check result line. RED then GREEN evidence;
say explicitly if RED was not captured. Include relevant full suites.>

## Not verified
<Missing human, visual, runtime or integration checks and why.>

## Deviations
<Choices made within scope, differences from the plan and reasons.>

## Follow-ups
<An edge case is a line under `## Known limitations` in the owning doc (add the section if
missing), not a task. A follow-up is only for real user impact or the security boundary. If the
owning doc is outside your scope, put the line under Deviations for the coordinator.
One bullet per follow-up, which `ravdo followups <handoff>` files as a task. Replace the example
bullet with real follow-ups, or write "None.". `why:` is required: `user` or `security`.
`criterion:` may repeat; `labels:` and `type:` (feature by default, bug, chore, spike, docs,
human) are optional. Each task's description names the `# <task-id>` heading.>
- [PRC-040] Title | criterion: one observable result | milestone: m-4 | why: user | labels: P3

## CDR candidates
<Each choice, rationale, alternatives, consequences, evidence and affected task; or None.
The coordinator promotes or dismisses each with a reason. Promotion is a proposed ADR/CDR,
not human acceptance.>

## CIR draft
<`Not needed.`, or `Needed: <reason>` and the filled CIR template body (coordinator assigns number
and integration notes). Needed only if the work departed from its task or a decision in a way that
matters, taught something surprising or ruled out an approach, accepted a risk or an important
unverified result, or was a migration, release or incident.>

## Fresh-start reachability
<Normal entry path, or the blocker and follow-up that makes it reachable.>

## Commit
<Committed revision and message.>
```

Only after final format, successful fast check and commit, append `HANDOFF COMPLETE` as the
final line. A blocked handoff must state the human decision needed and not claim completion.
For corrections remove the old marker, add `Review fixes`, and restore exactly one final
marker after the new final check and commit.
