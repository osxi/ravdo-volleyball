# Integration

Reading tier: coordinator.

Integrate one slice at a time from the main checkout, after [wave](wave.md) review. The base branch
moves only to a commit that passed the full check, so the merge and the check happen in a
[temporary worktree](#the-temporary-worktree), never in the main checkout. `worker finish` does steps
3 to 6 and 11 to 13. Never fix conflicts inside a worker's branch.

## Order

1. Untrack anything a worker force-added under `reports/` (`git rm --cached`).
2. Review the handoff, including [decision candidates](#decision-review). A review edge case
   becomes a line under `## Known limitations` in the owning doc (add the section if missing),
   not a task. File a task only for real user impact or the security boundary.
3. Merge in a temporary worktree: `git worktree add --detach <folder> <base branch>`, and there
   `git merge --no-ff feat/<branch>` (with a separate workflow repository, the command
   [below](#separate-workflow-repository)).
4. Before anything else run `git diff --name-only --diff-filter=U`; a conflict marker was once
   committed. Backlog-only conflicts keep main's side; resolve code conflicts there, as the
   coordinator, and `git grep -n '^<<<<<<<\|^>>>>>>>'` before continuing.
5. Still there: copy in the ignored files a check needs, then `.ravdo/ravdo setup`,
   `.ravdo/ravdo format` (commit what it changes) and `.ravdo/ravdo check --full`. Read the result
   line; never chain `check | tail && git commit`. Only when it passed, in the main checkout:
   `git merge --ff-only <the commit you checked>`. After a failure, remove the worktree: the base
   branch never moved.
6. Record outcomes: `.ravdo/ravdo telemetry outcome <ID> <signal> <value>` for `check_full`,
   `corrections` (only when the count of `worker send` rounds is wrong),
   `accepted` (true or false; first-pass means accepted with `corrections` 0), `escalated_to`
   (when you escalated), `regression` (if a later slice finds one), `handoff_complete` and
   `human_intervention` (true or false); add `--jobs a,b` to a `check_full false`, and record each
   full check that failed in a merge by hand, not only the pass that followed (`worker finish`
   records its own). Harvest derives `merged`, post-merge fixes and the merge's shape from git and keeps yours. A slice
   you did yourself has no worker to harvest: run `.ravdo/ravdo telemetry coordinator <ID>`
   instead of step 11; `telemetry suggest` leaves such slices out.
7. Confirm a user can reach the work from a fresh start before marking Done. If not, file a
   follow-up and say so in the Final Summary.
8. Check off the criteria and the Definition of Done items, write the Final Summary
   ([records](records.md): what shipped, merge commit, how checked, not verified), and mark the
   task Done.
9. Only when [records](records.md) calls for a CIR: `.ravdo/ravdo records new cir "Title"
   --from-handoff <handoff>`, add the integration notes, and link it in the Final Summary.
10. File follow-ups only for real user impact or the security boundary (step 2), each with an
    acceptance criterion and a milestone (`-m m-N`):
    `.ravdo/ravdo followups <handoff> [--dry-run]` files the handoff's bulleted Follow-ups and
    refuses items lacking either, or `why: user` / `why: security`. Each task gets type `feature` (or the bullet's `type:`) and the
    description "Follow-up from <task-id>.", read from the handoff's `# <task-id>: <title>`
    heading; an unknown type or a heading without a task id files nothing. Apply `gates.debt_label` when "Not verified" names something a human must judge.
11. Exit the worker (the agent writes its cost totals only on exit), then run
    `.ravdo/ravdo telemetry harvest <ID>`. Command-run data is lost with the worktree, so
    harvest first. With `[telemetry] share = auto`, `worker close`/`finish` then also run
    `telemetry share`, copying the project's records to the user store. Both also copy the
    worker's handoff to the main checkout's `reports/` before removing the worktree and print its
    path; read the CIR draft and follow-ups from there.
12. Close out: `.ravdo/ravdo worker close <ID>` (steps 11 and 12 in one command; it refuses an
    unmerged branch or a dirty worktree). Deleting the merged branch needs `--delete-branch`, which
    only the human enables. Both commands then commit the board and records changes (only the
    paths the board and records adapters advertise, by default `backlog/` and `docs/records/`).
    After you tick the criteria, mark Done and write any CIR, `.ravdo/ravdo worker commit <ID>`
    commits those edits and fails, naming them, when anything else is left uncommitted.
13. Push only per `policy.push_after_integrate` (default false: stop and let the human push).
    When pushed, follow [post-push CI](#post-push-ci) before the next merge.

## Post-push CI

After each push, read the newest hosted CI run for the pushed commit before the next merge.

- **Failure:** fix it or revert the commit, then push the correction and read its run. Do not
  merge on top of a red run.
- **Canceled:** treat the run as superseded and read the newest run for the same commit or the
  push that replaced it. A canceled run alone is not a pass and not a failure.
- **Docs-only:** when the push touches only `backlog/` or docs paths, skip the wait.

`worker finish` does this after its own push: it reads the run with `gh` and prints passed,
failed (the command then fails), canceled, or "CI was not read" (no `gh`, not signed in, no run
or still running at the deadline: never a pass). It skips the wait for a docs-only push.

## Scripted steps

`.ravdo/ravdo worker finish <ID>` runs the mechanical steps once the handoff review is done
(order 3–6 and 11–13 above). It first stops when the branch changes `.ravdo-changelog.json`,
until you review that diff and pass `--changelog-reviewed`
([delegation](delegation.md#integration)). Then, in a [temporary worktree](#the-temporary-worktree),
come `merge --no-ff`, the unmerged-path check, `setup`, `format` (skipped, with a line saying so,
when none is configured) and `check --full`. The base branch is then fast-forwarded to the commit
that passed. After that come the
`check_full` outcome, agent exit, `telemetry harvest`, then removal
of the worktree and the Herdr workspace (closed with `--group`), and one commit of the board and
records changes; the merged branch is deleted only with `--delete-branch`. It harvests and keeps
the handoff (copied to `reports/` in the main checkout, path printed) before removing the
worktree, pushes only when `policy.push_after_integrate` is true, and stops at the first failure.
After a failed check the base branch is where it was and the failure is recorded
([outcomes](telemetry-store.md#outcomes)): correct the slice on its branch and run the
command again. For a worker you merged by hand, `.ravdo/ravdo worker close <ID>`
runs just the close-out half. It prints what remains: reachability, any CIR, follow-ups and Done;
`.ravdo/ravdo worker commit <ID>` then commits those board and records edits.
The agent and its workspace are ended through the launcher's `stop` and `close` verbs
([worker launchers](worker-launchers.md#optional-verbs)). The Herdr calls behind them (`agent exit`,
`workspace list`, `workspace close <id> --group`) are
listed in [delegation](delegation.md#launching-and-watching).

## The temporary worktree

`worker finish` merges and checks in `.ravdo-worktrees/<project>/finish-<id>`, beside the main
checkout, and removes it at the end, also after a failure. One finish runs at a time.

- **Meanwhile** you can claim tasks and edit the board in the main checkout. When the base branch
  moved during the check, finish merges again onto the new commit. If the result differs from what
  was checked only in board or records files, `check`'s quick steps are enough (privacy scan,
  records, board, docs budget and the like). Any other difference gets one more full check; if the
  base branch then moves by more than the board again, finish stops and nothing has landed. It also
  stops when the base branch was rewritten or another branch is checked out.
- **A conflict** leaves this worktree in place, and finish prints its path. Resolve it there, `git
  add` and `git commit` there, and run finish again: it checks your merge and lands it. It stays
  until it has landed, so a failed check of it is corrected there too. To start over, run
  `git worktree remove --force <path>`.
- **What lands is what was checked.** Changes that `format` makes in tracked files are committed and
  land with the merge. Record links that the branch still tracks are left out. New files it makes, and changes `setup` makes in tracked files, are named and
  undone before the check. A check that changes a tracked file stops finish.

Git leaves ignored files out of a new worktree. Each kind a check, `setup`, telemetry or `resume`
uses is handled:

| Ignored in the main checkout | In the temporary worktree |
| ---------------------------- | ------------------------- |
| Single files: `*.local.*` (leak-check patterns), `.env`, a key file | Copied in, up to 10 MB each. The copied files are named, and so is a larger one that stays behind |
| [Record links](records.md#links-in-the-backlogmd-cli) in `backlog/` | Not copied; a check passes without them |
| Folders: `node_modules/`, `.venv/`, tool caches | Not copied, and named. `[commands].setup` must make what a check needs; when it fails, finish stops |
| `.ravdo/` of a pinned framework | Unpacked from the user's cache, as for a worker |
| `reports/check/` (logs, `result.json`) | Written there, then copied to the main checkout, also after a failure: `ravdo resume` reads it |
| `telemetry/` | The check's timings are added to the project's store; the rest is written from the main checkout |
| `reports/workers/`, `reports/finish/` | Read and written in the main checkout only |

## Separate workflow repository

With the workflow in its own repository ([plugins](plugins.md#separate-workflow-folder), ADR-0009),
the same commands work from the code checkout. The code repository gets only the merge; the claim,
`Close out <ID>` and `Record <ID>` commits go to the workflow repository.

- **Message.** The merge says `Merge finished work`: no task id, title or branch. The contract tells
  workers to leave the task id and the branch name out of their commit messages too. Agent
  attribution lines stay. By hand: `git merge --no-ff --no-log -m "Merge finished work" <branch>`.
- **Order.** `worker finish` merges and checks the code in the temporary worktree, moves the code's
  base branch, pushes the code, closes the worker out, notes
  `Shipped in code commit <id>.` on the task, commits the board and records, pushes the workflow and
  reads the code's CI run last. It pushes the workflow only when it pushed the code. When you push by
  hand, push the code first.
- **After a stop** run `worker finish <ID>` again, at whatever step it stopped: it repeats no merge
  or commit. Once the worktree is gone it goes by `reports/finish/<id>.json` in the main checkout, so
  do not delete that file. If a push of the workflow was refused, pull there first.
- **Before launch** the workflow folder must be a clone of its own with a branch checked out; launch,
  `finish`, `close` and `commit` stop before changing anything otherwise. The claim goes to that
  repository's default branch.
- `worker commit` commits later board edits there and pushes nothing. It also fails on uncommitted
  changes in the code checkout.

## Known limitations

- Separate workflow repository: of the commit message rule ravdo checks only task ids. `check`, and
  so `finish` before it pushes, fails on one in a commit that no remote has, a worker's own
  included. A branch name or title without an id passes: read `git log <base>..<branch>` for those.
  When `finish` stops on an id, reword on the branch and run it again: nothing was merged.
- Separate workflow repository: a board whose CLI cannot append a note gets no `Shipped in` line;
  finish prints the line to add and goes on.
- Separate workflow repository: every change of the code's base branch during a check gets a new full
  check. Board commits go to the other repository and do not move it.
- The quick steps after a board-only move do not include your own jobs, such as a leak check in
  `[check.extra]`: a board commit made during the check is not read by it before the push.
- Every finish runs `setup` in a new worktree, so it needs the network whenever `setup` does.
- A check that needs an ignored folder or a submodule that `setup` does not make fails, or skips
  part of its work, in the temporary worktree. A job that then reports `not configured` does not stop
  finish: read the result line.

## Decision review

Before accepting a worker's slice, review its handoff's **CDR candidates** section, including
an explicit “None”. For each candidate, record a disposition and reason in the task's
integration notes (and in the CIR's, if one is written):

1. **Promote** a consequential choice: draft a proposed ADR or CDR with
   `.ravdo/ravdo records new <adr|cdr> "Title"`, carry over rationale and evidence, and link
   the record, candidate and task. Keep it proposed until the human accepts it through the
   [decision flow](decisions.md#proposed-to-accepted).
2. **Dismiss** with a reason, such as an existing accepted record already covering the choice
   (link it), or the choice being a routine implementation detail. Do not silently drop a
   candidate or claim dismissal is human acceptance.
3. For a promoted record, present the proposal to the human. Record acceptance or rejection
   in the record and task; at acceptance file follow-up tasks with criteria and milestones.
   Keep dependent work waiting while the proposal is unresolved. A proposed record waiting
   on the human is a [fork gate](gates.md#when-a-gate-is-due).
4. Run `.ravdo/ravdo records sync`, `.ravdo/ravdo records check` and `.ravdo/ravdo ready` to
   refresh the index, tracker links and pending-decision view. Record remaining human decisions
   explicitly in the integration notes.

## Smoke run

`ravdo smoke` runs `[commands] smoke`: a short real run that catches startup, teardown,
window or network failures that unit tests miss. It is a passthrough like `run` and `shot`,
and it fails with a clear message when no command is configured. Presets (PRE-*) supply the
real command; `ravdo doctor` reports whether one is set.

- Run it before a release and after risky integrations, by hand or from the coordinator.
- Never add it to `[check] jobs` or `[check.extra]`: `check` stays fast and deterministic, and
  it is the only definition of green.
- Keep it bounded: the command sets its own timeout (`ravdo smoke` adds none) and exits
  nonzero on any error or crash.
- Use disposable data only: a temporary directory or a seeded fixture, never real saves,
  session data or a user's home folder.
- The release playbook is still to come: the release task (RV-26) cites this section, and its
  follow-up adds the release trigger.
