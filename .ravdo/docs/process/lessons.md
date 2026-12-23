# Shared lessons

Reading tier: coordinator.

Generic lessons about running the process. Project-specific lessons go in the project's
`docs/process/lessons.md`, newest last.

- **Pipes hide failures.** Never chain `check | tail && git commit`; read the result line, then
  commit.
- **Shared machine load.** Fast checks can fail only on time budgets when many workers run.
  After two budget-only failures in a row, workers hand off and say so; the coordinator's
  `check --full` is the gate.
- **Full-only tests.** Run `test --full` for any suite near a behavior change; the fast subset
  skips tests that catch regressions.
- **Allowlist rules.** A command with an environment-variable prefix misses allowlist rules and
  prompts. Use the tool's flag (such as `--jobs`) or run it without the prefix.
- **No kills by pattern.** Other worktrees run the same programs. If a headless run hangs, run
  the suites one at a time to find the one that does.
- **Conflict markers.** Run `git diff --name-only --diff-filter=U` right after a merge, before
  any check, so a marker is not committed or mistaken for a failure.
- **Keep coordinator context small.** Durable state lives in the board, records, handoffs and
  telemetry, so a `/clear` between waves loses nothing. Read logs with targeted ranges.
- **Contracts before spawning.** Shared interfaces and file ownership are written into the tasks
  first, not negotiated afterwards.
