# CLAUDE.md

<!-- ravdo:begin -->
## Claude Code (managed by ravdo 0.2.0)

Read `AGENTS.md` first; it applies fully. Claude Code specifics:

- Run project commands only through `.ravdo/ravdo` (configured in `ravdo.toml`).
- `.ravdo/ravdo check` prints one line per job and the full log only for failures; every log is in
  `reports/check/`. Workers run it unpiped to avoid approval prompts.
- When a headless test run hangs, run suites one at a time to find the one that does.
- Coordinating parallel workers (Herdr worktrees, contracts, integration):
  `.ravdo/docs/process/delegation.md`.
<!-- ravdo:end -->
