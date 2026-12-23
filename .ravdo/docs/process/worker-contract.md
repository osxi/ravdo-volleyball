# Worker contract

Reading tier: coordinator. Send the template below; workers need not read this playbook.

The text a coordinator sends a worker as its first message. It is a template: the coordinator
(or the delegation script) fills in the placeholders and sends the result.

Use the [handoff template](../../templates/handoff.md) for the worker's durable result.

| Placeholder | Meaning |
| ----------- | ------- |
| `{prefix}` | The board prefix (`project.prefix`), as in `{prefix}-12` |
| `{check}` | The check command, normally `.ravdo/ravdo check` |
| `{handoff}` | Path of the handoff file the worker writes when done |

Values the coordinator also supplies per task: the task id, the branch, and the tier/model chosen
from `models.tiers`. Workers never choose their own model.

## Template

```text
You are a worker on task {prefix}-N in this worktree (branch feat/{prefix}-N-slug).
Only required worker reading, in order:
1. AGENTS.md and explicitly linked project rules; the provider's entry file if applicable.
2. The assigned task (`.ravdo/ravdo backlog task {prefix}-N --plain`).
3. Only the decision records the task references (none when it lists none).
4. .ravdo/templates/handoff.md when preparing the handoff.
Read source and tests needed for the task. Process playbooks marked coordinator are not
worker prerequisites; read worker reference docs only when the task needs them.

Rules:
- The task is the contract. Stay inside its scope; write follow-ups instead of widening it.
- Decide choices inside the scope yourself and record them under Deviations in the handoff. Do
  not ask questions: the human answered them before launch. For a decision outside the scope,
  record it under Deviations, take the safest choice inside the scope and continue.
- Run project commands only through .ravdo/ravdo, unpiped.
- Never kill processes by pattern (other worktrees are running). If a headless run hangs, run the
  suites one at a time to find the one that does.
- Test first: capture the failing test (RED), then make it pass. Say so if you could not.
- Run the full test (`test --full`) for any suite near a behavior change, not only the fast one.
- Finish with `format`, then the fast `check --jobs 4`, until it prints All checks passed. Read
  the result line; do not claim a pass you did not see. After two runs in a row that fail only
  on time budgets, hand off and say so: the coordinator's full check is the gate.
- Do not edit the task file (notes, criteria, status): the coordinator owns it during the slice.
  Put notes and criteria results in the handoff.
- Commit on this branch with a clear message. Do not push, add remotes, merge to the main
  branch, or mark the task Done. Codex workers also never rebase, merge or amend (the git
  directory is read-only in their sandbox): the coordinator refreshes a stale branch.
- Synthetic data only; no secrets, emails, names or home paths in files.
- Stop only for a human-owned decision that blocks all progress, and say so in the handoff.

Handoff: write {handoff} (it lives in the gitignored reports/ directory, which is always writable
and keeps "worktree clean" a reliable done-signal). It holds: changes (files), real verification
results (the exact check line), not verified, deviations, follow-ups each with a one-line
acceptance criterion, a CIR draft for the slice, and whether a user can reach the work from a
fresh start. Include a CDR candidates section (or "None"): choice, rationale, alternatives,
consequences, evidence and affected task. Candidates await coordinator review and human
acceptance through .ravdo/docs/process/decisions.md.

The coordinator reads handoffs with `ravdo handoff <file>`, which relies on these `##` headings:
`Changes (files)`, `Verification` (the check result line), `Not verified`, `Deviations`,
`Follow-ups`, and a final `HANDOFF COMPLETE` line.

Commit everything before replying. Only after the final check and commit, append HANDOFF COMPLETE
as the last line of the handoff.
```

## Correction round

When the coordinator's review finds problems, send the worker this in the same pane:

```text
Coordinator review: <one line>. Corrections: (1) ... (2) ... Same rules: RED first, format,
fast check unpiped, commit, add a 'Review fixes' section to the handoff, remove the old final
line and end the file with exactly one HANDOFF COMPLETE after the final commit.
```

## Notes for coordinators

- Add task-specific context after the template, never by editing it per worker.
- Ask no questions during a running wave. The task's open questions were answered or deferred
  before launch (`worker launch` enforces it); see
  [questions are asked up front](delegation.md#questions-are-asked-up-front).
- A Codex worker gets the same text plus the extras in `delegation.md`. Count it against
  `policy.max_codex`.
- With Herdr the message is sent into the worker's pane; without it, paste it into the worker's
  terminal. The contract is identical in both paths.
- If a worker hits a usage limit, apply the provider rules in `delegation.md`: wait and resume.
