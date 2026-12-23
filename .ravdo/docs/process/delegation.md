# Delegation

Reading tier: coordinator.

How a coordinator splits work across parallel workers. Every number, tier and list below lives in
`ravdo.toml`; this page says how to use them, not what they are. Change the config, not the prose.

## When to delegate

Delegate a task when it is self-contained: clear acceptance criteria, files that do not overlap with
other running workers, and a check that can prove it. Do it yourself when it is a few lines, needs a
judgment call from the human, or touches a hotspot another worker is editing. Record a slice you
did yourself with `.ravdo/ravdo telemetry coordinator <ID>`; `telemetry suggest` ignores it. Never
run more workers at once than `policy.max_workers`.

**Hotspot rule**: never two workers on one hotspot. The list comes from `hotspots.files`; before
spawning, check that no two tasks touch the same listed file. If they do, run them one after the
other or split the file first.

## Model and effort tiers

Pick a tier by the work, then look up the model in `models.tiers`:

- **cheap**: mechanical edits, doc fixes, renames, test scaffolding.
- **standard**: normal feature and bug work. The default.
- **strong**: design-heavy, cross-cutting or subtle work, and review of risky changes.

Only models in `models.allowed` may be used. Raising effort is a separate dial from the tier; keep it
at the default unless the task says otherwise.

## Ask first

Before spawning anything that matches an entry in `models.ask_first` (an effort level, or a tier and
size combination), stop and get the human's yes. Approval for one task does not carry to the next.
Also ask before anything outward-facing: pushing, publishing, adding remotes, deleting branches.

### Pushing

`policy.push_after_integrate` decides, per project. The default is false: the coordinator commits
and stops, and the human pushes when ready.

When it is true, the coordinator pushes the main branch to its remote after each integrated slice
whose `check --full` is green, with no force-push and no extra branches. It holds back, and says
why, for anything a human should see first: a failing check, a history rewrite, or anything that
looks private. Workers never push in either mode.

## Approval table

When `policy.approval_table` is true, show the human a table before spawning and wait for a go:

| Task | Provider | Tier | Model | Effort | Ask-first hit? | Open questions |
| ---- | -------- | ---- | ----- | ------ | -------------- | -------------- |

One row per worker, models resolved from `models.tiers`. Fill Open questions from `ready`
(it lists each unanswered one under its task), or write `none`. Record the provider, model and effort in
the task notes when you claim it, and again in the CIR. Skip the table only when the config turns it
off.

## Questions are asked up front

Ask every question once, in the approval table's confirmation, together with provider, model and
effort. Answers go back into the task: mark each question `[x]` with the answer, or `[~]` with
the reason it is deferred. `worker launch` refuses a task that still has an unanswered question,
so nothing starts until the operator has answered or explicitly deferred it.

Once a wave is running nobody asks anything: the coordinator adds no prompts and workers do not
pause for answers. A worker that meets a decision outside its scope records it under Deviations,
takes the safest choice inside its scope and continues. It stops only for a human-owned decision
that blocks all progress, which the monitor reports as BLOCKED. Anything else the human should
weigh waits for the next up-front confirmation.

## Provider rules

- A usage limit is a pause, not a failure. When `policy.wait_on_limits` is true, wait for the limit
  to reset and resume the same worker on the same model.
- Never downgrade a model or switch providers silently to get past a limit or a slow queue. If the
  human wants a change, they say so.
- Codex workers are used only when the human names the task for Codex. See below.

## Codex workers

- Always pass an explicit model and effort; never rely on the tool's defaults.
- At most `policy.max_codex` Codex workers run at a time, and at most `policy.codex_starts_per_hour`
  (default 2) start per hour; `worker launch` refuses a Codex start over it and says when the next
  slot opens (`0` disables the cap). Instead, launch a worker of another provider the project allows, or wait for the slot.
- The git directory is read-only in a Codex sandbox: a worker can commit but not rebase, merge or
  amend. The coordinator rebases or merges a Codex branch itself (a stale branch is refreshed with
  `git rebase <base>` in its worktree once the worker is idle); the worker rules file forbids
  those commands so the worker reports instead of waiting on an approval prompt. A worker parked on
  a prompt is reported as BLOCKED; see approval prompts below.
- A capacity error is on the provider side. The session stays open: re-prompt
  "continue from where you left off" on the same model, at most once every 10 minutes and at most
  `policy.codex_retry_cap` times, then report to the human.
- A usage limit is a wait: when `policy.wait_on_limits` is true, wait for the reset and re-prompt
  "continue" on the same model.
- Never accept a downgrade offer. When Codex offers a cheaper model, answer keep current model.
- A rules file for the worker allows `git add` and `git commit` and the `.ravdo/ravdo` wrapper, and
  forbids push, remote, fetch, pull, clone, config and `gh`.
- Codex does not read the other tool-specific agent file. Restate the essentials in the first message, including a
  standing yes for `git status`, `git diff`, `git add` and `git commit`.
- A command with an environment-variable prefix may miss the rules file and ask for approval;
  the approval policy below strips the prefix and answers it, so approve it once or let it.

### Answering approval prompts

A worker parked on a tool approval prompt (BLOCKED) is the coordinator's to answer; the human is not
sent to the pane. `.ravdo/ravdo worker approve <agent>` reads the prompt (each provider's shape),
prints the command and reason, and applies `[worker.approvals]`: allowed local commands (`.ravdo/ravdo`
with or without an env prefix, `git add|commit|status|diff`, read-only tools) are answered yes once;
denied ones (push, remote, fetch, pull, clone, `gh`, network installs, paths outside the worktree,
destructive deletes) are refused with guidance for the worker; everything else prints the exact
question and exits 3: relay it to the human. A folder-trust prompt is never answered. Nothing is
answered "always" unless the config says `always = true` and you pass `--always`. The BLOCKED line
already carries the command and verdict. Details: [worker approvals](worker-approvals.md).

## Workflow with Herdr

1. One worktree per task: `herdr` creates a worktree and branch (`feat/<prefix>-N-slug`) and a pane.
2. Render the contract from `worker-contract.md` with the task's values and send it as the first
   message to the worker in its pane.
3. Watch the panes. Answer questions; do not edit a worker's worktree while it runs.
4. When a worker reports done, read its handoff, run the full check yourself, then integrate (merge
   to the main branch, mark the task Done, commit the CIR draft from the handoff).
5. Close the pane and remove the worktree.

### Launching and watching

`.ravdo/ravdo worker launch <N> <slug> <kind> <model> <effort> "<refs>" "<notes>"` creates the
worktree and branch (`feat/<prefix>-N-slug`, label `<prefix>-N`), installs the worker permissions
(a local settings file, or for Codex `.codex/rules/worker.local.rules`; push, remote and `gh` denied), starts
the agent (the kinds are in the command's usage) with an explicit model and effort, and sends the filled contract. The model must be in
`models.allowed`. It claims the task and prints the watch line to arm a Monitor with; see
[Claiming after launch](#claiming-after-launch). Env overrides: `HERDR_WS` (the workspace to open from; without it, launch uses the
focused one, or the main checkout's workspace when focus is on a worker workspace; a closed
workspace moves focus to another project and breaks `--base main`) and `AGENT_NAME` (two parts of
one task at once). On `agent_not_ready`, launch sends no keys and closes its new worker pane.
The human must review and grant folder trust manually in the retained worktree; installing ravdo
does not grant trust. See [worker folder trust](../../worker/README.md) for recovery steps.

### Claiming after launch

`worker launch` claims the task itself once the worker is running: on the base branch it sets In
Progress, the assignee and a note with provider, model and effort, then commits the task file alone
(`Claim RV-N for <name>`). No manual step. When it cannot (the checkout is not on the base branch,
the task file has uncommitted changes, the board edit fails) the worker keeps running, launch says
why on stderr and prints a `claim on <base>:` line; run that line on the main branch and copy it
rather than typing the assignee by hand. The assignee is
`@<prefix><N>` (`@rv124` for RV-124), or `@<AGENT_NAME>` when `AGENT_NAME` is set. Launch and `worker finish` derive the name the same way, and
the watch line launch prints already carries it, so a copied claim line matches the worker.

A claim whose assignee does not match the launched worker name is **not flagged** by ravdo. Why:
the assignee is free text that `backlog task edit -a` writes to the board, and no ravdo command reads
it. Launch runs before the claim exists, so it cannot compare the two; `check` would have to read
board state to do so. A wrong label does not change how the worker runs,
is watched or finishes, because those commands use the agent name, not the board. The fix is the
copied claim line above, and a coordinator who sees a mismatch corrects the assignee with
`backlog task edit`.

**Task-file owner.** During a running slice the coordinator alone edits the task file: the claim
note (provider, model, effort), criteria and status. Workers leave notes, check-offs and results in
the handoff and never run `backlog task edit` on their own task. `worker finish` backs this up: a
merge conflict confined to task files (all of them, for a branch that carries several tasks) keeps
main's versions, names each one, and the worker's edits stay on its branch. A conflict in any other file still stops finish.

`.ravdo/ravdo worker watch <agent> <worktree> <handoff> [min-commits] [must-contain]` is the monitor
below. Both run through the command table, so a project can replace either with an override.

Herdr's CLI output is not a stable API. The launcher and watcher rely only on: `workspace list`
(`result.workspaces[].workspace_id`, `focused`), `worktree list --workspace`
(`result.source.repo_root` and `source_workspace_id`, Herdr 0.9.5+), `worktree create` (`result.worktree.path`,
`result.root_pane.pane_id`), `agent start|prompt|read`, `pane close`, `agent exit` (0.9.5: an `/exit` prompt, then
`agent get` until `agent_not_found`), `workspace close <id> --group` (finish; the workspace is matched by
`worktree.path` in `workspace list`, or 0.9.5 `worktree list` `worktrees[].path`/`open_workspace_id`), and `agent get`
(`result.agent.agent_status`: working, idle, blocked, done). Re-check these after a Herdr update.

### Herdr monitor

The monitor speaks only on: BLOCKED, READY, a finished handoff over a dirty worktree, about
10 minutes idle, or the pane gone. READY needs all of: the agent is not working, HANDOFF COMPLETE
is the last line of the handoff, commits exist on the branch, and the worktree is clean. After a
correction round, give the monitor the current commit count and "Review fixes" so it does not
report READY on the old handoff.

## Workflow without Herdr

Same steps with plain git: `git worktree add ../<prefix>-N-slug -b feat/<prefix>-N-slug`, start the
worker in that directory in its own terminal (or sequentially), paste the rendered contract, and
integrate from the main checkout when the handoff arrives. Parallelism is then your own terminals;
the `policy.max_workers` limit still applies.

## Integration

Contracts between workers (shared interfaces, file ownership) are written into the tasks before
spawning, not negotiated afterwards. Merge one worker at a time, run the full check after each, and
fix conflicts in the coordinator, not in the workers' branches.

Cautions:

- Never chain `check | tail && git commit`: the pipe hides the failure and the commit runs anyway.
  Read the result line, then commit.
- After every merge, run `git diff --name-only --diff-filter=U` before running check, so an
  unresolved conflict is not mistaken for a check failure.
- A worker that force-adds `reports/` to a commit leaves a dirty tracked file. Untrack it
  (`git rm --cached`) before merging.

## Context

Keep durable state in the repo, not in your head or the chat: board notes, CIRs, handoffs, docs,
telemetry. A fresh coordinator should be able to resume from them: `.ravdo/ravdo resume` prints
in-progress tasks with their latest note, handoffs and whether each is complete, the last commits,
worktrees, the last check result and due gates in at most 40 lines (`--json` for plugins, `--write`
to save `reports/resume.md`).

- Read logs with targeted `sed -n` ranges or `grep`, not whole files.
- Put slice facts in the task once; do not repeat them in every message.
- Prefer one batched shell call over many small ones.
