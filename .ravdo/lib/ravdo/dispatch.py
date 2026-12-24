"""Command table (ADR-0005): overrides, built-in, project plugins, bundled plugins, PATH."""

import shutil  # noqa: F401  (tests patch shutil.which and subprocess.call through this module)
import subprocess  # noqa: F401
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import (
    board,
    board_backend,
    board_conformance,
    brief,
    changelog_accept,
    check,
    command_conformance,
    config,
    docs_budget,
    doctor,
    followups,
    hotspots,
    init,
    install,
    licensing_add,
    plugins,
    preset_conformance,
    privacy_scan,
    records,
    release,
    resume,
    spelling,
    telemetry,
    upgrade,
    worker,
    workflow,
)

Handler = Callable[[config.Config | None, list[str]], int]


@dataclass(frozen=True)
class Builtin:
    run: Handler
    needs_project: bool = True  # False: works without a ravdo.toml (cfg may be None)


def cmd_version(cfg: config.Config | None, rest: list[str]) -> int:
    print(init.version())
    return 0


def cmd_config(cfg: config.Config, rest: list[str]) -> int:
    """`ravdo config --json`: the only ravdo.toml parser plugins need."""
    if rest not in ([], ["--json"]):
        print("usage: ravdo config --json", file=sys.stderr)
        return 2
    sys.stdout.write(config.to_json(cfg))
    return 0


def cmd_backlog(cfg: config.Config, extra: list[str]) -> int:
    """`ravdo backlog <args>`: backend CLI (backlog-md: Backlog.md at the pinned version)."""
    try:
        return board_backend.resolve(cfg).passthrough(extra)
    except board_backend.BackendError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1


def passthrough(name: str) -> Builtin:
    return Builtin(lambda cfg, rest: check.passthrough_main(cfg, name, rest))


def cmd_test(cfg: config.Config, rest: list[str]) -> int:
    if "--help" in rest or "-h" in rest:
        print("usage: ravdo test [--full] [--jobs N] [args ...]")
        print("\nRun [commands].test; --full uses [commands].test_full when configured.")
        print("--jobs N caps workers via RAVDO_JOBS; other arguments go to the test command.")
        return 0
    return check.passthrough_main(cfg, "test", rest)


BUILTINS: dict[str, Builtin] = {
    "version": Builtin(cmd_version, needs_project=False),
    "init": Builtin(lambda cfg, rest: install.main(rest), needs_project=False),
    "upgrade": Builtin(lambda cfg, rest: upgrade.main(cfg, rest)),
    "doctor": Builtin(lambda cfg, rest: doctor.main(cfg, frozenset(BUILTINS), rest)),
    "config": Builtin(cmd_config),
    "ready": Builtin(
        lambda cfg, rest: board.main(
            rest, cfg, cfg.get("gates", "debt_label"), cfg.get("gates", "threshold")
        )
    ),
    "handoff": Builtin(lambda cfg, rest: brief.handoff_main(rest), needs_project=False),
    "followups": Builtin(lambda cfg, rest: followups.main(rest, cfg)),
    "tasks": Builtin(lambda cfg, rest: brief.tasks_main(rest, cfg)),
    "resume": Builtin(lambda cfg, rest: resume.main(cfg, rest)),
    "backlog": Builtin(cmd_backlog),
    "board": Builtin(lambda cfg, rest: board_conformance.main(cfg, rest)),
    "records": Builtin(lambda cfg, rest: records.main(rest, cfg, cfg.prefix)),
    "release": Builtin(lambda cfg, rest: release.main(cfg, rest)),
    "preset": Builtin(lambda cfg, rest: preset_conformance.main(cfg, rest)),
    "telemetry": Builtin(lambda cfg, rest: telemetry.main(rest, cfg)),
    "scan": Builtin(lambda cfg, rest: privacy_scan.from_config(cfg)),
    "check": Builtin(lambda cfg, rest: check.main(cfg, rest)),
    "changelog": Builtin(lambda cfg, rest: changelog_accept.main(cfg, rest)),
    "licensing": Builtin(lambda cfg, rest: licensing_add.main(cfg, rest)),
    "command": Builtin(lambda cfg, rest: command_conformance.main(cfg, rest)),
    "spelling": Builtin(lambda cfg, rest: spelling.main(cfg)),
    "hotspots": Builtin(lambda cfg, rest: hotspots.main(cfg)),
    "docs-budget": Builtin(lambda cfg, rest: docs_budget.main(cfg, rest)),
    "worker": Builtin(lambda cfg, rest: worker.main(cfg, rest)),
    "workflow": Builtin(lambda cfg, rest: workflow.main(cfg, rest)),
    "instructions": Builtin(lambda cfg, rest: workflow.instructions(cfg, rest)),
    "test": Builtin(cmd_test),
    **{name: passthrough(name) for name in ("setup", "format", "lint", "run", "shot", "smoke")},
}


def dispatch(cmd: str, rest: list[str], cfg: config.Config | None) -> int | None:
    """Run `cmd` from the first place that has it; None if absent. cfg is None outside a project."""
    builtin = BUILTINS.get(cmd)
    if cfg is None:
        if builtin and not builtin.needs_project:
            return builtin.run(None, rest)
        hint = "run init first"
        if config.code_root(Path.cwd()):  # installed, but ravdo.toml is not here
            hint = (
                "if this project keeps its workflow in a separate repository, clone that and set "
                f"its path with {config.SET_LINK}; otherwise restore ravdo.toml"
            )
        print(f"ravdo: no ravdo.toml here or above ({hint})", file=sys.stderr)
        return 1
    value = plugins.override(cmd, cfg)
    if value:
        path = plugins.override_path(cfg, value)
        if not path.is_file():
            print(f"ravdo: [commands.override] {cmd} = {value!r}: no such file", file=sys.stderr)
            return 127
        return telemetry.timed(cfg, cmd, False, lambda: plugins.run(path, rest, cfg))
    if builtin:
        return builtin.run(cfg, rest)
    path = plugins.find(cmd, cfg)
    return telemetry.timed(cfg, cmd, False, lambda: plugins.run(path, rest, cfg)) if path else None
