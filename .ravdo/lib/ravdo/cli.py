"""The `ravdo` command line. Commands resolve through the dispatch table (dispatch.py, ADR-0005)."""

import sys
import tomllib

from . import config, dispatch, modules, plugins

USAGE = """usage: ravdo <command> [args]

  init [dir] [--yes] [--allow-dirty] [--name N] [--prefix AB] [--stack S] [--kind K]
       [--agents A,B] [--push yes|no] [--spelling off|en-US] [--license open|closed]
       [--license-check yes|no] [--allowlist MIT,ISC]
       [--board-backend NAME] [--changelog PATH] [--workflow PATH]
                          install ravdo into dir (default .) and commit it; asks on a TTY
                          (--workflow: keep the workflow in a separate private repository)
  init [dir] --self       set up the ravdo repo itself as a ravdo project
  workflow external <path> | internal
                          move the workflow to its own repository, or back (commits in both)
  framework pin | commit  track only ravdo's version and checksum in git, or all of its files
  instructions            print AGENTS.md and CLAUDE.md, wherever the project keeps them
  upgrade [--check] [--to vX] [--from path|url] [--force] [--sync-agents]
                          move .ravdo/ to a newer release (refuses local edits);
                          --sync-agents re-syncs agent files to [project] agents
  doctor                  check tools, configuration, plugins and overrides
  config --json           the resolved ravdo.toml as JSON (for plugins)
  ready [--lane X] [--brief] [--warnings]   the board's ready list (fails on board problems);
                          advisory warnings print as a count unless --warnings lists them
  tasks [--brief] [--status S] [--lane X]   list board tasks (--brief: id, title, labels)
  handoff <file>          digest of a worker handoff; warns without a final HANDOFF COMPLETE
  followups <handoff> [--dry-run]   file Follow-ups as tasks (criterion, milestone, why)
  resume [--json] [--write]   one-screen state digest (--write: reports/resume.md)
  backlog <args>          the board backend's CLI (default backlog-md: Backlog.md via npx)
  board conformance [name|path]   run the board backend conformance suite ([board] backend)
  check conformance [name|path]   run the check runner conformance suite ([check] runner)
  board <verb> [args]     call a board backend verb and print its JSON
  records sync [--check] | check | new <adr|cdr|cir> <title>
  records template spike  print the spike task template with the project prefix
  records conformance [name|path]   run the records store conformance suite ([records] store)
  check [--full] [--timeout S] [--jobs N] [--no-time-budgets]
  changelog accept <version> [--file <path>]
                          record a reviewed correction of a released changelog section
                          (writes .ravdo-changelog.json; commit it)
  licensing add <file> --license L --source S --author A [--update]
                          register a third-party file with its hash and credit it
  setup                   run [commands].setup: install pinned tools and dev requirements
  format | lint | test [--full] [--jobs N] | run | shot | smoke   run the [commands] entry
  telemetry harvest|outcome|report|prices|suggest   worker telemetry (see `ravdo telemetry`)
  telemetry share [--yes]   copy this project's records to the user store ([telemetry] share)
  telemetry conformance [name|path]   run the telemetry store conformance suite
  worker launch|resume|watch|finish|close|commit|refresh|conformance   watch, integrate,
                          close out, commit, rebase an idle worker's branch
  worker read <ID>        show what a worker is doing, from its pane or its log
  worker send <ID> "<message>"   give a worker a correction in the same session
  worker approve <agent> [--once|--always|--deny]   answer or escalate a worker approval prompt
  release plan|publish|conformance   plan a release / submit a human-authorized plan / test adapter
  preset conformance [name|path]   run the preset suite (default: the preset init used)
  worker monitor conformance [name|path]   run the worker monitor conformance suite
  worker notifier conformance [name|path]  run the worker notifier conformance suite
  scan                    privacy scan
  spelling | hotspots     US wording lint or configured file line budgets
  docs-budget [--baseline]
                          agent-facing document word budgets; --baseline accepts existing
                          over-budget CIRs and tasks (writes .ravdo-docs-budget.json; commit it)
  version
  <name> [args]           a plugin: ravdo-<name> in .ravdo-plugins/, .ravdo/plugins/ or PATH
                          ([commands.override] replaces any command; see docs/process/plugins.md)
"""


def load_config(cmd: str) -> tuple[config.Config | None, int]:
    """(config or None outside a project, 0) or (None, exit code) when ravdo.toml is broken."""
    found = None
    try:
        found = config.locate()
        return (config.load(*found) if found else None), 0
    except (config.LinkError, tomllib.TOMLDecodeError, OSError) as err:
        builtin = dispatch.BUILTINS.get(cmd)
        if builtin and not builtin.needs_project:
            return None, 0
        where = f"{found[1] / config.CONFIG_NAME}: " if found else ""
        print(f"ravdo: {where}{err}", file=sys.stderr)
        return None, 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    cmd, rest = argv[0], argv[1:]
    cfg, rc = load_config(cmd)
    if rc:
        return rc
    try:
        result = dispatch.dispatch(cmd, rest, cfg)
    except modules.LoadError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    if result is None:
        print(
            f"ravdo: unknown command {cmd!r}: no built-in, no override and no ravdo-{cmd} in "
            f"{plugins.where(cfg)}\n{USAGE}",
            file=sys.stderr,
        )
        return 2
    return result


if __name__ == "__main__":
    sys.exit(main())
