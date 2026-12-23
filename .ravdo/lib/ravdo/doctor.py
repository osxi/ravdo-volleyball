"""`ravdo doctor`: tools, configuration, plugins and overrides."""

import importlib.util
import shutil
import sys

from . import (
    adapter,
    board_backend,
    check_runner,
    config,
    doctor_checks,
    launcher,
    monitor,
    notifier,
    plugins,
    presets,
    records_store,
    release,
)
from .telemetry import store as telemetry_store


def main(cfg: config.Config, builtins: frozenset[str] = frozenset()) -> int:
    bad = 0

    def line(ok: bool, text: str, required: bool = True) -> None:
        nonlocal bad
        print(("ok      " if ok else ("MISSING " if required else "missing ")) + text)
        bad += (not ok) and required

    line(sys.version_info >= (3, 11), f"python {sys.version.split()[0]} (needs 3.11+)")
    line(shutil.which("git") is not None, "git")
    line((cfg.root / ".ravdo").exists(), ".ravdo (the framework folder)")
    line(bool(cfg.get("project", "name")), f"project name {cfg.get('project', 'name')!r}")
    for name, cmd in cfg.get("commands", default={}).items():
        if cmd and isinstance(cmd, str):
            exe = cmd.split()[0]
            line(shutil.which(exe) is not None, f"commands.{name}: {exe}", required=False)
    board_lines(cfg, line)
    runner_lines(cfg, line)
    records_lines(cfg, line)
    telemetry_lines(cfg, line)
    launcher_lines(cfg, line)
    release_lines(cfg, line)
    monitor_lines(cfg, line)
    notifier_lines(cfg, line)
    backend_lines(cfg)
    plugin_lines(cfg, line, builtins)
    integrity_report(cfg, line)
    if cfg.is_self:
        print("ok      self-hosted (managed files are the working tree)")
        status = "available" if ruff_available() else "not installed"
        print(f"info    ruff {status} (dev-only; requirements-dev.txt)")
    setup_hint(cfg)
    print("doctor: clean" if not bad else f"doctor: {bad} problem(s)")
    return 1 if bad else 0


def integrity_report(cfg: config.Config, line) -> None:
    """INS-004 findings: managed files, ravdo.toml keys, board capabilities, tools, new tag."""
    doctor_checks.integrity_lines(cfg, line)
    doctor_checks.config_key_lines(cfg, line)
    doctor_checks.capabilities_lines(cfg, line)
    doctor_checks.tool_lines(cfg)
    doctor_checks.release_lines(cfg)


def ruff_available() -> bool:
    return importlib.util.find_spec("ruff") is not None


def setup_hint(cfg: config.Config) -> None:
    """Point at `ravdo setup` when it is configured and a command needs ruff that is missing."""
    commands = cfg.get("commands", default={})
    uses_ruff = any("ruff" in v for v in commands.values() if isinstance(v, str))
    if commands.get("setup") and uses_ruff and not ruff_available():
        print("fix: .ravdo/ravdo setup")


def backend_lines(cfg: config.Config) -> None:
    """Report current choices, not future adapter settings or availability probes."""

    def entry(seam: str, default: str, command: str | None = None) -> None:
        override = plugins.override(command, cfg) if command else None
        active = f"command override -> {override}" if override else default
        print(f"info    {seam}: {active}")

    entry("check runner", runner_text(cfg), "check")
    for name, label in (
        ("test", "test command"),
        ("test_full", "full test command"),
        ("format", "format command"),
        ("smoke", "smoke command"),
    ):
        fallback = name == "test_full" and not cfg.get("commands", name)
        key = "test" if fallback else name
        active = f"project shell ([commands].{key})" if cfg.get("commands", key) else "unconfigured"
        if fallback:
            active += " (falls back to test)"
        entry(label, active, "test" if name == "test_full" else name)
    entry("worker launcher", launcher_text(cfg), "worker")
    entry("worker monitor", monitor_text(cfg), "worker")
    entry(
        "notifier",
        "unknown (worker command override)"
        if plugins.override("worker", cfg)
        else notifier_text(cfg),
    )
    entry("presets", presets.doctor_text(cfg))
    entry("release/publish", release_text(cfg), "release")


def release_text(cfg):
    value = cfg.get("release", "adapter", default=release.DEFAULT)
    try:
        selected = release.resolve(cfg)
        return (
            f"{value} (bundled, plan-only)" if selected.in_process else f"{value} ({selected.path})"
        )
    except adapter.AdapterError:
        return f"{value} (not found)"


def release_lines(cfg, line):
    try:
        selected = release.resolve(cfg)
        line(
            plugins.executable(selected.path), f"release adapter {selected.name} ({selected.path})"
        )
    except adapter.AdapterError as err:
        line(False, str(err))


def records_lines(cfg, line):
    try:
        store = records_store.resolve(cfg)
        where = "bundled" if store.in_process else str(store.path)
        line(
            store.in_process or plugins.executable(store.path),
            f"records store {store.name} ({where})",
        )
    except adapter.AdapterError as err:
        line(False, str(err))


def telemetry_lines(cfg, line):
    try:
        store = telemetry_store.resolve(cfg)
        where = "bundled" if store.in_process else str(store.path)
        line(plugins.executable(store.path), f"telemetry store {store.name} ({where})")
    except adapter.AdapterError as err:
        line(False, str(err))


def launcher_text(cfg):
    value = cfg.get("worker", "launcher", default=launcher.DEFAULT)
    try:
        selected = launcher.resolve(cfg)
        return f"{value} (bundled)" if selected.in_process else f"{value} ({selected.path})"
    except adapter.AdapterError:
        return f"{value} (not found)"


def launcher_lines(cfg, line):
    try:
        selected = launcher.resolve(cfg)
        line(
            plugins.executable(selected.path), f"worker launcher {selected.name} ({selected.path})"
        )
    except adapter.AdapterError as err:
        line(False, str(err))


def monitor_text(cfg):
    value = cfg.get("worker", "monitor", default=monitor.DEFAULT)
    try:
        selected = monitor.resolve(cfg)
        return f"{value} (bundled)" if selected.in_process else f"{value} ({selected.path})"
    except adapter.AdapterError:
        return f"{value} (not found)"


def monitor_lines(cfg, line):
    try:
        selected = monitor.resolve(cfg)
        line(plugins.executable(selected.path), f"worker monitor {selected.name} ({selected.path})")
    except adapter.AdapterError as err:
        line(False, str(err))


def notifier_text(cfg):
    value = cfg.get("worker", "notifier", default=notifier.DEFAULT)
    try:
        selected = notifier.resolve(cfg)
        return f"{value} (bundled)" if selected.in_process else f"{value} ({selected.path})"
    except adapter.AdapterError:
        return f"{value} (not found)"


def notifier_lines(cfg, line):
    try:
        selected = notifier.resolve(cfg)
        line(
            plugins.executable(selected.path), f"worker notifier {selected.name} ({selected.path})"
        )
    except adapter.AdapterError as err:
        line(False, str(err))


def plugin_lines(cfg: config.Config, line, builtins: frozenset[str]) -> None:
    proto = cfg.get("ravdo", "protocol")
    line(proto == plugins.PROTOCOL, f"protocol {proto} (this ravdo speaks {plugins.PROTOCOL})")
    found = plugins.discover(cfg)
    names = ", ".join(f"ravdo-{cmd} ({label})" for cmd, _, label in found)
    print(f"ok      plugins: {names or 'none'}")
    for cmd, path, _ in found:
        if not plugins.executable(path):
            line(False, f"{path.name} is not executable", required=False)
        if cmd in builtins:
            line(
                False,
                f"{path.name} is shadowed by the built-in; use [commands.override]",
                required=False,
            )
    for cmd, value in sorted(cfg.get("commands", "override", default={}).items()):
        line(plugins.executable(plugins.override_path(cfg, value)), f"override {cmd} -> {value}")


def board_lines(cfg: config.Config, line) -> None:
    try:
        backend = board_backend.resolve(cfg)
    except board_backend.BackendError as err:
        line(False, str(err))
        return
    where = "bundled" if backend.in_process else str(backend.path)
    line(
        backend.in_process or plugins.executable(backend.path),
        f"board backend {backend.name} ({where})",
    )
    if backend.name == board_backend.DEFAULT:
        line(
            shutil.which("npx") is not None,
            "npx (Node.js; only for `ravdo backlog`)",
            required=False,
        )


def runner_text(cfg: config.Config) -> str:
    """The effective check runner, from the settings alone (no adapter is called)."""
    value = cfg.get("check", "runner") or check_runner.BUNDLED
    if value == check_runner.BUNDLED:
        return "bundled shell (in process)"
    try:
        return f"{value} ({adapter.locate(cfg, 'check', value)[1]})"
    except adapter.AdapterError:
        return f"{value} (not found)"


def runner_lines(cfg: config.Config, line) -> None:
    value = cfg.get("check", "runner") or check_runner.BUNDLED
    if value == check_runner.BUNDLED:
        return
    try:
        path = adapter.locate(cfg, "check", value)[1]
    except adapter.AdapterError as err:
        line(False, str(err))
        return
    line(plugins.executable(path), f"check runner {value} ({path})")
