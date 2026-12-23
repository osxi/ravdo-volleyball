# Worker launchers

Reading tier: worker reference (on demand).

`ravdo worker launch` uses the ADR-0007 launcher profile. Herdr is bundled and selected when
`[worker] launcher` is omitted. Select another executable with:

```toml
[worker]
launcher = "git-tmux" # ravdo-launcher-git-tmux in project plugins, bundled plugins, then PATH
# launcher = "./tools/my-launcher" # explicit path relative to the project root
```

Missing selections fail without falling back. `ravdo doctor` reports the selection and executable
health without calling it. A whole `[commands.override] worker` still replaces the public command.
The optional selector defaults in the host; existing project configurations need no migration.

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
| `contract` | Exact contract text; replace the literal `{worktree}` token with the absolute checkout path |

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
closes an unready pane, without sending keys. Its existing `HERDR_WS`, `AGENT_NAME`, repository
identity check, `--allow-repo-mismatch`, model rejection and claim reminder behavior are preserved.

Executable calls have a 120-second host timeout with adapter process-group cleanup. The bundled
Herdr implementation also runs in process on the default path; each Herdr CLI call has a
15-second timeout and kills its child group. Retained Herdr server resources are not rolled back.

## Optional pane verbs

`read` (`{worker}` -> `{text}`) and `answer` (`{worker, key, message?}` -> `{sent: true}`) let the
coordinator answer approval prompts; see [worker approvals](worker-approvals.md). List them in
`capabilities` only when supported; a launcher without them stays valid.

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
For a BYO launcher, set `[worker] monitor` to its matching lifecycle probe. Core retains READY
policy over Git and the handoff; worker capacity/approval policy is unchanged.

## Conformance

Run `ravdo worker conformance [name|path]`. It creates and removes an isolated scratch repository,
uses the same `Launcher.call` path as normal worker launches, and tests the bundled adapter through
its executable. Tests gate Herdr and both independent synthetic launchers under `ravdo check`.
Shared transport failures, negotiation, discovery, protocol errors and timeout cleanup are also
covered by `tests/test_adapter.py`.

The scratch repository starts on `trunk`. Real Git creates worktrees; fixture `herdr`, `tmux`,
`claude` and `codex` tools shadow the real tools on PATH. No server or real agent is contacted.
Fixture Herdr speaks the same workspace/worktree/start/prompt/read/close subset as the bundled
implementation. Fixture providers accept the contract as their final argument and record it in
`reports/received-contract.txt`. Fixture tmux supports `new-session -d -s NAME -c CHECKOUT COMMAND`
and executes the shell-quoted command synchronously. The scratch `failure` file injects start,
folder-trust and model-rejection errors. BYO adapters using another tool or prompt mechanism must
supply an equivalent isolated tool double when adapting the suite; never test against real sessions.

The suite checks both providers' checkout, branch, base, permission contents and contract bytes;
visible start/trust/rejection failures without retry or trust keystrokes; invalid-input atomicity;
and shared capabilities/unknown-verb behavior. Real interactive startup remains a separate smoke
check with a human-approved workspace.
