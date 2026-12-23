# Worker folder trust

`ravdo worker launch` never answers an agent's folder-trust prompt. Installing ravdo
or copying worker permission files does not grant agent trust. Trust is granted by
the human in the agent's own interactive folder-trust dialog, after reviewing the
project and the exact worktree. This applies to Claude and Codex.

If Herdr reports `agent_not_ready` at startup or contract submission, launch stops
without sending keys and closes only the newly created worker pane. The error
reports the retained checkout path. If pane cleanup fails, it also reports the
exact pane-close command to run.

Open that checkout in a terminal and run the chosen agent (`claude` or `codex`)
manually. Review the trust dialog and select its affirmative option only if you
trust those files. Continue the assigned task manually using its board description
and the worker contract template in `docs/process/worker-contract.md`; the launcher
has not delivered a contract successfully. The branch and checkout remain, so do
not repeat `worker launch` with the same slug. A new worktree may need its own
manual trust approval, depending on the agent's trust scope.

Ravdo has no install-time human-trust record, so it does not infer permission to
select Yes from project configuration, repository identity, or permission files.
