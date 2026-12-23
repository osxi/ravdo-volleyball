"""Monitor conformance: synthetic lifecycle tools, real Git, and core watch events."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from . import adapter, adapter_conformance, config, headless, monitor, worker, worker_state

# Read-only terminal tool doubles. Status changes belong to the test driver, not the monitor.
TOOL = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
path = Path(os.environ["RAVDO_ROOT"]) / "reports/monitor-state.json"
state = json.loads(path.read_text()) if path.exists() else {"status": "gone"}
if Path(sys.argv[0]).name == "herdr":
    assert args[:2] == ["agent", "get"]
    if args[2] != state.get("worker") or state["status"] == "gone":
        sys.exit(1)
    print(json.dumps({"result": {"agent": {"agent_status": state["status"]}}}))
else:
    assert args[0] in ("has-session", "display-message")
    if args[args.index("-t") + 1] != state.get("worker") or state["status"] == "gone":
        sys.exit(1)
    if args[0] == "display-message":
        print(state["status"])
"""


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True, text=True, timeout=10
    ).stdout


def checks(s):
    root = s.backend.cfg.root
    state = root / "reports/monitor-state.json"
    handoff = root / "reports/handoff.md"
    req = {"worker": "fixture-worker", "worktree": str(root)}
    try:
        reports = s.backend.capabilities().get("statuses", monitor.STATUSES)
    except adapter.AdapterError:  # the capabilities check says so
        reports = monitor.STATUSES
    process = {**req, "branch": "feat/monitor", "pid": os.getpid()}

    def set_status(value):
        state.write_text(json.dumps({"worker": req["worker"], "status": value}))
        # The same state as the headless launcher records it: this process, or one that ended.
        lives = headless.identity(os.getpid()) if value == "working" else {"started": "ended"}
        worker_state.save_agent(
            root, {**process, "namespace": headless.process_namespace()} | lives
        )

    def normalized():
        assert {"working", "gone"} <= set(reports) <= set(monitor.STATUSES), reports
        for value in reports:
            set_status(value)
            adapter_conformance.unchanged(s, lambda value=value: assert_status(value))

    def assert_status(value):
        assert s.call("status", payload=req)["status"] == value, f"expected {value}"

    def missing():
        state.unlink(missing_ok=True)
        worker_state.drop(root, process["branch"])
        assert_status("gone")

    def invalid():
        for payload, args in (({}, []), ({**req, "worktree": "relative"}, []), (req, ["extra"])):

            def refuse(payload=payload, args=args):
                rc, out = s.backend.exchange("status", args, payload)
                assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), out

            adapter_conformance.unchanged(s, refuse)

    def events(
        states,
        text="HANDOFF COMPLETE\n",
        minimum=0,
        must="",
        dirt=False,
        idle_polls=40,
        base="trunk",
    ):
        handoff.write_text(text)
        stray = root / "stray"
        if dirt:
            stray.write_text("synthetic")
        else:
            stray.unlink(missing_ok=True)
        # A worker whose process ends with its turn is gone where another would wait for input.
        statuses = iter([*(v if v in reports else "gone" for v in states), "gone"])
        polls = 0

        def tick(_):
            nonlocal polls
            polls += 1
            assert polls <= len(states) + 3, "watch did not stop after gone"
            set_status(next(statuses, "gone"))

        # worker.watch resolves this same executable through the normal configured path.
        out = io.StringIO()
        with (
            patch.object(worker, "time", SimpleNamespace(sleep=tick)),
            contextlib.redirect_stdout(out),
        ):
            rc = worker.watch(
                s.backend.cfg,
                req["worker"],
                root,
                handoff,
                minimum,
                must,
                base=base,
                interval=0,
                idle_polls=idle_polls,
            )
        lines = out.getvalue().splitlines()  # a hint may follow "agent gone"
        return rc, ["agent gone" if x.startswith("agent gone (") else x for x in lines]

    def ready():
        assert events(["working", "idle"]) == (0, ["READY: 1 commits"])
        for status in ("done", "gone"):
            assert events([status]) == (0, ["READY: 1 commits"])

    def working():
        rc, lines = events(["working"], text="HANDOFF COMPLETE\nextra\n")
        assert rc == 1 and lines == ["agent gone"], lines
        # While working, even a complete handoff cannot end the watch early.
        if "blocked" not in reports:
            assert events(["working", "working", "gone"]) == (0, ["READY: 1 commits"])
            return
        rc, lines = events(["working", "blocked"])
        assert rc == 0 and lines[0].startswith("BLOCKED:"), lines

    def marker():
        for text in ("", "HANDOFF COMPLETE\nextra\n"):
            assert events(["idle"], text=text) == (1, ["agent gone"])

    def commits():
        assert events(["idle"], base="HEAD") == (1, ["agent gone"])
        assert events(["idle"], minimum=1) == (1, ["agent gone"])
        assert events(["idle"], must="review fixes") == (1, ["agent gone"])
        assert events(["idle"], text="review fixes\nHANDOFF COMPLETE\n", must="review fixes") == (
            0,
            ["READY: 1 commits"],
        )

    def dirty():
        rc, lines = events(["idle", "idle"], dirt=True)
        assert (
            rc == 1
            and len(lines) == 2
            and lines[0].startswith("HANDOFF COMPLETE but worktree dirty:")
        ), lines
        assert lines[1] == "agent gone", lines
        (root / "stray").unlink()

    def blocked():
        rc, lines = events(["blocked", "blocked", "working", "blocked"], text="")
        assert (
            rc == 1
            and len(lines) == 3
            and all(line.startswith("BLOCKED: needs approval") for line in lines[:2])
        ), lines
        assert lines[-1] == "agent gone", lines

    def idle():
        assert events(["idle", "done", "idle", "done"], text="", idle_polls=2) == (
            1,
            ["IDLE ~10 min without handoff (commits=1)", "agent gone"],
        )

    def needing(*values, test):
        absent = f"skipped: {' and '.join(values)} not in this monitor's statuses"
        return test if set(values) <= set(reports) else lambda: absent

    s.check("normalized statuses", normalized)
    s.check("missing worker is gone", missing)
    s.check("invalid status changes nothing", invalid)
    s.check("ready requires nonworking status", ready)
    s.check("working worker is not ready", working)
    s.check("handoff must end with marker", marker)
    s.check("commit threshold and correction phrase", commits)
    s.check("dirty handoff speaks once", dirty)
    s.check("blocked once per stretch", needing("blocked", test=blocked))
    s.check("idle and done share idle accounting", needing("idle", "done", test=idle))


def run(value, cfg=None):
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    # Use selection validation, then exercise even the bundled monitor through its executable.
    selected = monitor.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"worker": {"monitor": value}}))
    )
    with tempfile.TemporaryDirectory(prefix="ravdo-monitor-conformance-") as tmp:
        root = Path(tmp).resolve()
        (root / "reports").mkdir()
        (root / "bin").mkdir()
        for name in ("herdr", "tmux"):
            path = root / "bin" / name
            path.write_text(TOOL)
            path.chmod(0o755)
        git(root, "init", "-q", "-b", "trunk")
        (root / ".gitignore").write_text("reports/\nbin/\n")
        git(root, "add", "-A")
        commit = (
            "-c",
            "user.name=synthetic",
            "-c",
            "user.email=synthetic@example.com",
            "commit",
            "--allow-empty",
            "-qm",
        )  # privacy-ok
        git(root, *commit, "base")
        git(root, "checkout", "-qb", "feat/monitor")
        git(root, *commit, "worker change")
        data = config.merge(config.DEFAULTS, {"worker": {"monitor": str(selected.path)}})
        scratch = config.Config(root, data)
        suite = adapter_conformance.Suite(monitor.resolve(scratch))
        with patch.dict(os.environ, {"PATH": f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"}):
            adapter_conformance.first(suite)
            checks(suite)
            adapter_conformance.last(suite)
        return suite.results


def main(cfg, args):
    if len(args) > 1:
        print("usage: ravdo worker monitor conformance [name|path]", file=sys.stderr)
        return 2
    value = args[0] if args else monitor.choice(cfg)
    try:
        results = run(value, cfg)
    except (adapter.AdapterError, OSError, subprocess.SubprocessError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    adapter_conformance.show(results)
    passed = sum(ok for _, ok, _ in results)
    print(f"worker monitor conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))
