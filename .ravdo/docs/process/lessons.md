# Shared lessons

Reading tier: coordinator.

Lessons about running the process that hold in any project. What your own project learns goes in its
`docs/process/lessons.md`: append the date, what happened and the rule it produced, newest last.

- **Pipes hide failures.** Never chain `check | tail && git commit`; read the result line, then
  commit.
- **Shared machine load.** Fast checks can fail only on time budgets when many workers run.
  After two budget-only failures in a row, workers hand off and say so; the coordinator's
  `check --full` is the gate.
- **Full-only tests.** Run `test --full` for any suite near a behavior change; the fast subset
  skips tests that catch regressions.
- **Plain commands.** A shell variable, an environment-variable prefix or a trailing `; echo "$?"`
  can miss an allowlist rule, so the command is refused or waits on a prompt. Use the tool's flag
  (such as `--jobs`) and run one plain command at a time.
- **No kills by pattern.** Other worktrees run the same programs. If a headless run hangs, run
  the suites one at a time to find the one that does.
- **Conflict markers.** Run `git diff --name-only --diff-filter=U` right after a merge, before
  any check, so a marker is not committed or mistaken for a failure.
- **Keep coordinator context small.** Durable state lives in the board, records, handoffs and
  telemetry, so a `/clear` between waves loses nothing. Read logs with targeted ranges.
- **Contracts before spawning.** Shared interfaces and file ownership are written into the tasks
  first, not negotiated afterwards.
- **Shared allowlist files.** Two parts of one task that share an allowlist file
  conflict on merge. Give the shared file to one part, or merge the parts into one task.
- **Keep merges off the busiest stretch.** Run the merge-time full check when the machine is
  not busy with other workers, so its time budgets are not the thing that fails.
