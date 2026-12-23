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
import json, shlex, subprocess, sys
from pathlib import Path
root = Path(sys.argv[0]).resolve().parents[1]  # an agent does not get the caller's RAVDO_ROOT
args = sys.argv[1:]
tool = Path(sys.argv[0]).name
mode = (root / "failure").read_text() if (root / "failure").exists() else ""
def output(result):
    print(json.dumps({"result": result}))
def received(wt, contract):
    (wt / "reports/received-contract.txt").write_text(contract)
def pressed(key):
    (root / "pressed-key").write_text(key)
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
        (root / "current-kind").write_text(kind)
        permission = (".claude/settings.local.json" if kind == "claude"
            else ".codex/rules/worker.local.rules")
        assert (wt / permission).is_file(), "permissions missing at agent start"
        (wt / "reports/agent-started").touch()
        if mode in ("start", "trust"):
            print("agent_not_ready: folder trust" if mode == "trust" else "synthetic start failure")
            sys.exit(1)
        output({})
    elif args[:2] == ["agent", "prompt"]:
        received(Path((root / "current-worktree").read_text()), args[3])
        output({})
    elif args[:2] == ["agent", "read"]:
        print("unsupported model: synthetic rejection" if mode == "reject" else "working")
    elif args[:2] == ["pane", "read"]:
        print("$ ")
    elif args[:2] == ["agent", "send-keys"]:
        pressed(args[3])
        output({})
    elif args[:2] == ["agent", "list"]:
        output({"agents": [{"agent": (root / "current-kind").read_text(), "agent_status": "idle",
            "pane_id": "fixture-pane", "cwd": (root / "current-worktree").read_text()}]})
    elif args[:2] == ["worktree", "list"]:
        output({"worktrees": [{"path": (root / "current-worktree").read_text(),
            "open_workspace_id": "fixture-workspace"}]})
    elif args[:2] in (["agent", "wait"], ["pane", "close"], ["agent", "rename"],
                      ["agent", "exit"], ["workspace", "close"]):
        output({})
    else:
        sys.exit("unexpected Herdr command")
elif tool == "tmux" and args[0] == "capture-pane":
    print("synthetic pane")
elif tool == "tmux" and args[0] == "send-keys":
    pressed(args[-1])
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
    Path("reports/agent-started").touch()
    alone = args[0] in ("-p", "exec")  # without a terminal the prompt comes on stdin
    received(Path.cwd(), sys.stdin.read() if alone else args[-1])
    print("synthetic agent output")
"""


# Stands in for `ravdo worker prepare`: notes its working directory, and that no agent ran yet.
PREPARE = r"""
import os, sys
from pathlib import Path
code, root, wt = int(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
print("synthetic preparation output")
if code:
    sys.exit("synthetic preparation failure")
assert os.getcwd() == root and (wt / ".claude/settings.local.json").is_file()
early = (wt / "reports/agent-started").exists()
(wt / "reports/prepared").write_text("late" if early else "in time")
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
        s.made.setdefault("worker", {"worker": out["worker"], "worktree": out["worktree"]})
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

    def prepared():
        req = request("claude", "prepared")
        req["prepare"] = [sys.executable, "-c", PREPARE, "0", str(root)]
        note = Path(s.call("launch", payload=req)["worktree"]) / "reports/prepared"
        assert note.is_file(), "the prepare command was not run with the worktree path"
        assert note.read_text() == "in time", "the agent started before the prepare command ended"

    def unprepared():
        req = request("claude", "unprepared")
        req["prepare"] = [sys.executable, "-c", PREPARE, "1", str(root)]
        assert s.fails("launch", payload=req), "no actionable failure"
        started = list(root.parent.rglob("reports/agent-started"))
        assert not [p for p in started if "unprepared" in str(p)], (
            "the agent started although its preparation failed"
        )

    def invalid():
        # Exercise the executable, bypassing host input validation; no mutation is allowed.
        def refuse():
            rc, out = s.backend.exchange("launch", [], {})
            assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), out

        adapter_conformance.unchanged(s, refuse)

    def launched():
        """What an optional verb gets, and the checkout: the first worker, for all of them. They
        run right after its launch, because the fixtures know only the newest worktree."""
        assert "worker" in s.made, "the first launch failed"
        return dict(s.made["worker"]), Path(s.made["worker"]["worktree"])

    def refuses(verb):
        rc, out = s.backend.exchange(verb, [], {})
        assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), out

    def got(wt, text):
        path = wt / "reports/received-contract.txt"
        assert path.is_file() and path.read_text() == text, "text not delivered"

    def read():
        live, _ = launched()
        for payload in ({"worker": live["worker"]}, live):
            assert s.call("read", payload=payload)["text"].strip(), "no text for a live worker"
        refuses("read")

    def answer():
        live, _ = launched()
        key = root / "pressed-key"
        key.unlink(missing_ok=True)
        s.call("answer", payload={"worker": live["worker"], "key": "1"})
        assert key.is_file() and key.read_text() == "1", "the key was not pressed"
        refuses("answer")

    def send():
        live, wt = launched()
        message = "- Synthetic correction with 'quotes' and $literal"
        s.call("send", payload={**live, "message": message})
        got(wt, message)
        refuses("send")

    def resume():
        req = request("claude", "resume")
        (root / "failure").write_text("start")
        try:
            s.fails("launch", payload=req)
        finally:
            (root / "failure").unlink()
        listed = subprocess.run(
            ["git", "-C", str(root), "worktree", "list", "--porcelain"],
            capture_output=True, text=True, check=True,
        ).stdout  # fmt: skip
        kept = [b for b in listed.split("\n\n") if f"refs/heads/{req['branch']}\n" in b + "\n"]
        assert kept, "the failed launch did not keep its worktree"
        wt = Path(kept[0].splitlines()[0].removeprefix("worktree "))
        keys = ("task", "branch", "kind", "model", "effort", "agent_args")
        text = "Synthetic contract after a failed start"
        again = {"worker": req["name"], "worktree": str(wt), "contract": text}
        s.call("resume", payload={**again, **{key: req[key] for key in keys}})
        got(wt, text)
        refuses("resume")

    def stop():
        live, wt = launched()
        resource = s.call("stop", payload=live).get("resource")
        s.call("stop", payload=live)  # already ended is not a failure
        assert wt.is_dir(), "stop removed the worktree, which is the host's to remove"
        refuses("stop")
        if resource and s.backend.has("close"):
            s.call("close", payload={**live, "resource": resource})
            refuses("close")

    def optional(verb, name, test):
        absent = f"skipped: `{verb}` is not listed"
        s.check(name, test if s.backend.has(verb) else lambda: absent)

    s.check("claude worktree, permissions and contract", lambda: successful("claude"))
    optional("read", "read shows a launched worker", read)
    optional("answer", "answer presses the key", answer)
    optional("send", "send delivers a correction", send)
    optional("stop", "stop ends the agent and close what it left", stop)
    optional("resume", "resume delivers the contract after a failed start", resume)
    s.check("codex worktree, permissions and contract", lambda: successful("codex"))
    for mode in ("start", "trust", "reject"):
        s.check(f"{mode} failure is visible without retry", lambda m=mode: failure(m))
    s.check("prepare runs before the agent starts", prepared)
    s.check("a failed prepare starts no agent", unprepared)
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
    value = args[0] if args else launcher.choice(cfg)[0]
    try:
        results = run(value, cfg)
    except (adapter.AdapterError, OSError, subprocess.SubprocessError) as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    adapter_conformance.show(results)
    passed = sum(ok for _, ok, _ in results)
    print(f"worker launcher conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))
