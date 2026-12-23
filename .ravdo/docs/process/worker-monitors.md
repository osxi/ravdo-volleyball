# Worker monitors

Reading tier: worker reference (on demand).

`ravdo worker watch <worker> <worktree> <handoff> [min-commits] [must-contain]` probes the
selected ADR-0007 monitor. `herdr` and `headless` are bundled. When `[worker] monitor` is omitted, a
bundled launcher gets its own monitor and any other launcher gets Herdr's.
Launchers and monitors are independent: select a matching pair when using plain Git or tmux.
The `worker watch` suggestion printed by any launcher uses the configured monitor.

```toml
[worker]
launcher = "git-tmux"
monitor = "git-tmux" # ravdo-monitor-git-tmux in project plugins, bundled plugins, then PATH
# monitor = "./tools/my-monitor" # executable path relative to the project root
```

Missing or invalid selections fail without falling back. `ravdo doctor` reports the selection
and executable health without invoking the monitor or contacting a terminal server. The optional
selector defaults in the host; existing configurations need no migration. A whole
`[commands.override] worker` still replaces the public command.

## Protocol 1 profile

Use the [shared adapter transport](adapters.md): project-root cwd, JSON stdin/stdout and
`RAVDO_ROOT`, `RAVDO_PROTOCOL=1`, `RAVDO_CONFIG` (temporary resolved JSON configuration).
Required verbs are `capabilities` and `status`. Capabilities include `protocol: 1`, a string
`name`, and both verbs in `verbs`.

`status` takes no arguments. Its input is `{worker: "worker locator", worktree: "/absolute/checkout"}`.
Both strings are required and nonempty; worktree must be absolute. The worker locator is the
same name returned by the launcher. Return `{status: "working|idle|done|blocked|gone"}`:

| Status | Meaning |
| --- | --- |
| `working` | Worker is actively running; never READY |
| `idle` | Worker is waiting for input |
| `done` | Worker has finished its current turn |
| `blocked` | Worker needs human approval; core emits BLOCKED once per stretch |
| `gone` | Worker/session no longer exists; core emits gone and exits 1 unless already READY |

A monitor that cannot report all five adds `statuses`, the list it can, to `capabilities`; `working`
and `gone` are required. The headless monitor reports only those two: its worker's process ends with
the turn, and nothing prompts.

An optional string `hint` supplies instructions for inspecting an approval prompt, or says why a
worker is `gone` (`agent gone (hint)`). Core prints
`BLOCKED: needs approval (hint)` when present, otherwise `BLOCKED: needs approval`. Herdr supplies
`herdr agent read <worker>`, preserving the existing message. Hints are displayed only; core does
not execute them or send input. When the launcher can read the pane, core appends the parsed command
and the policy verdict ([worker approvals](worker-approvals.md)). Unknown fields are ignored, including any claimed READY flag.
Unknown statuses, missing fields and malformed results fail the watch with an actionable error.

All verbs are read-only. Invalid input exits 1 with `{error: "explanation", code: "invalid-input"}`
before probing. Unknown verbs fail with `unsupported-verb` without effects. Other failures use
ADR-0007 errors. Executable calls have a 20-second timeout with child process-group cleanup.
The default Herdr monitor also runs in process, using the launcher's bounded Herdr helper
(15 seconds, child-group cleanup). As before, a failed Herdr `agent get` means gone; malformed
successful output is an error rather than evidence that a worker finished.

## Readiness and events belong to core

Core requires a status other than `working`, a handoff whose **last line** is `HANDOFF COMPLETE`,
more than `min-commits` commits on the branch, a clean worktree, and the optional correction phrase
in the handoff. `min-commits` defaults to 0. The base is `[policy] base_branch`, otherwise the same
detected Git default as launch. A completed handoff over dirt emits one dirty event. An untracked
`.aws` placeholder retains its existing exemption. Git probe errors fail the watch; they cannot
prove that a worktree is clean. These checks run in core for every selected monitor.

A Codex worktree (it holds `.codex/rules/worker.local.rules`) differs, because its worker cannot
commit: a completed handoff over dirt is done, whatever the commit count. The watch says
`DONE, awaiting your commit: ...`, emits it as a `dirty` event and returns 0.

## Known limitations

- A Codex worker that finishes without changing any file gets no done signal; the watch reports
  it as idle.

An `idle` or `done` run emits IDLE at 40 polls (about ten minutes); other statuses reset that
counter. The default startup delay is 20 seconds and polling interval is 15 seconds. READY returns
0; gone or a probe error returns 1. Existing precedence is preserved: a blocked or gone worker
with a complete, committed, clean handoff can still be READY. A backend's `done` alone never is.
Each event line is also routed to the selected [notifier](worker-notifiers.md).

## BYO plain Git and tmux

Git alone cannot tell whether a provider is working, idle, blocked or gone. A wrapper can maintain
a lifecycle sidecar in ignored `reports/`, and a read-only monitor can map that to the five
statuses. Keep this separate from Git cleanliness and handoff completion; those remain core checks.
A tmux monitor can first check `tmux has-session -t <worker>`, then obtain status from a wrapper's
pane/session metadata. A live session alone does not prove idle or done. Handle tool failures
explicitly and preserve argument boundaries; never interpolate a worker locator into shell code.

`tests/fixtures/ravdo-monitor-git` and `ravdo-monitor-tmux` are independent **synthetic** examples,
not production monitors. Git reads `{worker, status}` from `reports/monitor-state.json` in the
checkout. Tmux asks a tool double for `has-session` and `display-message -p -t WORKER
'#{@ravdo_status}'`. Neither requires Herdr. A production wrapper must maintain equivalent lifecycle
information and distinguish missing workers from probe failures.

## Conformance

Run `ravdo worker monitor conformance [name|path]`. The default is the selected monitor.
The suite creates and removes an isolated scratch Git repository, shadows `herdr` and `tmux` with
read-only doubles, and changes `reports/monitor-state.json` between polls. It uses real Git and
the normal `Monitor.call` and `worker.watch` paths, including the bundled adapter's executable.
No real server, provider or external notification is contacted. Adapters using another tool must
supply an equivalent isolated double when adapting the suite.

`tests/test_monitor.py` gates Herdr, headless and both synthetic examples under `ravdo check`. Shared
checks cover capabilities, read-only behavior and unknown verbs; profile checks cover the statuses
the monitor lists (a check that needs another one is reported as skipped),
missing workers, invalid requests, READY requirements, correction phrase and count, dirty handoff,
BLOCKED suppression, idle/done accounting and gone. Watch probes are bounded in the suite so a
broken lifecycle adapter produces a failure instead of hanging. Shared transport discovery,
negotiation, malformed output, environment cleanup and timeout tests live in `tests/test_adapter.py`.
