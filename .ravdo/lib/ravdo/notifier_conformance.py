"""Notifier conformance: the adapter's own verbs, then real watch events routed to it."""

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

from . import (
    adapter,
    adapter_conformance,
    config,
    monitor_conformance,
    notifier,
    plugins,
    worker,
)

DELIVER = {"event": "ready", "worker": "fixture-worker", "summary": "READY: 1 commits"}


def checks(s):
    root = s.backend.cfg.root
    state = root / "reports/monitor-state.json"
    handoff = root / "reports/handoff.md"
    sent = []
    real = notifier.Notifier.call

    def spy(self, verb, *args, payload=None):
        if verb == "notify":
            sent.append(payload)
        return real(self, verb, *args, payload=payload)

    def watch(states, text="HANDOFF COMPLETE\n", dirt=False, idle_polls=40, failing=None):
        handoff.write_text(text)
        stray = root / "stray"
        if dirt:
            stray.write_text("synthetic")
        else:
            stray.unlink(missing_ok=True)
        statuses = iter([*states, "gone"])
        polls = 0

        def tick(_):
            nonlocal polls
            polls += 1
            assert polls <= len(states) + 3, "watch did not stop after gone"
            state.write_text(json.dumps({"worker": "fixture-worker", "status": next(statuses)}))

        sent.clear()
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(worker, "time", SimpleNamespace(sleep=tick)),
            patch.object(notifier.Notifier, "call", failing or spy),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            rc = worker.watch(
                s.backend.cfg,
                "fixture-worker",
                root,
                handoff,
                base="trunk",
                interval=0,
                idle_polls=idle_polls,
            )
        stray.unlink(missing_ok=True)
        return rc, out.getvalue().splitlines(), err.getvalue()

    def kinds():
        return [p["event"] for p in sent]

    def delivers():
        for event in notifier.EVENTS:
            out = s.call("notify", payload={**DELIVER, "event": event, "task": "RV-1"})
            assert out["delivered"] is True, f"{event} not delivered"

    def invalid():
        bad = ({}, {**DELIVER, "event": "started"}, {**DELIVER, "worker": ""})
        bad += ({**DELIVER, "summary": 1}, {**DELIVER, "task": 1}, [])

        def refuse():
            for payload in bad:
                rc, out = s.backend.exchange("notify", [], payload)
                assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), out
            rc, out = s.backend.exchange("notify", ["extra"], DELIVER)
            assert rc == 1 and out.get("code") == "invalid-input", out

        adapter_conformance.unchanged(s, refuse)

    def ready():
        rc, lines, _ = watch(["working", "idle"])
        assert (rc, lines) == (0, ["READY: 1 commits"]), (rc, lines)
        assert sent == [{**DELIVER, "worker": "fixture-worker"}], sent

    def blocked():
        rc, lines, _ = watch(["blocked", "blocked", "working", "blocked"], text="")
        assert rc == 1 and kinds() == ["blocked", "blocked", "gone"], kinds()
        assert [p["summary"] for p in sent] == lines, (sent, lines)

    def dirty():
        rc, lines, _ = watch(["idle", "idle"], dirt=True)
        assert rc == 1 and kinds() == ["dirty", "gone"], kinds()
        assert sent[0]["summary"] == lines[0] and lines[0].startswith("HANDOFF COMPLETE but")
        assert str(root) not in sent[0]["summary"], "summary leaks an absolute path"

    def idle():
        watch(["idle", "done", "idle", "done"], text="", idle_polls=2)
        assert kinds() == ["idle", "gone"], kinds()

    def outage():
        base = watch(["idle"])
        for failing in (
            lambda self, verb, *a, payload=None: (_ for _ in ()).throw(
                adapter.AdapterError("synthetic outage", "notifier", verb)
            ),
            lambda self, verb, *a, payload=None: {"delivered": False},
        ):
            rc, lines, err = watch(["idle"], failing=failing)
            assert (rc, lines) == base[:2], "a failed delivery changed the watch result"
            assert err.strip(), "a failed delivery was silent"
        rc, lines, _ = watch(["idle"], text="notes\n", failing=failing)
        assert (rc, lines) == (1, ["agent gone"]), "a failed delivery changed readiness"

    s.check("valid events are delivered", delivers)
    s.check("invalid events change nothing", invalid)
    s.check("ready event shape", ready)
    s.check("blocked once per stretch", blocked)
    s.check("dirty handoff once", dirty)
    s.check("idle once", idle)
    s.check("delivery failure is visible and harmless", outage)


def run(value, cfg=None):
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    selected = notifier.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"worker": {"notifier": value}}))
    )
    with tempfile.TemporaryDirectory(prefix="ravdo-notifier-conformance-") as tmp:
        root = Path(tmp).resolve()
        (root / "reports").mkdir()
        (root / "bin").mkdir()
        path = root / "bin/herdr"
        path.write_text(monitor_conformance.TOOL)
        path.chmod(0o755)
        git = monitor_conformance.git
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
        git(root, "checkout", "-qb", "feat/notifier")
        git(root, *commit, "worker change")
        # The monitor runs as its executable so the tool double sees the protocol environment.
        monitor_exe = str(plugins.BUNDLED / "ravdo-monitor-herdr")
        data = config.merge(
            config.DEFAULTS, {"worker": {"notifier": str(selected.path), "monitor": monitor_exe}}
        )
        suite = adapter_conformance.Suite(notifier.resolve(config.Config(root, data)))
        with patch.dict(os.environ, {"PATH": f"{root / 'bin'}{os.pathsep}{os.environ['PATH']}"}):
            adapter_conformance.first(suite)
            checks(suite)
            adapter_conformance.last(suite)
        return suite.results


def main(cfg, args):
    if len(args) > 1:
        print("usage: ravdo worker notifier conformance [name|path]", file=sys.stderr)
        return 2
    value = args[0] if args else cfg.get("worker", "notifier", default=notifier.DEFAULT)
    try:
        results = run(value, cfg)
    except (adapter.AdapterError, OSError, subprocess.SubprocessError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    for name, ok, detail in results:
        print(f"{'ok      ' if ok else 'FAILED  '}{name}" + (f": {detail}" if not ok else ""))
    passed = sum(ok for _, ok, _ in results)
    print(f"worker notifier conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))
