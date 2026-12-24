"""`ravdo doctor`: tools, configuration, plugins and overrides."""

import argparse
import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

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
    preset_tools,
    presets,
    record_links,
    records_store,
    release,
)
from .telemetry import store as telemetry_store

NPX_TIMEOUT = 20  # seconds for `npx --version`


def main(
    cfg: config.Config, builtins: frozenset[str] = frozenset(), args: list[str] | None = None
) -> int:
    parser = argparse.ArgumentParser(prog="ravdo doctor")
    parser.add_argument("--offline", action="store_true", help="skip the newer-release check")
    offline = parser.parse_args(args or []).offline
    bad = 0
    record_links.make(cfg)

    def line(ok: bool, text: str, required: bool = True) -> None:
        nonlocal bad
        print(("ok      " if ok else ("MISSING " if required else "missing ")) + text)
        bad += (not ok) and required

    line(sys.version_info >= (3, 11), f"python {sys.version.split()[0]} (needs 3.11+)")
    line(shutil.which("git") is not None, "git")
    line((cfg.root / ".ravdo").exists(), ".ravdo (the framework folder)")
    if cfg.linked:
        line(True, f"workflow folder {cfg.workflow} (ravdo.toml, board, records, telemetry)")
    line(bool(cfg.get("project", "name")), f"project name {cfg.get('project', 'name')!r}")
    probe = preset_tools.Probe(cfg)
    for name, cmd in cfg.get("commands", default={}).items():
        if cmd and isinstance(cmd, str) and not probe.report(name, cmd, line):
            exe = doctor_checks.command_tool(cmd)
            if exe:
                line(shutil.which(exe) is not None, f"commands.{name}: {exe}", required=False)
    for name, cmd in cfg.get("check", "extra", default={}).items():
        if cmd and isinstance(cmd, str):
            exe = doctor_checks.command_tool(cmd)
            if exe:
                line(shutil.which(exe) is not None, f"check.extra.{name}: {exe}", required=False)
    board_lines(cfg, line)
    runner_lines(cfg, line)
    records_lines(cfg, line)
    telemetry_lines(cfg, line)
    launcher_lines(cfg, line)
    release_lines(cfg, line)
    monitor_lines(cfg, line)
    notifier_lines(cfg, line)
    doctor_checks.sandbox_lines(cfg, line)
    doctor_checks.godot_lines(cfg, line)
    doctor_checks.rails_lines(cfg, line)
    backend_lines(cfg)
    plugin_lines(cfg, line, builtins)
    integrity_report(cfg, line, offline=offline)
    if cfg.is_self:
        print("ok      self-hosted (managed files are the working tree)")
    setup_hint(cfg)
    print("doctor: clean" if not bad else f"doctor: {bad} problem(s)")
    return 1 if bad else 0


def integrity_report(cfg: config.Config, line, *, offline: bool = False) -> None:
    """INS-004 findings: managed files, ravdo.toml keys, board capabilities, tools, new tag."""
    doctor_checks.integrity_lines(cfg, line)
    doctor_checks.config_key_lines(cfg, line)
    doctor_checks.capabilities_lines(cfg, line)
    doctor_checks.tool_lines(cfg)
    if not offline:
        doctor_checks.release_lines(cfg)


def ruff_available() -> bool:
    return importlib.util.find_spec("ruff") is not None


def setup_hint(cfg: config.Config) -> None:
    """Point at `ravdo setup` when it is configured and a command runs a missing ruff module."""
    commands = cfg.get("commands", default={})
    runs_module = any(
        re.search(r"(?<!\S)-m\s*ruff(?![\w-])", v) for v in commands.values() if isinstance(v, str)
    )
    if commands.get("setup") and runs_module and not ruff_available():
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
    value, why = launcher.choice(cfg)
    try:
        selected = launcher.resolve(cfg)
        shown = f"{value} (bundled)" if selected.in_process else f"{value} ({selected.path})"
    except adapter.AdapterError:
        shown = f"{value} (not found)"
    return f"{shown}, picked: {why}" if why else shown


def launcher_lines(cfg, line):
    try:
        selected = launcher.resolve(cfg)
        line(
            plugins.executable(selected.path), f"worker launcher {selected.name} ({selected.path})"
        )
    except adapter.AdapterError as err:
        line(False, str(err))
        return
    if selected.in_process and selected.name == launcher.HERDR and not launcher.herdr_installed():
        text = (
            'herdr, which [worker] launcher names; remove the key or set "headless" to do without'
        )
        line(False, text, required=False)


def monitor_text(cfg):
    value = monitor.choice(cfg)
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
        npx = shutil.which("npx")
        problem = npx_problem(npx, backend.home) if npx else ""
        if problem:
            line(
                False,
                f"npx is on PATH but does not run: {problem} (set a Node.js version; if init "
                "skipped the kickoff task, create it with the command in its warning)",
                required=False,
            )
        else:
            line(npx is not None, "npx (Node.js; only for `ravdo backlog`)", required=False)


def npx_problem(npx: str, root: Path) -> str:
    """Why npx does not run in the project, or "" when it does. An asdf or mise shim is on PATH
    even when no Node.js version is set."""
    try:
        done = subprocess.run(
            [npx, "--version"],
            cwd=root,
            capture_output=True,
            text=True,
            errors="replace",
            stdin=subprocess.DEVNULL,
            timeout=NPX_TIMEOUT,
            env={**os.environ, "NODE_DISABLE_COMPILE_CACHE": "1"},  # else npx leaves a temp folder
        )
    except (OSError, subprocess.TimeoutExpired) as err:
        return str(err)
    if done.returncode == 0:
        return ""
    lines = (done.stderr.strip() or done.stdout.strip()).splitlines()
    return lines[0] if lines else f"exit {done.returncode}"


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
