---
id: doc-cir-3
title: 'CIR-0003: Release preparation: CI, builds and documents'
type: other
created_date: '2026-12-23'
---

# CIR-0003: Release preparation: CI, builds and documents

Status: done 2026-12-23 · Tasks: RV-11, RV-12, RV-13 (one criterion open) · Decisions: ADR-0001, CDR-0001 · Commits: 37a30c4, 2f95e75, and the RV-12 commit that adds this record

**Scope / outcome.** The repository explains itself, checks itself on GitHub once pushed, and builds
for three systems with one command.

**Changes.** `.github/workflows/check.yml`, `tools/build.sh`, `export_presets.cfg`,
`tools/notices.gd`, `README.md`, `CONTRIBUTING.md`, `docs/architecture.md`, `LICENSE`. Also fixed: the
ball's trail collapsed during a pause.

**Verification.**
- In a clean clone: import, setup, lint, test, smoke, format, shot, check and run all worked, and the
  build script downloaded the templates, checked them and made all three zips.
- The controller example in `docs/architecture.md` was copied into a clone and passed lint and tests.
- The macOS app starts and its ad hoc signature verifies. Its game pack holds no tests, tools or
  add-ons, and plays a full match when run by the regular Godot binary.
- RED was captured for the trail fix.
- Not verified: a match played in the exported macOS app (RV-13 criterion 4, moved into RV-14); the
  Windows and Linux builds; the workflow on GitHub.

**Deviations.** `docs/images/match.png` is a committed screenshot, which `AGENTS.md` otherwise forbids.
RV-12 asks for it, and the game generated it.

**Discoveries and limits.** Exported builds ignore `--script`, so a driver script cannot test them.

**Follow-ups.** RV-14, RV-15.
