# Kickoff

Reading tier: coordinator.

Run this playbook when a person says “run the kickoff”. This is an agent-led conversation,
not a CLI subcommand: the agent leads (it asks, summarizes and drafts) and the human answers
and accepts or amends each record. After installation read `AGENTS.md`, `ravdo.toml`, the
records index and applicable decisions; run `.ravdo/ravdo doctor` and `.ravdo/ravdo ready`.
Never silently contradict an accepted decision or claim a `lane-human` task.

## Shared working method

Ask two or three related questions per round, summarize the answers, then continue:

1. Who is the user, what job do they need done, and what is the smallest useful outcome?
2. What constrains runtime, deployment, persistence, budget, privacy and licensing?
3. What matters most, what is out of scope, and what must a person judge?

Distinguish confirmed answers, provisional assumptions and unresolved choices. Do not invent
approval for a stack, paid service or release. Keep framework playbooks/templates in `.ravdo/`;
write project outcomes in `docs/`, `backlog/` and `ravdo.toml`. Do not customize managed files.
Use synthetic examples, never credentials or private data.

Use [decisions.md](decisions.md) during planning: draft ADRs/CDRs before splitting work into
tasks, create time-boxed spikes for missing evidence, and keep proposals waiting for explicit
human acceptance. At acceptance record the answer in the record and task and file follow-ups
with criteria and milestones.

## Research notes

Create `docs/research/` with a short `README.md` during kickoff, before any spike starts. The
README says the folder holds investigation write-ups: one plain markdown note per question, named
`YYYY-MM-DD-slug.md`, with a date, the question, what was found and the sources. Spikes write
their findings there; records and decisions cite the note by its repository-relative path
instead of repeating its findings. Notes are project-owned docs, so the privacy scan applies and
they use synthetic data only.

## New project

1. Interview in the rounds above. Agree the first usable slice and explicit non-goals.
2. Fill `docs/product/vision.md` with purpose, users and jobs, pillars, main journeys and
   non-goals. Mark assumptions provisional. Fill `docs/process/charter.md` with ordered
   priorities and working agreements so later tradeoffs have a rule to follow.
3. Run `.ravdo/ravdo records new adr "Stack and layers"`. In a fresh project this creates
   ADR-0001; never overwrite or renumber an existing record. Describe the stack, layer
   responsibilities, dependency direction, storage and check strategy, alternatives and
   consequences. Keep it proposed until human acceptance; update both status fields together.
   Use CDRs for consequential product/process choices. Link records from affected tasks.
4. Check `ravdo.toml` against the choices: project prefix, roadmap categories, lanes,
   commands and policy. Establish a runnable baseline gate, or seed a task to establish it;
   do not report a missing or failing gate as green.
5. Run `.ravdo/ravdo backlog milestone list --plain` and reuse appropriate milestones.
   Add missing outcome milestones with
   `.ravdo/ravdo backlog milestone add "First usable slice"`; use the returned id in tasks.
   Include engineering health and human verification, then release if in scope.
6. Seed 10–20 small vertical tasks using the [task template](../../templates/task.md).
   Cover the first journey, baseline checks, foundations, docs and human gates. Each task
   needs a configured roadmap id in its title, milestone, scope, acceptance criteria and
   verification. Apply priority, size and lane labels. Create foundations first, then use
   returned task ids as dependencies; keep the graph acyclic. Reserve `lane-human` for
   human judgment. Unresolved choices get `needs-decision` tasks with a question, options
   and an acceptance criterion.
7. Review the vision, priorities, records and milestone outcomes with the human. Fix
   inconsistencies rather than expanding the first slice to fill a task count. Apply the
   shared exit condition below.

## Existing project

1. Begin with read-only discovery: project instructions, docs, manifests, entry points,
   tests and CI configuration. Inventory TODOs and known issues without copying private
   data or issue authors. Do not refactor, install dependencies or change application behavior.
2. Present an evidence-based summary of what runs, layer boundaries, storage, interfaces,
   tests and unknowns. Use the interview rounds to confirm users, direction and priorities.
   Separate observed behavior from desired changes.
3. Write `docs/architecture.md` with the observed stack, entry points, layers, dependency
   direction, data flow, check commands and gaps. Cite repository-relative evidence paths.
   Fill or reconcile `docs/product/vision.md` and `docs/process/charter.md` without silently
   replacing established project decisions.
4. Create retroactive ADRs with `records new adr`: say retroactive in Context, cite observed
   evidence, and distinguish known rationale from unknown history. They document the current
   architecture, not approval of a redesign. Keep uncertain decisions proposed for human
   review; preserve existing ADR-0001.
5. Create a make-check-green task with acceptance criteria requiring configured commands
   and `.ravdo/ravdo check --jobs 4` to print `All checks passed.`, or `Checks passed;` naming only
   jobs the human agreed the project does without; verification must include
   relevant full suites. If the baseline is already green, record the actual command/result
   instead of inventing repair work. Run configured checks after discovery only when their
   local effects are understood and authorized.
6. Triage TODOs/issues with the human: discard obsolete items, deduplicate and import only
   actionable work through `backlog task create`. Include a safe source reference and a
   testable outcome, not a raw dump. Assign milestones, roadmap ids, labels and dependencies
   as for a new project. Depend on baseline repair where needed. Do not force an existing
   backlog into 10–20 tasks.
7. Review the resulting map and tasks, then apply the exit condition. Implementation and
   baseline repairs are later tasks, not hidden kickoff work.

## Exit condition

- Vision and ordered charter priorities exist; an existing project also has architecture.md.
- `docs/research/README.md` exists, so findings have a home before decisions rest on them.
- Stack/layer decisions are recorded with acceptance or unresolved status stated honestly.
- Milestones and actionable tasks have roadmap ids, labels, dependencies, acceptance criteria
  and verification. Human decisions are visible rather than guessed.
- Run `.ravdo/ravdo records sync`, `.ravdo/ravdo records check`, then `.ravdo/ravdo ready`.
  Fix validation errors until `ready` exits successfully with no board problems. “Clean”
  means valid, not empty or all Done; human-gate hints may remain. Confirm an actionable
  starting task, or report the human decision blocking all work.
- Summarize outputs, next ready task, unresolved decisions and actual baseline check status.
  A clean ready list does not prove the application check is green. Use the
  [handoff template](../../templates/handoff.md) for durable state and the
  [records playbook](records.md) for when completed work needs a CIR.

## ravdo's own seed as a worked example

The project-owned vision and charter are `docs/product/vision.md` and
`docs/process/charter.md`. ADR-0001 defines managed versus project-owned layers; ADR-0003
records the stack and ADR-0004 explains self mode. These separate records cover the stack
and layers outcome without rewriting an accepted ADR into the example title above.

The initial RV-1–RV-26 seed exceeds the 10–20 target because it includes later installation,
presets and release work. Preserve valid history rather than deleting tasks to meet a
starting-size guideline. Bootstrap is m-0; engineering health and human checks are m-1
and m-2; installation, playbooks, telemetry, presets and release are m-3 through m-7.
RV-10 depends on RV-7; RV-24 and RV-25 depend on RV-10. Roadmap ids, scoped descriptions,
labels, milestones and acceptance criteria use the same task contract as this playbook.
Later tasks extend the seed. `ready` validates the current board. RV-25 remains the human
exercise of a fresh kickoff; RV-2 owns installation into a new consuming project.
