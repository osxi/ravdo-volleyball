# Worker launchers

Reading tier: worker reference (on demand).

`ravdo worker launch` uses the ADR-0007 launcher profile. Two launchers are bundled: `herdr` and
[`headless`](#the-headless-launcher). When `[worker] launcher` is omitted, ravdo picks `herdr` if
`herdr` is on PATH, else `headless`; launch and `doctor` say which and why. Select one with:

```toml
[worker]
launcher = "headless" # or "herdr"
# launcher = "git-tmux" # ravdo-launcher-git-tmux in project plugins, bundled plugins, then PATH
# launcher = "./tools/my-launcher" # explicit path relative to the project root
```

Missing selections fail without falling back. `ravdo doctor` reports the selection and executable
health without calling it. A whole `[commands.override] worker` still replaces the public command.
A worker the headless launcher started stays with it, whatever is configured or installed later.

## Protocol 1 profile

Use the [shared adapter transport](adapters.md): project-root cwd, JSON stdin/stdout, resolved
`RAVDO_CONFIG`, `RAVDO_ROOT`, `RAVDO_PROTOCOL=1`. Required verbs are `capabilities` and `launch`.
Capabilities include `protocol: 1`, a string `name`, and both verbs in `verbs`.

`launch` takes no arguments and receives:

| Required field | Meaning |
| --- | --- |
| `name`, `task`, `branch`, `label` | Nonempty worker id, normalized task id, requested branch and display label |
| `kind`, `model`, `effort` | Provider (`claude` or `codex`) and explicit model/effort |
| `agent_args` | List of exact provider arguments prepared by the host; preserve argument boundaries |
| `allow_repo_mismatch` | Boolean; false requires the workspace repository to share the project's Git identity |
| `handoff` | Worktree-relative handoff path without `..` |
| `permissions` | Nonempty list of `{path, content}`; worktree-relative file paths without `..`, exact text contents |
| `prepare` (optional) | Command as a list of strings. After writing `permissions` and before starting the agent, run it with the absolute worktree path as one more argument, in the project root. Capture its output. If it exits nonzero, start nothing and fail with its stderr |
| `contract` | Exact contract text; replace the literal `{worktree}` token with the absolute checkout path |

`prepare` is present for a sandboxed worker ([worker sandbox](worker-sandbox.md)). It runs the
project's setup, detaches HEAD and writes the settings file that `agent_args` already names, so it
may take minutes: the host's timeout for such a launch is 18 minutes. An agent started without it
finds no settings file and exits, and the host reports the launch as failed. After it the worktree
is no longer on `branch`; leave it that way.

It is also present for every other worker of a project with a [pinned
framework](plugins.md#pinned-framework). There it only unpacks `.ravdo/` in the worktree, which stays
on `branch`.

The host checks the task, provider, allowed model and explicit effort before launching. It owns
branch naming, provider flags, permission policy and contract rendering. The adapter owns workspace
selection, base-branch resolution (`[policy] base_branch`, otherwise the repository default), Git
checkout creation, writing permission files **before** agent startup, starting the agent, and
submitting the contract once. Create the handoff's parent directory. Do not loosen permissions,
answer folder-trust prompts or accept a startup rejection as success. An adapter is trusted code;
selecting it does not grant permission to push, publish or bypass human trust decisions.

Return `{worker, worktree, handoff, base}` on success: nonempty strings, `worker` equal to `name`,
absolute worktree and handoff paths, handoff equal to worktree joined with the requested path,
and the actual base branch. Additional result fields are ignored. A successful launch means the
contract was delivered and startup was accepted, not that the task is complete.

Failures exit 1 with `{error: "actionable explanation", code?: "..."}`. Invalid requests fail with
`invalid-input` before mutation; unknown verbs fail with `unsupported-verb` before mutation.
Capabilities are read-only. There is no automatic launch retry: a failure can leave a branch and
checkout. Describe retained resources and recovery in the error. Herdr retains the checkout and
closes an unready pane, without sending keys (a startup update prompt leaves its pane open). Its existing `HERDR_WS`, `AGENT_NAME`, repository
identity check, `--allow-repo-mismatch`, model rejection and claim reminder behavior are preserved.

Executable calls have a 120-second host timeout (more with `prepare`) with adapter process-group cleanup. The bundled
Herdr implementation also runs in process on the default path; each Herdr CLI call has a
15-second timeout and kills its child group. Retained Herdr server resources are not rolled back.

## Optional verbs

List a verb in `capabilities` only when supported. A launcher without them stays valid; the command
that needs one fails and names it. Every request holds `worker` and, except where noted, the
absolute `worktree`.

| Verb | More input -> result | Used by |
| --- | --- | --- |
| `read` | `worktree` may be missing -> `{text}` | `worker read`, [worker approvals](worker-approvals.md) |
| `answer` | `key`, `message?`; `worktree` may be missing -> `{sent: true}` | [worker approvals](worker-approvals.md) |
| `send` | `message` -> `{sent: true}` | `worker send` |
| `resume` | `task`, `branch`, `kind`, `model`, `effort`, `agent_args`, `contract`, `sandbox_settings` -> `{resumed: true}` | `worker resume` |
| `stop` | none -> `{stopped: true, resource?}` | `worker finish`, `worker close` |
| `close` | `resource` -> `{closed: true}` | the same, after the worktree is removed |

- `resume` gives the contract to the agent in a worktree whose launch did not start it. When
  `sandbox_settings` is not empty, never send it to an agent that runs without the flags in
  `agent_args`.
- `stop` ends the agent and succeeds when it has already ended. `resource` is any text that names
  what is left to close, such as a window; ravdo passes it to `close` unchanged. Neither removes the
  worktree.
- Without `stop`, `worker finish` and `close` refuse at once when `[worker] monitor` is not set.
  Otherwise they remove the worktree only when that monitor says the worker is gone.
- Without `[worker] monitor`, another launcher's workers hold their
  [worker limit](delegation.md#worker-limits) slots until their worktrees are removed.

A launcher whose agent process ends with its turn adds `one_turn: true` to `capabilities`. The
contract then tells the worker to finish everything, handoff included, before it stops.

## The headless launcher

`headless` needs only git and the agent. It makes the worktree in
`.ravdo-worktrees/<project folder>/` beside the main checkout, runs `prepare`, and starts `claude -p`
or `codex exec` detached from your terminal. A Claude worker gets the same OS sandbox and settings
file as in Herdr, and `--permission-mode dontAsk` also when `sandbox = "off"`; a Codex worker runs in
its own sandbox with approvals off.

One process is one turn. `send` starts the next turn of the same session with all flags again, and
is refused while a turn runs. `resume` starts a new session. Launch watches the start for up to 20
seconds and fails with the agent's own message when it ends with an error.

The worker's folder `reports/workers/<branch>/` in the main checkout holds `agent.json` (session id,
flags, process), `agent.log` (the agent's JSON output, all turns) and `prompt.md` (the last message).
A process is recorded by its pid and its start time. ravdo signals it only when both match, so a pid
the system has reused is never signaled, and it stops only processes it started.

## BYO plain Git and tmux

A plain Git launcher can use `git worktree add -b <branch> <path> <base>`, write the supplied
permissions, and start the selected provider with `agent_args`. A tmux launcher additionally
creates a session/pane rooted in that checkout, delivers the contract through the provider's
prompt mechanism, and checks startup. Shell-quote each argument if tmux requires a shell command;
never interpolate the raw contract into shell code. Detect failures inside the pane: tmux
successfully creating a session alone does not prove agent startup or contract delivery.

`tests/fixtures/ravdo-launcher-git` and `ravdo-launcher-tmux` are independent **synthetic** examples
for exercising both routes. Their tmux test double runs the command synchronously so failures
are observable. They are not production interactive launchers. No Herdr imports are required.

The printed `worker watch` suggestion uses the selected [worker monitor](worker-monitors.md).
For a BYO launcher, set `[worker] monitor` to its matching lifecycle probe; without it, Herdr's is
used. Core retains READY
policy over Git and the handoff; worker capacity/approval policy is unchanged.

## Conformance

Run `ravdo worker conformance [name|path]`. It creates and removes an isolated scratch repository,
uses the same `Launcher.call` path as normal worker launches, and tests the bundled adapter through
its executable. Tests gate Herdr, headless and both independent synthetic launchers under `ravdo check`.
Shared transport failures, negotiation, discovery, protocol errors and timeout cleanup are also
covered by `tests/test_adapter.py`.

The scratch repository starts on `trunk`. Real Git creates worktrees; fixture `herdr`, `tmux`,
`claude` and `codex` tools shadow the real tools on PATH. No server or real agent is contacted.
Fixture Herdr speaks the same workspace/worktree/start/prompt/read/close subset as the bundled
implementation. Fixture providers accept the contract as their final argument (on stdin for `-p` and
`exec`) and record it in `reports/received-contract.txt`. Fixture tmux supports `new-session -d -s NAME -c CHECKOUT COMMAND`
and executes the shell-quoted command synchronously. The scratch `failure` file injects start,
folder-trust and model-rejection errors. BYO adapters using another tool or prompt mechanism must
supply an equivalent isolated tool double when adapting the suite; never test against real sessions.

The suite checks both providers' checkout, branch, base, permission contents and contract bytes;
`prepare` before the agent and no agent after a failed one;
visible start/trust/rejection failures without retry or trust keystrokes; invalid-input atomicity;
and shared capabilities/unknown-verb behavior. Each optional verb is exercised when the launcher
lists it and reported as skipped otherwise: `read` returns text, `answer` presses the key, `send`
and `resume` deliver their text, `stop` works twice and leaves the worktree, and `close` accepts the
resource. For `answer`, the fixture tools write the pressed key to the scratch `pressed-key` file.
Real interactive startup remains a separate smoke check with a human-approved workspace.

## Known limitations

- A headless worker started from a shell with its own process namespace (a container, a sandboxed
  agent shell) ends with that shell, and another shell cannot see whether it runs.
- A headless worker that hangs reads as working. `worker read` shows the time since its last output;
  `worker close` stops it.
- When a headless agent has ended by itself, processes it left behind are not stopped.
- With `sandbox = "off"`, a headless Claude worker is not contained: `claude -p` skips the
  folder-trust question and loads the worktree's settings and hooks. This is allowed; launch,
  `resume` and `send` print a warning each time.
- The tests run `codex exec` as a stand-in program. A real `codex exec` has `--json`, `-c` and `-`
  for stdin, and `codex exec resume` accepts `-c`, but its help marks `-c` as deprecated. If a later
  Codex drops it, a headless Codex worker fails at the start.
