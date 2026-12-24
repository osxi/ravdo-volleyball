# AGENTS.md

Rules for any AI agent or human working in ravdo-volleyball.

<!-- ravdo:begin -->
## Working agreements (managed by ravdo 0.6.0)

This block is owned by ravdo and replaced on `.ravdo/ravdo upgrade`. Put project rules outside it.
Everything runs through `.ravdo/ravdo` (project settings: `ravdo.toml`).

### Before you start
- `.ravdo/ravdo doctor`. Pick work from the board: `.ravdo/ravdo ready`, then read the task
  (`.ravdo/ravdo backlog task RV-N --plain`). **The task is the contract**: objective, scope,
  acceptance criteria, plan. Stay inside it; other work waits for its own task.
- An edge case is a line under `## Known limitations` in the owning doc (add the section if
  missing), not a task. File a task only for real user impact or the security boundary.
- Read the decision records the task references (`docs/records/README.md`). Never silently
  contradict an accepted ADR/CDR: propose a superseding one instead.
- `lane-human` tasks are reserved for the human. Never claim them.

### While you work
- **TDD**: write the failing test first and run it (RED), make it pass (GREEN), refactor. If you
  could not capture RED, say so in your handoff.
- Small, focused changes; keep hotspot files within their budgets in `ravdo.toml [hotspots]`.
- **See your work**: for anything a user sees, run `.ravdo/ravdo shot` (when the project defines
  it) or the app itself. Say what you could not verify (feel, look, anything not seen running).
- Report real results. Never claim a check passed that you did not run.

### Finishing
- `.ravdo/ravdo format`, then `.ravdo/ravdo check --jobs 4` (must exit zero; `All checks passed.`
  means every job ran; `Checks passed; ...` names jobs that did nothing. Hand off with either and
  copy the line; fix the second first only when your change is why a job is named);
  format and lint run first; workers share one machine, so concurrent checks split its CPUs and
  `--jobs N` caps how many jobs run at once. The test command reads either as `RAVDO_JOBS`. The
  coordinator runs `.ravdo/ravdo check --full` on the merged result before main moves to it.
- Read the result line before committing: never chain `check ... | tail && git commit`.
- Small commits with meaningful messages. Workers never push, add remotes or publish; the
  coordinator pushes according to `ravdo.toml [policy]`.
- Write a CIR only when `.ravdo/docs/process/records.md` calls for one; otherwise the task's Final
  Summary is enough (workers answer under `## CIR draft` in the handoff).
- Say whether a user can reach your work from a fresh start in normal use; if not, why, and the
  follow-up that makes it reachable.
- Update the task: check off acceptance criteria and add notes; the coordinator marks it Done.
  A delegated worker leaves notes in the handoff instead; the coordinator owns the task file.

### Privacy and licensing
- Synthetic data only. No secrets, emails, personal names or home paths in the repo; never commit
  saves, screenshots, diagnostics or session logs (`reports/` and `telemetry/` are ignored).
  `.ravdo/ravdo scan` runs inside `check`.
- Third-party code, assets and dependencies land only when their license is on the allowlist in
  `ravdo.toml [licensing]` (no copyleft or non-commercial unless the project says so) and they are
  credited. Never copy code from other projects or answers. Unsure: stop and flag `needs-decision`.

### Board (Backlog.md)
- Use `.ravdo/ravdo backlog ...` (pinned version). Claim: `task edit RV-N -s "In Progress"
  -a @name`. Keep a roadmap id in every title (`[EN-012] ...`; categories in `ravdo.toml [board]`).
  Labels: `P0`..`P3`, `size-S/M/L`, `lane-*`, `needs-decision` (waits on the human), `playtest-debt`
  (Done, but a human still has to judge something). Follow-ups get acceptance criteria and a
  milestone (`-m m-N`); `ready` fails on a task without them. Don't hand-edit ids.

### Process docs
Worker reading: this file and explicitly linked project rules, the assigned task, only its
referenced decision records, and `.ravdo/templates/handoff.md` for the handoff. A provider's
entry file applies to that provider. Read source and tests as needed for the task.
Worker references in `.ravdo/docs/process/`: records, checks, plugins, licensing (on demand).
Coordinator-only playbooks: worker-contract, delegation, gates, kickoff. Each doc marks its tier.
Project charter, lessons and vision live in `docs/`; they are not worker prerequisites.
`ravdo.toml [docs_budget]` caps entry docs, handoffs, CIRs and task descriptions in words;
`.ravdo/ravdo docs-budget` also runs in `check`.
<!-- ravdo:end -->

## Project rules

<!-- Rules that belong to this project only: layers, conventions, forbidden patterns, how to
     run and look at the app. Anything outside the ravdo block above is yours; ravdo never
     touches it. -->

- Keep the simulation layer pure: rules and state live in plain scripts with no scene tree, rendering or input access, so they run headless.
- Keep it deterministic: one seeded random source passed in, a fixed tick, no wall-clock reads; the same seed and inputs give the same result.
- Keep content as data: items, levels and tuning live in resources or data files, not in code.
- Presentation reads the simulation and never changes it except through its commands.

A change to feel, look or sound cannot be judged from tests: take a shot with `.ravdo/ravdo shot`, and label the task `playtest-debt` until a human has played it.
