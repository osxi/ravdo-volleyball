"""Bundled Herdr launcher: worktree, permissions, agent startup and contract delivery."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import adapter, config, launcher

SETTLE_SECONDS = 5  # after the contract is sent, let the agent print a startup rejection
REJECTED = re.compile(
    r"not supported|unsupported model|unknown model|invalid model|model .*not found"
    r"|unexpected argument|unrecognized (?:option|arguments?)|^\s*usage:",
    re.I,
)


def herdr(*args: str) -> subprocess.CompletedProcess:
    proc = subprocess.Popen(
        ["herdr", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        stdout, stderr = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        adapter._kill(proc)
        raise RuntimeError(f"herdr {' '.join(args[:2])} timed out after 15s") from None
    except BaseException:
        adapter._kill(proc)
        raise
    return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)


def herdr_json(*args: str) -> dict:
    done = herdr(*args)
    if done.returncode:
        raise RuntimeError(
            f"herdr {' '.join(args[:2])} failed: {(done.stderr or done.stdout).strip()}"
        )
    return json.loads(done.stdout)["result"]


def stop_not_ready(name: str, pane: str, wt: Path, kind: str) -> None:
    """Trust belongs to the human; an unready agent must receive no keyboard input."""
    closed = herdr("pane", "close", pane)
    message = (
        f"{name} not ready (possible folder-trust prompt); no keys sent. "
        f"Open the retained worktree {wt}, run {kind} there yourself, review and "
        "approve its folder-trust prompt if appropriate, then continue the task manually. "
        "The branch and checkout remain; do not repeat launch with the same slug."
    )
    if closed.returncode:
        message += (
            f" Cleanup failed: {(closed.stderr or closed.stdout).strip()}; "
            f"close the worker pane with: herdr pane close {pane}"
        )
    else:
        message += " The worker pane was closed."
    raise RuntimeError(message)


def not_ready(done: subprocess.CompletedProcess) -> bool:
    return done.returncode != 0 and "agent_not_ready" in done.stdout + done.stderr


def send_contract(name: str, contract: str, pane: str, wt: Path, kind: str) -> None:
    """Send once; stop without answering any prompt that blocks submission."""
    done = herdr("agent", "prompt", name, contract)
    if not_ready(done):
        stop_not_ready(name, pane, wt, kind)
    if done.returncode:
        raise RuntimeError(f"agent prompt failed: {(done.stderr or done.stdout).strip()}")


def rejection(name: str) -> str | None:
    """The agent's own line when its pane reports an unsupported model or a usage error."""
    time.sleep(SETTLE_SECONDS)
    done = herdr("agent", "read", name)
    if done.returncode:
        raise RuntimeError(f"agent startup read failed: {(done.stderr or done.stdout).strip()}")
    for line in done.stdout.splitlines():
        if REJECTED.search(line):
            return line.strip().lstrip("■•> ").strip()
    return None


def repo_root(workspace: dict) -> str:
    """Herdr before 0.9.5 lists it on the workspace; 0.9.5 moved it to `worktree list`."""
    repo = (workspace.get("worktree") or {}).get("repo_root")
    if not repo:
        listed = herdr_json("worktree", "list", "--workspace", workspace["workspace_id"])
        repo = (listed.get("source") or {}).get("repo_root")
    if not repo:
        raise RuntimeError(f"workspace {workspace['workspace_id']} has no repository root")
    return repo


def main_workspace(workspace: dict, workspaces: list[dict]) -> dict:
    """The workspace open on the repo's main checkout when `workspace` is a linked worktree.

    Herdr 0.9.5 moves focus to each new worker workspace and refuses `worktree create` from it
    (`linked_worktree_source`); `worktree list` names the source workspace. Anything unknown
    (an older Herdr, a closed main checkout) keeps `workspace` so Herdr reports the problem.
    """
    done = herdr("worktree", "list", "--workspace", workspace["workspace_id"])
    if done.returncode:
        return workspace
    try:
        source = json.loads(done.stdout)["result"].get("source") or {}
    except (ValueError, KeyError, AttributeError):
        return workspace
    wanted = source.get("source_workspace_id")
    return next((w for w in workspaces if w["workspace_id"] == wanted), workspace)


def check_repository(project: Path, repo: str) -> None:
    """Compare Git identities so linked worktrees and symlink paths still match."""
    common = git_out(project, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    target = git_out(Path(repo), "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    if not common or not target or Path(common).resolve() != Path(target).resolve():
        raise RuntimeError(
            f"workspace repo {repo} does not match project {project}; "
            "select a matching HERDR_WS or pass --allow-repo-mismatch"
        )


def git_out(wt: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(wt), *args], capture_output=True, text=True, check=False, timeout=10
    )
    return done.stdout if done.returncode == 0 else ""


def launch(cfg, req):
    name, branch, label, kind = (req[k] for k in ("name", "branch", "label", "kind"))
    selected = os.environ.get("HERDR_WS")
    workspaces = herdr_json("workspace", "list")["workspaces"]
    workspace = next(
        (w for w in workspaces if w["workspace_id"] == selected)
        if selected
        else (w for w in workspaces if w["focused"]),
        None,
    )
    if workspace is None:
        raise RuntimeError(
            f"Herdr workspace {selected!r} not found"
            if selected
            else "no focused Herdr workspace (set HERDR_WS)"
        )
    if not selected:  # an explicit HERDR_WS is the human's choice; never retarget it
        workspace = main_workspace(workspace, workspaces)
    ws = workspace["workspace_id"]
    repo = repo_root(workspace)
    if not req["allow_repo_mismatch"]:
        check_repository(cfg.root, repo)
    base = config.worker_base(cfg, Path(repo))
    made = herdr_json(
        "worktree",
        "create",
        "--workspace",
        ws,
        "--branch",
        branch,
        "--base",
        base,
        "--label",
        label,
    )
    wt, pane = Path(made["worktree"]["path"]), made["root_pane"]["pane_id"]
    (wt / "reports").mkdir(parents=True, exist_ok=True)
    for item in req["permissions"]:
        target = wt / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["content"], encoding="utf-8")
    started = herdr(
        "agent",
        "start",
        name,
        "--kind",
        kind,
        "--pane",
        pane,
        "--",
        *req["agent_args"],
    )
    if not_ready(started):
        stop_not_ready(name, pane, wt, kind)
    elif started.returncode:
        raise RuntimeError(f"agent start failed: {(started.stderr or started.stdout).strip()}")
    handoff = wt / req["handoff"]
    send_contract(
        name,
        req["contract"].replace("{worktree}", str(wt)),
        pane,
        wt,
        kind,
    )
    rejected = rejection(name)
    if rejected:
        raise RuntimeError(f"{name} rejected its launch (check the model and flags): {rejected}")
    return {"worker": name, "worktree": str(wt), "handoff": str(handoff), "base": base}


def read(req):
    """The agent's visible pane text, for `worker approve`."""
    done = herdr("agent", "read", req["worker"], "--source", "visible")
    if done.returncode:
        raise RuntimeError(f"agent read failed: {(done.stderr or done.stdout).strip()}")
    return {"text": done.stdout}


def answer(req):
    """One key press for the open prompt, then an optional message for the worker."""
    sent = herdr("agent", "send-keys", req["worker"], req["key"])
    if sent.returncode:
        raise RuntimeError(f"agent send-keys failed: {(sent.stderr or sent.stdout).strip()}")
    if req.get("message"):
        done = herdr("agent", "prompt", req["worker"], req["message"])
        if done.returncode:
            raise RuntimeError(
                f"key sent, but the message failed: {(done.stderr or done.stdout).strip()}"
            )
    return {"sent": True}


HANDLERS = {
    "launch": (launcher.problems, launch),
    "read": (launcher.read_problems, lambda cfg, req: read(req)),
    "answer": (launcher.answer_problems, lambda cfg, req: answer(req)),
}


def handle(cfg, verb, args, payload):
    if verb == "capabilities":
        verbs = [*launcher.VERBS, *launcher.OPTIONAL_VERBS]
        return 0, {"protocol": 1, "name": "herdr", "verbs": verbs}
    if verb not in HANDLERS:
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    problems, run = HANDLERS[verb]
    bad = problems(payload)
    if bad or args:
        return 1, {"error": bad or f"{verb} takes no arguments", "code": "invalid-input"}
    try:
        return 0, run(cfg, payload)
    except (
        RuntimeError,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ) as err:
        return 1, {
            "error": str(err) or "Herdr launch failed; inspect retained worktrees before retrying"
        }


def serve():
    try:
        cfg = config.Config(
            Path(os.environ["RAVDO_ROOT"]), json.loads(Path(os.environ["RAVDO_CONFIG"]).read_text())
        )
        rc, out = handle(
            cfg, sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], json.load(sys.stdin)
        )
    except (OSError, ValueError, TypeError) as err:
        rc, out = 1, {"error": str(err), "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)
