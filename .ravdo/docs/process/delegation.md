# Delegation

Reading tier: coordinator.

How a coordinator splits work across parallel workers. Every number, tier and list below lives in
`ravdo.toml`; this page says how to use them, not what they are. Change the config, not the prose.

## When to delegate

Delegate a task when it is self-contained: clear acceptance criteria, files that do not overlap with
other running workers, and a check that can prove it. Do it yourself when it is a few lines, needs a
judgment call from the human, or touches a hotspot another worker is editing. Record a slice you
did yourself with `.ravdo/ravdo telemetry coordinator <ID>`; `telemetry suggest` ignores it. Never
run more workers at once than `policy.max_workers`; `worker launch` enforces it
([worker limits](#worker-limits)).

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

### Outside diffs

A diff that did not come from your own workers (a contributed branch or pull request, a Codex
worker's uncommitted changes) is untrusted input until a person has read it. Running it executes
it: `check`, `test`, `worker finish`, a git hook or a `.ravdo/ravdo` job all run code and
commands the diff can change (`ravdo.toml`, the `[commands]` and job lists, hooks, build files,
the `.ravdo/` copy, the agents' settings and rules files, test files). The gate:

1. **Read the diff before anything runs its code.** Before `worker finish`, before
   `.ravdo/ravdo check` or `test` on it, before a commit that triggers hooks. Read at least:
   `git diff <base>...<branch> --stat`, then every changed file under `ravdo.toml`, `.githooks/`
   or `hooks`, `.github/`, `.ravdo/`, the agents' settings directories, build and package files, and
   scripts. A change you do not understand is a stop: ask the human.
2. **Know that you are outside the boundary.** The OS sandbox holds a worker, not you: your check,
   hooks and `worker finish` run the diff's code with your permissions, and so can a plain
   `git status` in the worktree ([worker sandbox](worker-sandbox.md#known-limitations)). Prefer a throwaway checkout or machine for a
   contributor's code you have not fully read.
3. **A human gate before pushing contributed work.** Never push, or merge to the pushed branch,
   a contributor's or a Codex worker's changes on your own judgment: show the human the diff
   summary and your reading of it, and wait for a yes. This holds even when
   `policy.push_after_integrate` is true.

## Approval table

When `policy.approval_table` is true, show the human a table before spawning and wait for a go:

| Task | Provider | Tier | Model | Effort | Evidence | Ask-first hit? | Open questions |
| ---- | -------- | ---- | ----- | ------ | -------- | -------------- | -------------- |

One row per worker, models resolved from `models.tiers`. Evidence is the whole text that
`telemetry suggest` gives for the row, failures and unknowns included ([wave](wave.md#2-approve)).
Fill Open questions from `ready` (it lists each unanswered one under its task), or write `none`. Record the provider, model and effort in
the task notes when you claim it, and again in any CIR. Skip the table only when the config turns it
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
- At most `policy.max_codex` Codex workers run at a time ([worker limits](#worker-limits)), and at
  most `policy.codex_starts_per_hour` (default 2) start per hour; `worker launch` refuses a Codex
  start over either. For the hourly cap it says when the next slot opens (`0` disables that cap).
  Instead, launch a worker of another provider the project allows, or wait for the slot.
- The git directory is read-only in a Codex sandbox: a worker cannot commit, rebase, merge or
  amend. The coordinator commits, rebases or merges a Codex branch itself (a stale branch is
  refreshed with `.ravdo/ravdo worker refresh <ID>` once the worker is idle: it refuses a busy
  worker or dirty worktree and, on a conflict, aborts the rebase and lists the files); the worker
  rules file forbids those commands so the worker reports instead of waiting on an approval prompt.
  A worker parked on a prompt is reported as BLOCKED; see approval prompts below.
- A capacity error is on the provider side. The session stays open: re-prompt
  "continue from where you left off" on the same model, at most once every 10 minutes and at most
  `policy.codex_retry_cap` times, then report to the human.
- A usage limit is a wait: when `policy.wait_on_limits` is true, wait for the reset and re-prompt
  "continue" on the same model.
- Never accept a downgrade offer. When Codex offers a cheaper model, answer keep current model.
- The rules file for the worker holds only `forbidden` rules: push, remote, fetch, pull, clone,
  config, `gh`, and `git add`, `commit`, `rebase`, `merge`. It allows nothing (RV-340): a Codex
  `allow` or `prompt` rule runs the command outside the sandbox, and `.ravdo/ravdo` and
  `git commit` (hooks) run code the worktree holds. A command that matches no rule runs inside
  the `workspace-write` sandbox, which refuses the network and writes to the git directory. This
  also answers a script Codex does not split, such as `git push 2>&1` or
  `.ravdo/ravdo changelog accept 1.0.0 2>&1` (RV-330): no rule sees it, so it runs in the sandbox,
  where the push cannot reach the network and `worker finish` stops on a changed changelog
  record until you review it.
- **A Codex worker leaves its changes uncommitted.** It writes the handoff and ends, and
  `worker watch` then says `DONE, awaiting your commit` and returns 0. You read its diff (see
  [Outside diffs](#outside-diffs); untracked files are not in `git diff`), then commit in the
  worktree yourself (`git -C <worktree> add <files>`, `git -C <worktree> commit -m ...`), run the
  check outside the worker, and only then `worker finish`, which refuses before merging while
  the changes are uncommitted. Delete an untracked `.aws` (the sandbox's placeholder) instead
  of committing it.
- Codex does not read the other tool-specific agent file. Restate the essentials in the first
  message, including that `git status` and `git diff` are allowed and that it does not commit.
- A command with an environment-variable prefix may miss the rules file and ask for approval;
  the approval policy below escalates it, so approve it once.

### Answering approval prompts

A worker parked on a tool approval prompt (BLOCKED) is the coordinator's to answer; the human is not
sent to the pane. `.ravdo/ravdo worker approve <agent>` reads the prompt (each provider's shape),
prints the command and reason, and applies `[worker.approvals]` to one simple command: allowed local
commands (`.ravdo/ravdo`, `git add|commit|status|diff`, read-only tools) are answered yes once;
denied ones (push, remote, fetch, pull, clone, `gh`, network installs, paths outside the worktree,
destructive deletes) are refused with guidance for the worker; everything else, including any chain,
pipe, redirect or variable and `.ravdo/ravdo changelog accept`, prints the exact
question and exits 3: relay it to the human. A folder-trust prompt is never answered, and a prompt
with no parsed command is never answered yes (only `--deny`, or the pane itself). Nothing is
answered "always" unless the config says `always = true` and you pass `--always`. The BLOCKED line
already carries the command and verdict. Details: [worker approvals](worker-approvals.md).

## Workflow with Herdr

Launch picks Herdr when it is installed, else the [headless launcher](#workflow-without-herdr), and
prints which one and why. `[worker] launcher` in `ravdo.toml` forces either.

1. One worktree per task: `herdr` creates a worktree and branch (`feat/<prefix>-N-slug`) and a pane.
2. Render the contract from `worker-contract.md` with the task's values and send it as the first
   message to the worker in its pane.
3. Watch the panes. Answer questions; do not edit a worker's worktree while it runs.
4. When a worker reports done, read its handoff (and, for Codex, its uncommitted diff: [Outside
   diffs](#outside-diffs)), run the full check yourself, then integrate (merge
   to the main branch, mark the task Done, commit a CIR if one is needed).
5. Close the pane and remove the worktree.

### Launching and watching

`.ravdo/ravdo worker launch <N> <slug> <kind> <model> <effort> "<refs>" "<notes>"` creates the
worktree and branch (`feat/<prefix>-N-slug`, label `<prefix>-N`), installs the worker permissions
(a local settings file, or for Codex `.codex/rules/worker.local.rules`, which only forbids; push, remote and `gh` denied;
an unsandboxed worker's file also asks before `.ravdo/ravdo changelog`), starts
the agent (the kinds are in the command's usage) with an explicit model and effort, and sends the filled contract. The model must be in
`models.allowed`. It claims the task and prints the watch line to arm a Monitor with; see
[Claiming after launch](#claiming-after-launch). Env overrides: `HERDR_WS` (the workspace to open from; without it, launch uses the
focused one, or the main checkout's workspace when focus is on a worker workspace; a closed
workspace moves focus to another project and breaks `--base main`) and `AGENT_NAME` (two parts of
one task at once). On `agent_not_ready` at startup or when the prompt is refused, launch sends no keys and closes its new
worker pane (except at an update prompt, below). After the contract is accepted, launch waits for the agent to leave idle; if the contract
sat unsent, it presses Enter once, then reports `agent_not_ready` and leaves the pane open. A blocked
agent is never sent a key.
The human must review and grant folder trust manually in the retained worktree; installing ravdo
does not grant trust. See [worker folder trust](../../worker/README.md) for recovery steps.

**Sandbox.** A worker runs in the OS sandbox (Codex in its own): launch refuses when it cannot run, unless
`[worker] sandbox = "off"`. The worktree's HEAD is then detached, and `finish`, `close` and `refresh`
move the branch to it, so before a merge by hand run `worker refresh <ID>`. Nothing prompts: a
refused command shows up in the handoff, not as BLOCKED. Resume also checks that the running agent
has the sandbox flags. Details: [worker sandbox](worker-sandbox.md).

A startup update prompt (Codex) is named as such, not as folder trust. Launch sends no keys and
leaves the pane open: the human chooses there.

### Worker limits

`worker launch` refuses, before it creates anything, when `policy.max_workers` workers already hold
a slot, or for a Codex launch when `policy.max_codex` Codex workers do, and names them. `0` allows
none. A worker is a linked worktree on a `feat/<prefix>-N-*` branch. It holds its slot while its
agent is working or blocked, or idle without a handoff that ends in HANDOFF COMPLETE. An agent that
ended or crashed, a finished handoff under a waiting agent, or a removed worktree (`worker finish`,
`worker close`) frees the slot. When nothing can tell whether the agent runs (the monitor's probe
fails, or a custom launcher has no `[worker] monitor`), the worker holds its slot and the refusal
prints the commands that free it. `worker resume` is not refused.

### Resuming a launch that did not start

Once the prompt is answered and the agent waits for input in the retained worktree, run from the
main checkout:

`.ravdo/ravdo worker resume <N> <kind> <model> <effort> "<refs>" "<notes>"`

These are the launch's arguments without the slug (a failed launch prints the line to copy). It
finds the one agent of that kind running in the task's worktree, gives it the launch's agent name,
sends the rendered contract, records a Codex start and claims the task. It sends nothing and says
why when the agent is missing, busy or blocked, an update prompt is still shown, the worker
permission files are gone or the task is already In Progress. If the agent is gone, the refusal
prints the start command with the launch's flags. If the contract already sits unsent in the input
box, submit it there and claim by hand instead of resuming. A headless worker needs no waiting
agent: resume starts a new process there. The launcher must list the `resume` verb
([worker launchers](worker-launchers.md#optional-verbs)).

### Reading and correcting a worker

- `.ravdo/ravdo worker read <ID>` prints what the worker is doing: its pane, or the last lines of
  its log with the time since the last output.
- `.ravdo/ravdo worker send <ID> "<findings>"` gives a correction to the same session and prints the
  `worker watch` line for the round, with the current commit count and `Review fixes`. A headless
  worker takes a message only when its turn has ended, and refuses while it works. After a complete
  handoff it counts one correction round ([outcomes](telemetry-store.md#outcomes)).

After a usage limit, `worker send <ID> "continue from where you left off"` goes on in the same
session on the same model.

### Claiming after launch

`worker launch` claims the task itself once the worker is running: on the base branch it sets In
Progress, the assignee and a note with provider, model and effort, then commits the task file alone
(`Claim RV-N for <name>`). No manual step. When it cannot (the checkout is not on the base branch,
the task file has uncommitted changes, the board edit fails) the worker keeps running, launch says
why on stderr and prints a `claim on <base>:` line; run that line on the main branch and copy it
rather than typing the assignee by hand. The assignee is
`@<prefix><N>` (`@rv124` for RV-124), or `@<AGENT_NAME>` when `AGENT_NAME` is set. Launch and `worker finish` derive the name the same way, and
the watch line launch prints already carries it, so a copied claim line matches the worker.
With a separate workflow repository the claim is a commit there, on its default branch
([integration](integration.md#separate-workflow-repository)).

A claim whose assignee does not match the launched worker name is **not flagged** by ravdo. Why:
the assignee is free text that `backlog task edit -a` writes to the board, and no ravdo command reads
it. Launch runs before the claim exists, so it cannot compare the two; `check` would have to read
board state to do so. A wrong label does not change how the worker runs,
is watched or finishes, because those commands use the agent name, not the board. The fix is the
copied claim line above, and a coordinator who sees a mismatch corrects the assignee with
`backlog task edit`. Backlog.md refuses to replace another assignee at first; repeat the edit with
the `--take-over` value it prints.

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
`result.root_pane.pane_id`), `pane process-info` (`result.process_info.foreground_processes[].argv`, resume), `agent start|prompt|read|wait`, `agent send-keys` (`enter`), `pane close`, `agent exit` (0.9.5: an `/exit`
prompt, then `agent get` until `agent_not_found`; an agent's "Background work is running" dialog is answered
with Enter on its default "Exit and stop tasks", read from the visible pane, and no other screen gets a key), `workspace close <id> --group` (finish; the workspace is matched by
`worktree.path` in `workspace list`, or 0.9.5 `worktree list` `worktrees[].path`/`open_workspace_id`), and `agent get`
(`result.agent.agent_status`: working, idle, blocked, done). Re-check these after a Herdr update.

### Herdr monitor

The monitor speaks only on: BLOCKED, READY, a finished handoff over a dirty worktree, about
10 minutes idle, or the pane gone. READY needs all of: the agent is not working, HANDOFF COMPLETE
is the last line of the handoff, commits exist on the branch, and the worktree is clean. After a
correction round, give the monitor the current commit count and "Review fixes" so it does not
report READY on the old handoff.

A Codex worker (its worktree holds `.codex/rules/worker.local.rules`) cannot commit. With the
agent not working, a finished handoff and a dirty worktree, the monitor says `DONE, awaiting your
commit` whatever the commit count, and returns 0. In a correction round "Review fixes" is what
keeps the old handoff from counting.

## Workflow without Herdr

The same commands work: `worker launch`, `watch`, `read`, `send`, `finish` and `close`. The bundled
headless launcher runs each worker as a background process, with the same worktree, permissions and [sandbox](worker-sandbox.md) as in Herdr. What differs:

- The process ends with its turn. `worker watch` says READY when the handoff is complete, else
  `agent gone` with the worker's last word and the command that continues it.
- Nobody can answer a prompt, so what is not allowed is refused and BLOCKED never appears.
- Start workers from a shell that outlives them, not from one inside a container or a sandbox that
  ends with the command.

Details: [headless launcher](worker-launchers.md#the-headless-launcher).

A worker you start by hand in its own `git worktree` works too: paste the rendered contract and
integrate from the main checkout. Nothing sandboxes it, and `policy.max_workers` still applies;
launch counts it only on a `feat/<prefix>-N-*` branch with an agent the monitor finds as
`<prefix><N>`.

## Integration

Contracts between workers (shared interfaces, file ownership) are written into the tasks before
spawning, not negotiated afterwards. Merge one worker at a time, run the full check on each merge
before the base branch moves, and fix conflicts as the coordinator in the
[temporary worktree](integration.md#the-temporary-worktree), not in the workers' branches.

**Changelog acceptance record.** `.ravdo/ravdo worker finish <ID>` stops before merging when the
branch changes `.ravdo-changelog.json` since its merge base with the main checkout's HEAD; a change
made on the main branch alone does not count. The file lets edits of released changelog sections
pass `check` ([accepting a correction](checks.md#accepting-a-reviewed-correction)). Read the diff
the message names (`git diff HEAD...<branch> -- .ravdo-changelog.json`) and the released lines it
accepts, then rerun with `--changelog-reviewed`. The coordinator may pass the flag only after that
reading; it covers one run and is not stored. A branch already merged into HEAD shows no
difference, and `worker close` does not look: before a merge by hand, review that diff yourself.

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
the close-out steps still owed, each with the command that settles it (a launched worker whose task
is not claimed, a complete handoff not merged, a merged task not Done, follow-ups not filed), then
in-progress tasks with their latest note, handoffs and whether each is complete, the last commits,
worktrees, the last check result and due gates in at most 40 lines (`--json` for plugins, `--write`
to save `reports/resume.md`).

- Read logs with targeted `sed -n` ranges or `grep`, not whole files.
- Put slice facts in the task once; do not repeat them in every message.
- Prefer one batched shell call over many small ones.

## Known limitations

- `resume` reads the board of the checkout it runs in. Run it in the main checkout: in a worktree,
  a claim or Done committed later is missing, so a step can be listed that is already settled.
- `resume` does not look at whether an agent runs, so a launch whose agent never started is listed as
  an unclaimed worker too. Use `worker resume` for it, not the claim: it refuses a claimed task.
- `resume` takes Done as the end of close-out, so follow-ups left unfiled in the handoff of a Done
  task are not listed. File or dismiss them before marking the task Done.
- `resume` finds complete handoffs to merge only in worktrees that still exist on this machine:
  `reports/` is ignored by git and does not travel. A merge whose subject names no task is found
  only through telemetry or the task's `Shipped in code commit` note.
- A follow-up filed by hand under another title and without `Follow-up from <task>` in its
  description is still listed, until the handoff's task is Done.
- [Worker limits](#worker-limits): launches started at the same moment can all pass, because a
  worker is counted once its agent runs. Launch one after another.
- `worker resume` and `worker send` start or continue an agent without checking the limits.
- A worker launched with `--allow-repo-mismatch` into another repository is not counted.
- A worker launched by ravdo 0.4.0 or older under `AGENT_NAME` through Herdr is looked up as
  `<prefix><N>`, so it is not counted.
