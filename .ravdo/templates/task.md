# Task template

Create tasks through `.ravdo/ravdo backlog task create`, never by assigning file ids.
Replace angle-bracket values. Use configured roadmap categories and lanes from `ravdo.toml`.
Task ids and roadmap ids are separate: the CLI assigns the former.

```markdown
## Objective
<One observable outcome and who benefits.>

## Why (user value)
<The problem this slice solves.>

## Scope
<Included behavior, files or boundaries.>

## Out of scope
<Explicit exclusions; follow-up tasks rather than scope growth.>

## Verification
<Failing test first, relevant full suite, check command and human inspection if needed.>

## Decisions
<Applicable ADR/CDR ids and repository-relative paths.>

## Open questions
- [ ] <A question only the operator can answer before launch; delete this section if none.>
```

Pass the filled description with actual newlines as `--description`. Add each observable
criterion with a separate `--ac`. Set `-m <milestone-id>`, `-l P1,size-S,lane-<configured-lane>`
and `--type <type>` as appropriate. Priority is derived from the P-label unless an explicit
`--priority <high|medium|low>` overrides it. Add `--depends-on <returned-task-id>` for real
prerequisites; omit for independent tasks. Create prerequisites first. Human-only judgment
uses `lane-human`; unresolved choices also use `needs-decision` with a question and options.

Example shape (replace placeholders before running):

```text
.ravdo/ravdo backlog task create "[<CATEGORY>-001] First usable outcome" --description "<filled description>" -m <milestone-id> -l P1,size-S,lane-<lane> --type feature --ac "<observable result>" --ac "<verification result>"
```

## Fields

Fill every field that has something real to say; leave the rest empty rather than padding.

| Field | Use |
| ----- | --- |
| Priority | Derived from the P-label: P0 and P1 are `high`, P2 `medium`, P3 `low`. The label stays the ordering the ready list uses. |
| Type | One of `feature`, `bug`, `chore`, `spike`, `docs`, `human` (`human` for `lane-human`). |
| Implementation Plan | Scope decisions and approach, written when the task is claimed (`--plan`). |
| Implementation Notes | Running notes from the coordinator or worker: provider, model and effort at claim, deviations, hotspots (`--append-notes`). |
| Final Summary | At Done: what shipped, the merge commit, how it was checked, what was not verified; the CIR id if one was written, plus follow-up ids. |
| Open questions | Checkbox lines under `## Open questions`: `- [ ]` unanswered, `- [x]` answered (answer after the question), `- [~]` deferred (reason after it). The coordinator asks the unanswered ones in the up-front confirmation; `ready` lists them and `worker launch` refuses the task until each is `[x]` or `[~]`. Workers never edit them. |
| Definition of Done | The project defaults in `backlog/config.yml`; tick each at Done. Add task-specific items only when they differ. |

Read back with `.ravdo/ravdo backlog task <task-id> --plain`, then run `.ravdo/ravdo ready`.
When claiming work, set status and assignee through `backlog task edit` and add the plan with
`--plan`. Check completed criteria with `--check-ac <index>` and append real results with
`--append-notes`; workers leave status In Progress for the coordinator.

For Backlog.md boards, `ready` warns about priority/P-label mismatches and missing types.
`ready`, `check` and `tasks` print how many such warnings there are;
`.ravdo/ravdo ready --warnings` lists each one. Setting Done warns when saved Definition of
Done items remain unchecked. These warnings are advisory: the command still succeeds. Archived
tasks are exempt from field warnings.
