# Wave

Reading tier: coordinator.

A wave is one round of parallel work: pick, approve, launch, watch, review, then
[integrate](integration.md). Durable state lives on the board, in records, handoffs and
telemetry, so a wave can resume after a context clear.

## 1. Pick

- `.ravdo/ravdo doctor`, then `.ravdo/ravdo ready`. Read each candidate with
  `.ravdo/ravdo backlog task <ID> --plain`. Skip `lane-human` tasks and anything waiting on
  a `needs-decision` label or a proposed record.
- Check the [gates](gates.md#when-a-gate-is-due) before choosing user-facing slices.
- Choose disjoint slices: no shared files, no two on one hotspot (`hotspots.files`), and
  at most `policy.max_workers` at once. Write shared interfaces into the tasks first.
- Sequence dependent slices into later waves instead of negotiating contracts mid-flight.

## 2. Approve

When `policy.approval_table` is true, show the human this table and wait for the go:

For each slice, run `.ravdo/ravdo telemetry suggest --size M --category CORE` with its size
and roadmap category (optionally `--lane core`). Pre-fill provider, model and effort from
the first ranked row and copy its whole evidence, failures and unknowns included, into the
table. Use `--scope user` to learn from shared histories with the same project kind and stack; project scope is the default.
With no usable history, the evidence says `no history: guideline pick`; review the tier
against the work before proposing it.

| Slice | Tier | Model | Effort | Provider | Evidence | Open questions |
| ----- | ---- | ----- | ------ | -------- | -------- | -------------- |

Take Open questions from `.ravdo/ravdo ready` and ask them in this same confirmation; a slice
with an unanswered one is not launched until the operator answers or defers it
([questions are asked up front](delegation.md#questions-are-asked-up-front)).

Suggest counts distinct project/task slices per provider/model/effort, combining their
sessions' cost and wall time. It backs off from size+category to size to all history when
fewer than three distinct completed slices match. Lane and user kind/stack filters remain
in force during back-off; older records without a lane cannot match `--lane`.
It sorts by first-pass acceptance (accepted with zero recorded corrections), fewer
corrections, higher check-full pass rate, lower API-equivalent cost, then lower wall time.
Missing signals/costs are unknown and sort after known values. Evidence includes sample
counts and the cohort; small samples are evidence for review, not certainty.
Only a slice that passed can land, so read the check-full pass rate with the part after it: how many
counted slices failed a full check first. The cost is the average of the priced slices, with their
number when some have no price. `models` names the versions behind the row's alias, each with its
slices: an old version's record may not hold for the new one. Failures and versions do not rank.

Resolve models from `models.tiers`; flag any `models.ask_first` hit and get its own yes. Do not
spawn before the go, and do not carry one wave's approval to the next. See
[delegation](delegation.md) for tiers and provider rules.

## 3. Launch

1. On the main branch: `.ravdo/ravdo worker launch <N> <slug> <kind> <model> <effort> "<refs>" "<notes>"`.
   It also claims the task, so do not claim it first: `worker resume` refuses a task that is
   already In Progress. If launch prints a `claim on <base>:` line, run that line
   ([claiming after launch](delegation.md#claiming-after-launch)).
2. Arm the monitor with the line it prints (`.ravdo/ravdo worker watch ...`).
3. Tell the human in one line which workers run and on what.

## 4. Watch

Answer questions; never edit a running worker's worktree. A usage limit is a pause. React to
the monitor's BLOCKED, READY, Codex awaiting-commit, dirty-worktree, idle and pane-gone events as in
[delegation](delegation.md#herdr-monitor).

## 5. Review and correct

On READY, read the handoff, the diff and the acceptance criteria; run `.ravdo/ravdo check`
yourself. If something is wrong, send the findings to the same worker with the exact failure.
The worker removes the old marker, adds a `Review fixes` section, re-checks, recommits and
restores one final marker; restart the monitor with the new commit count and `Review fixes`.
`worker send` counts each round in the `corrections` telemetry signal; a number you record replaces
its count. Two failed rounds on one point:
take the fix yourself or escalate the tier, and record it as `escalated_to`.

When the slice is sound, integrate it one at a time following [integration.md](integration.md).
