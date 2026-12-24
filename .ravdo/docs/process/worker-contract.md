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
- An edge case is a line under `## Known limitations` in the owning doc (add the section if
  missing), not a task. A follow-up is only for real user impact or the security boundary.
- Decide choices inside the scope yourself and record them under Deviations in the handoff. Do
  not ask questions: the human answered them before launch. For a decision outside the scope,
  record it under Deviations, take the safest choice inside the scope and continue.
- Run project commands only through .ravdo/ravdo, unpiped.
- Never kill processes by pattern (other worktrees are running). If a headless run hangs, run the
  suites one at a time to find the one that does.
- Test first: capture the failing test (RED), then make it pass. Say so if you could not.
- Run the full test (`test --full`) for any suite near a behavior change, not only the fast one.
- Finish with `format`, then the fast `check --jobs 4`, until its last line is `All checks passed.`
  or starts with `Checks passed;`. Hand off with either and copy the line into the handoff. The
  second names jobs that did nothing: fix that first only when your change is the cause. Read the
  result line; do not claim a pass you did not see. After two runs in a row that fail only on time
  budgets, hand off and say so: the coordinator's full check is the gate.
- Do not edit the task file (notes, criteria, status): the coordinator owns it during the slice.
  Put notes and criteria results in the handoff.
- Commit on this branch with a clear message, staging files by path (never `git add -A`). Do not push, add remotes, merge to the main
  branch, or mark the task Done. Codex workers also never rebase, merge or amend (the git
  directory is read-only in their sandbox): the coordinator refreshes a stale branch. A Codex
  worker does not commit either: it leaves its changes uncommitted, and the coordinator reads
  the diff and commits.
- Synthetic data only; no secrets, emails, names or home paths in files.
- Stop only for a human-owned decision that blocks all progress, and say so in the handoff.

Handoff: write {handoff} (it lives in the gitignored reports/ directory, which is always writable
and keeps "worktree clean" a reliable done-signal). It holds: changes (files), real verification
results (the exact check line), not verified, deviations, follow-ups each with a one-line
acceptance criterion and `why: user` or `why: security`, a CIR draft or `Not needed.`, and whether
a user can reach the work from a fresh start. Include a CDR candidates section (or "None"): choice, rationale, alternatives,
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
- A worker in ravdo's OS sandbox gets extra lines: HEAD is detached on purpose, there is no network, and
  the task text is in `reports/`. See [worker sandbox](worker-sandbox.md).
- With a separate workflow repository a worker gets extra lines: where the board and records are, that
  it only reads them, and to leave the task id and the branch name out of commit messages.
- `worker launch` sends the message, into a Herdr pane or to a background process. A worker whose
  process ends with its turn gets one extra line: finish everything, the handoff included, first.
- If a worker hits a usage limit, apply the provider rules in `delegation.md`: wait and resume.
