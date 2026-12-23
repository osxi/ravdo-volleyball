# Worker folder trust

`ravdo worker launch` never answers an agent's folder-trust prompt. Installing ravdo
or copying worker permission files does not grant agent trust. Trust is granted by
the human in the agent's own interactive folder-trust dialog, after reviewing the
project and the exact worktree. This applies to Claude and Codex in Herdr.

The headless launcher has no dialog: `claude -p` skips it. A sandboxed worker does not
load the worktree's settings and hooks. With `[worker] sandbox = "off"` it does, and the
launcher warns each time: launch one only on a base branch you trust.

If Herdr reports `agent_not_ready` at startup or contract submission, launch stops
without sending keys and closes only the newly created worker pane. The error
reports the retained checkout path. If pane cleanup fails, it also reports the
exact pane-close command to run.

After the contract is accepted, launch confirms the agent left idle and presses Enter once if
the contract sat unsent; it never sends a key to a blocked agent. If the agent stays idle it
reports `agent_not_ready` and leaves the pane open for you.

Open that checkout in a Herdr pane and run the chosen agent (`claude` or `codex`)
with the launch's model and effort flags. Review the trust dialog and select its
affirmative option only if you trust those files. The launcher has not delivered a
contract successfully: once the agent waits for input, `ravdo worker resume` (the
launch's arguments without the slug) sends it and claims the task; see
`docs/process/delegation.md`. The branch and checkout remain, so do not repeat
`worker launch` with the same slug. A new worktree may need its own manual trust
approval, depending on the agent's trust scope.

A startup update prompt is reported separately from folder trust. Launch sends no
keys and leaves that pane open: answer it there, then run `ravdo worker resume`.

Ravdo has no install-time human-trust record, so it does not infer permission to
select Yes from project configuration, repository identity, or permission files.

## Claude worker settings

A sandboxed Claude worker (the default) starts with a generated settings file outside its worktree;
`docs/process/worker-sandbox.md` describes it. The worktree's `.claude/settings.local.json` then holds
only the deny rules. `claude-settings.json` here is copied whole only with `[worker] sandbox = "off"`.
If you start the agent by hand after a trust prompt, use the exact command `worker resume` prints:
it refuses an agent that runs without the sandbox flags.

## Codex worker rules

The shipped Codex worker rules hold only `forbidden` rules: `git push`, `remote`, `fetch`,
`pull`, `clone`, `config`, `gh`, and `git add`, `commit`, `rebase`, `merge`. They allow nothing
and prompt for nothing, because a Codex `allow` or `prompt` rule runs the command outside the
sandbox, and `.ravdo/ravdo` and `git commit` hooks run code the worktree holds. A command that
matches no rule runs inside the `workspace-write` sandbox, so `.ravdo/ravdo` commands, including
`changelog accept`, and a script Codex does not split (`git push 2>&1`) run there too. The rules
cover a command Codex splits into words; they do not look inside a script. A Codex worker
leaves its changes uncommitted, and the coordinator reads the diff and commits. See
`SECURITY.md` for what is and is not a boundary. `worker launch` copies these rules into each
new Codex worktree; existing workers keep their copied rules. Installed projects receive the
rules through `upgrade` after a release.
