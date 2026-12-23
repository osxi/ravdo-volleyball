# Worker notifiers

Reading tier: worker reference (on demand).

`ravdo worker watch` prints one line per event worth acting on, then routes the same event to
the selected ADR-0007 notifier. The `stdout` notifier is bundled and selected when
`[worker] notifier` is omitted; it adds no destination, so by default nothing leaves the
machine. Any other sink is an explicit opt-in.

```toml
[worker]
notifier = "chat" # ravdo-notifier-chat in project plugins, bundled plugins, then PATH
# notifier = "./tools/my-notifier" # executable path relative to the project root
```

Missing or invalid selections fail the watch before it waits, with no fallback. `ravdo doctor`
reports the selection and executable health without sending anything. The selector defaults in
the host, so existing configurations need no migration. A whole `[commands.override] worker`
still replaces the public command (doctor then reports the notifier as unknown).

## Protocol 1 profile

Use the [shared adapter transport](adapters.md). Required verbs are `capabilities` and `notify`.

`notify` takes no arguments. Input: `{event, worker, summary}` plus optional `task` (text). It
returns `{delivered: true|false}`. Unknown fields are ignored.

| Event | When core emits it |
| --- | --- |
| `blocked` | Worker needs approval; once per blocked stretch |
| `ready` | Handoff complete, committed and clean; the watch then returns 0 |
| `dirty` | Handoff complete over a dirty worktree; once. For a Codex worker it reads `DONE, awaiting your commit` and the watch returns 0 |
| `idle` | About ten minutes idle or done without a handoff; once per stretch |
| `gone` | Worker no longer exists; the watch returns 1 |

`summary` is the exact line the watch printed, capped at 300 characters. It never holds
handoff text or absolute paths; a dirty summary names at most three repo-relative entries.
Invalid input exits 1 with `{error, code: "invalid-input"}` before any delivery. Unknown verbs
fail with `unsupported-verb`. Calls have a 10-second timeout with child process-group cleanup.

## What a notifier cannot change

Core prints every event line to watch stdout first, whatever is selected, so a BYO sink adds a
destination and never silences the watch. Core also decides each event, so the notifier sees it
once. Delivery trouble (a failed or timed-out call, `delivered: false`) writes one `ravdo:` line
to stderr and the watch carries on. The exit status and the printed lines do not change, and a
failed notification cannot make an incomplete worker READY (ADR-0007). Sinks that must not lose
events should queue and retry inside the adapter within the timeout.

## Conformance

Run `ravdo worker notifier conformance [name|path]` (default: the selected notifier). The suite
builds an isolated scratch Git repository with a read-only `herdr` double and drives real
`worker.watch` through each event. It checks delivery of all five events, refusal of invalid
input without effects, the ready event shape, once-per-stretch blocked, dirty and idle events,
and that failed deliveries stay visible and harmless. No real server, provider or external
destination is contacted; a BYO adapter must not reach one during the suite.

`tests/test_notifier.py` gates the bundled `stdout` notifier (as an executable) and
`tests/fixtures/ravdo-notifier-synthetic`, which appends events to `reports/notifications.jsonl`
in the project and is not a production sink.
