# Human gates

Reading tier: coordinator.

Tests prove rules; only a human proves feel, taste and fit. A pile of unchecked work compounds.
A gate is the point where the work stops and a human tries what was built.

Settings live in `ravdo.toml`: `gates.debt_label` (the label that marks unchecked work) and
`gates.threshold` (how many labelled Done tasks make a gate due). `ravdo ready` prints the debt
count and `HUMAN GATE DUE` when the threshold is reached.

## Debt

Label a task with the debt label when what was not verified (Final Summary or CIR) names feel, look,
readability or anything else a human must judge. The label stays on the task until a human has
covered it at a gate. Only Done tasks count toward the threshold.

## When a gate is due

A gate is due when any of these holds:

1. **Debt**: `gates.threshold` or more Done tasks carry the `gates.debt_label` label, or any one
   Done slice changes something core that a human must feel (the project decides what is core).
2. **Foundation**: the next planned slice builds on something no human has tried.
3. **Fork**: a decision waits on how something behaves (a spike, a `needs-decision` task, or
   a proposed ADR/CDR waiting on the human). Follow [decisions.md](decisions.md).
4. **New ground**: a new mode or flow just became reachable.

`ready` computes the debt count and hints at forks from `needs-decision` tasks and proposed
records. The coordinator checks all four conditions whenever planning the next wave.

## What happens at a gate

- Finish the slices in flight.
- Launch no new user-facing slices. Engineering and tooling that change nothing a user sees may
  continue.
- Create one `[HU-###]` task (the `HU` category in `ravdo.toml`) that holds the checklist.
- Tell the human which conditions made the gate due and which tasks feed it.

## Writing the HU task

For each checklist item give the exact path from a fresh start: the seed or setup, the command,
the board row, and what to look at. Check every path in code first: items have been unreachable as
written. An item the human cannot reach wastes the gate.

Keep items small and concrete: one thing to try, what good looks like, and where to write the
finding.

## Resuming

Work resumes when the human records findings in the HU task. The coordinator then:

1. Triages each finding into a task on the board.
2. Clears the debt label from the tasks the gate covered.
3. Marks the HU task Done.

## Waivers

Only the human can waive a gate. The waiver is recorded in the HU task. The coordinator never
skips or postpones a gate for convenience.
