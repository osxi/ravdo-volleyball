# Automation audit

Reading tier: coordinator.

The rule: automate everything except pushing to a remote, and ask every question up front.
Each process step is listed once as **automated**, **to automate** (with the follow-up that
owns it) or **intentionally manual** (with the reason). Re-run the audit when a step is added or
a follow-up lands; a new manual step needs a row.

Pushing stays opt-in: `policy.push_after_integrate` (default false) decides, never an
automation. Branch deletion stays opt-in too (`worker close --delete-branch`).

| Step | Status | How, or why not |
| ---- | ------ | --------------- |
| Pick ready work, fork-gate and gate-due hints | automated | `ready` lists ready tasks, open questions, decisions, proposed records and `HUMAN GATE DUE` |
| Up-front confirmation (provider, model, effort, open questions) | intentionally manual | The human's go is the one prompt; `ready` and `telemetry suggest` prefill it, `worker launch` refuses unanswered questions |
| Claim the task on the main branch | automated | `worker launch` claims on the base branch (In Progress, assignee, provider/model/effort note) and commits the task file alone; it prints the command only when it cannot |
| Worktree, workspace, agent start, contract | automated | `worker launch` |
| Watch, BLOCKED/READY events, idle and gone detection | automated | `worker watch`, monitor and notifier adapters |
| Approval prompts inside a wave | automated | `worker approve` answers by policy and escalates only what it cannot judge |
| Stale Codex branch refresh | automated | `worker refresh <ID>` rebases an idle worker's worktree on the base branch; a conflict aborts the rebase and lists the files |
| Handoff read | automated | `ravdo handoff <file>` summarizes the required headings |
| Handoff review and correction round | intentionally manual | Accepting a slice is a judgment call; the correction text is a template |
| CDR candidate disposition | intentionally manual | Promotion needs human acceptance ([decisions](decisions.md)) |
| Merge, format and `check --full` in a temporary worktree (after `setup`), moving the base branch, `check_full` outcome (a failure too) | automated | `worker finish` |
| Agent exit, telemetry harvest, worktree and workspace removal | automated | `worker finish` and `worker close` |
| Telemetry share to the user store | automated | `[telemetry] share = auto`, run by `worker finish` and `worker close` |
| Telemetry outcome `corrections` | automated | `worker send` counts each round; a number the coordinator records replaces the count |
| Telemetry outcomes `accepted`, `escalated_to` | intentionally manual | They record the coordinator's judgment of the slice |
| Telemetry for slices the coordinator does itself | intentionally manual | No worker exists to trigger it; a Done edit with no telemetry attempt on record prints the one command, `telemetry coordinator <ID>`, which the coordinator runs (`telemetry suggest` excludes it) |
| Reachability from a fresh start | intentionally manual | Needs someone to try the work; `lane-human` checks cover what a person must see |
| Tick criteria and Definition of Done, Final Summary, mark Done | intentionally manual | Done is the coordinator's acceptance; it is one `backlog task edit` command |
| CIR, when one is needed | to automate (RV-139) | `records new cir` scaffolds; the content is copied from the handoff draft by hand |
| File follow-ups | automated | `followups <handoff>` files each Follow-ups bullet with criteria, a milestone, a type and a description naming the handoff's task; an item missing a criterion, a milestone or `why:` (`user` or `security`) is reported and nothing is filed |
| Records index and tracker links | automated | `records sync`; `check` runs `records sync --check` |
| Commit board and records changes after close-out | automated | `worker finish` and `worker close` commit only the board and records adapters' `paths` (default `backlog/`, `docs/records/`); `worker commit` commits later CIR and Done edits |
| Push to a remote | intentionally manual | Opt-in: `policy.push_after_integrate`; the human pushes by default |
| Read the CI run after a push | automated | `worker finish` reads the hosted run with `gh` after its own push; read it by hand after a push you make yourself |
| Delete the merged branch | intentionally manual | Opt-in: `worker close --delete-branch`, enabled only by the human |
| Privacy scan, leak check, docs budgets, hotspots, tests, lint | automated | `check` |
| Human gates | intentionally manual | Judged by a person by definition; `ready` says when one is due |
| Release and publish | intentionally manual | Plan-only adapter; the release decision is the human's (RV-26, RV-129) |
| Upgrade ravdo and migrate config | automated | `ravdo upgrade` and the migration runner |

