"""Launcher conformance with real scratch Git worktrees and synthetic terminal/agent tools.

No real worker, Herdr server or tmux server is contacted. See worker-launchers.md for the
fixture tool protocol when testing a BYO launcher.
"""

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from . import adapter, adapter_conformance, config, launcher, worker

# Installed under each tool name on the scratch PATH. Git itself is real.
TOOL = r"""#!/usr/bin/env python3
import json, os, shlex, subprocess, sys
from pathlib import Path
root = Path(os.environ["RAVDO_ROOT"])
args = sys.argv[1:]
tool = Path(sys.argv[0]).name
mode = (root / "failure").read_text() if (root / "failure").exists() else ""
def output(result):
    print(json.dumps({"result": result}))
def received(wt, contract):
    (wt / "reports/received-contract.txt").write_text(contract)
if tool == "herdr":
    with (root / "tool-calls.jsonl").open("a") as fh:
        fh.write(json.dumps(args) + "\n")
    if args[:2] == ["workspace", "list"]:
        output({"workspaces": [{"workspace_id": "fixture", "focused": True,
            "worktree": {"repo_root": str(root)}}]})
    elif args[:2] == ["worktree", "create"]:
        branch = args[args.index("--branch") + 1]
        wt = root.parent / branch.replace("/", "-")
        subprocess.run(["git", "worktree", "add", "-qb", branch, str(wt),
            args[args.index("--base") + 1]], check=True, capture_output=True)
        (root / "current-worktree").write_text(str(wt))
        output({"worktree": {"path": str(wt)}, "root_pane": {"pane_id": "fixture-pane"}})
    elif args[:2] == ["agent", "start"]:
        wt = Path((root / "current-worktree").read_text())
        kind = args[args.index("--kind") + 1]
        permission = (".claude/settings.local.json" if kind == "claude"
            else ".codex/rules/worker.local.rules")
        assert (wt / permission).is_file(), "permissions missing at agent start"
        if mode in ("start", "trust"):
            print("agent_not_ready: folder trust" if mode == "trust" else "synthetic start failure")
            sys.exit(1)
        output({})
    elif args[:2] == ["agent", "prompt"]:
        received(Path((root / "current-worktree").read_text()), args[3])
        output({})
    elif args[:2] == ["agent", "read"]:
        print("unsupported model: synthetic rejection" if mode == "reject" else "working")
    elif args[:2] == ["pane", "close"]:
        output({})
    else:
        sys.exit("unexpected Herdr command")
elif tool == "tmux":
    assert args[:2] == ["new-session", "-d"]
    done = subprocess.run(shlex.split(args[-1]), cwd=args[args.index("-c") + 1])
    sys.exit(done.returncode)
else:
    if mode:
        message = "folder trust: no keys sent" if mode == "trust" else "synthetic failure: " + mode
        sys.exit(message)
    permission = (".claude/settings.local.json" if tool == "claude"
        else ".codex/rules/worker.local.rules")
    assert Path(permission).is_file(), "permissions missing at agent start"
    received(Path.cwd(), args[-1])
"""


@contextlib.contextmanager
def tool_environment(root):
    bin_dir = root / "tools"
    bin_dir.mkdir()
    for tool in ("herdr", "tmux", "claude", "codex"):
        path = bin_dir / tool
        path.write_text(TOOL, encoding="utf-8")
        path.chmod(0o755)
    keys = ("PATH", "HERDR_WS", "AGENT_NAME")
    old = {k: os.environ.get(k) for k in keys}
    try:
        os.environ["PATH"] = f"{bin_dir}{os.pathsep}{old['PATH'] or ''}"
        os.environ.pop("HERDR_WS", None)
        os.environ.pop("AGENT_NAME", None)
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def request(kind, suffix):
    return {
        "name": f"cf-{suffix}",
        "task": "CF-1",
        "branch": f"feat/cf-{suffix}",
        "label": f"cf-{suffix}",
        "kind": kind,
        "model": "synthetic",
        "effort": "high",
        "agent_args": worker.agent_args(kind, "synthetic", "high"),
        "allow_repo_mismatch": False,
        "handoff": f"reports/cf-{suffix}-handoff.md",
        "permissions": worker.permission_files(kind),
        "contract": "Synthetic contract; preserve 'quotes', $literal and Unicode: ✓.\n"
        f"Handoff: {{worktree}}/reports/cf-{suffix}-handoff.md\nHANDOFF COMPLETE",
    }


def checks(s):
    root = s.backend.cfg.root

    def successful(kind):
        req = request(kind, kind)
        out = s.call("launch", payload=req)
        wt = Path(out["worktree"])
        assert wt.is_dir() and (wt / "reports").is_dir(), "no checkout/reports directory"
        for item in req["permissions"]:
            assert (wt / item["path"]).is_file(), "permissions missing"
            assert (wt / item["path"]).read_text() == item["content"], (
                "permissions changed or missing"
            )
        received = wt / "reports/received-contract.txt"
        assert received.is_file(), "contract not delivered"
        assert received.read_text() == req["contract"].replace("{worktree}", str(wt)), (
            "contract changed or not delivered"
        )
        branch = subprocess.run(
            ["git", "-C", str(wt), "branch", "--show-current"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        assert branch == req["branch"], "incorrect worktree branch"
        assert out["base"] == "trunk", "default branch was not preserved"

    def failure(mode):
        calls = root / "tool-calls.jsonl"
        before = len(calls.read_text().splitlines()) if calls.exists() else 0
        (root / "failure").write_text(mode)
        try:
            message = s.fails("launch", payload=request("claude", mode))
            assert message, "no actionable failure"
            if calls.exists():
                made = [json.loads(line) for line in calls.read_text().splitlines()[before:]]
                assert not any(c[:2] == ["agent", "send-keys"] for c in made), (
                    "launcher answered a trust prompt"
                )
                assert sum(c[:2] == ["agent", "start"] for c in made) == 1, "launch was retried"
                if mode in ("start", "trust"):
                    assert not any(c[:2] == ["agent", "prompt"] for c in made), (
                        "contract submitted after failed start"
                    )
        finally:
            (root / "failure").unlink()

    def invalid():
        # Exercise the executable, bypassing host input validation; no mutation is allowed.
        def refuse():
            rc, out = s.backend.exchange("launch", [], {})
            assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), out

        adapter_conformance.unchanged(s, refuse)

    for kind in ("claude", "codex"):
        s.check(f"{kind} worktree, permissions and contract", lambda k=kind: successful(k))
    for mode in ("start", "trust", "reject"):
        s.check(f"{mode} failure is visible without retry", lambda m=mode: failure(m))
    s.check("invalid launch changes nothing", invalid)


def run(value, cfg=None):
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "worker launcher must be an adapter name or executable path", "launcher"
        )
    name, path = adapter.locate(cfg, "launcher", value)
    with tempfile.TemporaryDirectory(prefix="ravdo-launcher-conformance-") as tmp:
        root = Path(tmp).resolve() / "repo"
        root.mkdir()
        for args in (
            ("init", "-q", "-b", "trunk"),
            (
                "-c",
                "user.name=synthetic",
                "-c",
                "user.email=synthetic@example.com",
                "commit",
                "--allow-empty",
                "-qm",
                "base",
            ),
        ):  # privacy-ok
            subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)
        data = config.merge(config.DEFAULTS, {"project": {"name": "conformance", "prefix": "CF"}})
        selected = launcher.Launcher(config.Config(root, data), name, path)
        suite = adapter_conformance.Suite(selected)
        with tool_environment(root):
            adapter_conformance.first(suite)
            checks(suite)
            adapter_conformance.last(suite)
        return suite.results


def main(cfg, args):
    if len(args) > 1:
        print("usage: ravdo worker conformance [name|path]", file=sys.stderr)
        return 2
    value = args[0] if args else cfg.get("worker", "launcher", default=launcher.DEFAULT)
    try:
        results = run(value, cfg)
    except (adapter.AdapterError, OSError, subprocess.SubprocessError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    for name, ok, detail in results:
        print(f"{'ok      ' if ok else 'FAILED  '}{name}" + (f": {detail}" if not ok else ""))
    passed = sum(ok for _, ok, _ in results)
    print(f"worker launcher conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))
