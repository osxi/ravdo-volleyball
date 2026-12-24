# Spikes and decisions

Reading tier: coordinator.

Use a named decision step whenever planning identifies a choice worth preserving. The agent
drafts the record; the human accepts or rejects it. Recording the choice does not grant approval.
Use [records.md](records.md) to choose an ADR (architecture) or CDR (product, design, process or
tooling). This playbook does not decide which choices deserve records.

## Planning before tasks

During kickoff or a planning session, draft the relevant ADRs/CDRs **before** splitting the work
into implementation tasks. Run `.ravdo/ravdo records new adr "Title"` or
`.ravdo/ravdo records new cdr "Title"`, describe context, options, recommendation and consequences,
and link the planning or decision task. Keep uncertain assumptions explicit. If evidence is
missing, create a spike rather than assuming an answer. Independent work may proceed; work that
depends on an unresolved choice waits for acceptance. A record cites its research note in
`docs/research/` instead of repeating the findings there.

## Spike tasks

A spike is a time-boxed question that ends in a proposed ADR or CDR, not a feature. Name one
question, a concrete time box, evidence to gather and the record to produce. Experiments are
disposable evidence; production implementation belongs in follow-up tasks. When the time box
expires, stop, record findings and unknowns, and propose an answer or a further scoped spike.
An inconclusive result is valid evidence; it is not permission to extend the time box silently.

Run `.ravdo/ravdo records template spike` for the [spike task template](../../templates/spike.md)
with `project.prefix` filled in. Fill its placeholders and create the task through
`.ravdo/ravdo backlog task create`, with a configured roadmap id, milestone, lane and acceptance
criteria as in the [task template](../../templates/task.md). The records tool prints the template;
it does not create a task or make the decision. Use `needs-decision` when the task is waiting
on the human, not while the worker can still gather evidence. Never claim `lane-human` tasks.

## Proposed to accepted

1. The planning agent or spike worker drafts the record with frontmatter `status: proposed`
   and body `Status: proposed`. Link the task and evidence. The spike's findings go in a
   research note under `docs/research/`, and the record cites that note instead of repeating
   it. A spike's research is complete when its record and research note exist; do not claim
   the recommendation has been accepted.
2. The coordinator presents the proposal and its unresolved tradeoffs to the human. Proposed
   records appear as waiting on the human in the records index and `.ravdo/ravdo ready`, even
   without a `needs-decision` task. This is a [fork gate](gates.md#when-a-gate-is-due).
3. Only the human accepts or rejects the proposal. After an explicit answer, the coordinator
   records its date and evidence (for example a repository-relative decision-task reference)
   in the record's **Acceptance** section and the linked task's notes. State the answer in both;
   do not infer acceptance from silence, a passing check or completion of a spike.
4. Finalize the status change in one coordinator step: update both status fields together to
   `accepted` or `rejected`, then run `.ravdo/ravdo records sync --check`. This refreshes the
   records index and board links and validates the result; fix any reported problems before
   committing the record and the index together (git ignores the links). Workers should not need to repair
   the index in their implementation slices. Use the same command after later status changes
   to `superseded` or `deprecated`. At acceptance, immediately
   file any implementation or investigation follow-up tasks with acceptance criteria and a
   milestone; link their ids in the record and source task. Record “None” if none are needed.
   Dependent tasks must reference the accepted decision before work starts. Rejected proposals
   retain the reason and any resulting tasks; they do not authorize implementation.
5. Run `.ravdo/ravdo ready` to review the remaining gates.
   Accepted choices are authoritative: supersede them with a new proposal rather than silently
   changing the decision. Preserve the old acceptance and add the superseding record link.

## Choices discovered during implementation

Workers list **CDR candidates** in every handoff, or explicitly write “None”. Each candidate
names the choice, rationale, alternatives, consequences, evidence and affected task. This is
a nomination, not an accepted record. Include possible ADRs here when the choice is architectural.
At [integration](integration.md), the coordinator promotes or dismisses each candidate with a
reason. Promotion drafts a proposed ADR/CDR for human review and links it from the handoff/task;
it never grants acceptance. An unresolved human decision blocking the task stops dependent work.
