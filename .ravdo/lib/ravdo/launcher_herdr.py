"""Bundled Herdr launcher: worktree, permissions, agent startup and contract delivery, then resume,
corrections and the end of the agent and its workspace."""

import json
import os
import re
import shlex
import subprocess
import time
from pathlib import Path

from . import adapter, config, launcher

READY = ("idle", "done")  # working: busy with something else; blocked: a dialog for the human
EXIT_WAIT_SECONDS = 30
# Claude's /exit asks first while a background monitor runs; option 1 is the default one.
BACKGROUND_DIALOG = "Background work is running"
EXIT_AND_STOP = re.compile(r"^\s*❯\s*1\.\s*Exit and stop tasks\s*$", re.M)
SETTLE_SECONDS = 5  # after the contract is sent, let the agent print a startup rejection
SUBMIT_WAIT_MS = 10000  # one wait per attempt; `herdr()` stops a call at 15s
UNBLOCK_WAIT_MS = 5000  # after an answer key, before the message
REJECTED = re.compile(
    r"not supported|unsupported model|unknown model|invalid model|model .*not found"
    r"|unexpected argument|unrecognized (?:option|arguments?)|^\s*usage:",
    re.I,
)
# The numbered choices of Codex's blocking start dialog; its passive update banner has none.
UPDATE_CHOICES = re.compile(r"\d\.\s*(?:Update now \(runs|Skip until next version)")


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


def update_prompt(pane: str) -> bool:
    """True when the pane shows a startup update prompt; an unreadable screen is not one."""
    try:
        done = herdr("pane", "read", pane, "--source", "visible")
    except (RuntimeError, OSError):
        return False
    shown = "" if done.returncode else done.stdout
    return "Update available" in shown and bool(UPDATE_CHOICES.search(shown))


def stop_update_prompt(name: str, pane: str, wt: Path, cli: str) -> None:
    """The choice belongs to the human: send no key and leave the pane for the answer."""
    raise RuntimeError(
        f"{name} not ready (startup update prompt, not folder trust); no keys sent. "
        f"Answer it yourself in the worker pane {pane}, which is left open (retained worktree "
        f"{wt}). Once the agent waits for input, run `{cli} worker resume` with this launch's "
        "arguments without the slug. Do not repeat launch with the same slug."
    )


def stop_not_ready(name: str, pane: str, wt: Path, kind: str, cli: str) -> None:
    """Trust belongs to the human; an unready agent must receive no keyboard input."""
    if update_prompt(pane):
        stop_update_prompt(name, pane, wt, cli)
    closed = herdr("pane", "close", pane)
    message = (
        f"{name} not ready (possible folder-trust prompt); no keys sent. "
        f"Open the retained worktree {wt}, run {kind} there yourself, review and "
        f"approve its folder-trust prompt if appropriate, then run `{cli} worker resume` "
        "with this launch's arguments without the slug. "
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


def send_contract(name: str, contract: str, pane: str, wt: Path, kind: str, cli: str) -> None:
    """Send once; stop without answering any prompt that blocks submission."""
    done = herdr("agent", "prompt", name, contract)
    if not_ready(done):
        stop_not_ready(name, pane, wt, kind, cli)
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


def left_idle(name: str) -> bool:
    """True once the agent works, blocks or finishes; a blocked agent has at least seen the text."""
    done = herdr(
        "agent",
        "wait",
        name,
        "--until",
        "working",
        "--until",
        "blocked",
        "--until",
        "done",
        "--timeout",
        str(SUBMIT_WAIT_MS),
    )
    return done.returncode == 0


def confirm_submitted(name: str, pane: str, wt: Path, cli: str) -> None:
    """The contract can sit unsent in the input box; press Enter once if the agent stays idle.

    A blocked agent is never sent a key: its dialog (trust, permission) belongs to the human.
    """
    if left_idle(name):
        return
    if update_prompt(pane):  # Enter would accept the update
        stop_update_prompt(name, pane, wt, cli)
    sent = herdr("agent", "send-keys", name, "enter")
    if sent.returncode:
        raise RuntimeError(f"agent send-keys failed: {(sent.stderr or sent.stdout).strip()}")
    if left_idle(name):
        return
    raise RuntimeError(
        f"agent_not_ready: {name} stayed idle after the contract and one Enter. "
        f"The worker pane {pane} is left open so the contract stays visible: submit it "
        f"yourself in the retained worktree {wt}, or close the pane with "
        f"`herdr pane close {pane}`. The branch and checkout remain; "
        "do not repeat launch with the same slug."
    )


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
    launcher.write_permissions(req, wt)
    launcher.run_prepare(cfg, req, wt)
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
        stop_not_ready(name, pane, wt, kind, cfg.cli)
    # Checked on success too: submitting the contract presses Enter, which would accept an update.
    if update_prompt(pane):
        stop_update_prompt(name, pane, wt, cfg.cli)
    if started.returncode:
        raise RuntimeError(f"agent start failed: {(started.stderr or started.stdout).strip()}")
    handoff = wt / req["handoff"]
    send_contract(
        name,
        req["contract"].replace("{worktree}", str(wt)),
        pane,
        wt,
        kind,
        cfg.cli,
    )
    rejected = rejection(name)
    if rejected:
        raise RuntimeError(f"{name} rejected its launch (check the model and flags): {rejected}")
    confirm_submitted(name, pane, wt, cfg.cli)
    return {"worker": name, "worktree": str(wt), "handoff": str(handoff), "base": base}


def read(req):
    """The agent's visible pane text, for `worker approve`."""
    done = herdr("agent", "read", req["worker"], "--source", "visible")
    if done.returncode:
        raise RuntimeError(f"agent read failed: {(done.stderr or done.stdout).strip()}")
    return {"text": done.stdout}


def unblocked(name: str) -> bool:
    """True once the answered prompt is gone; Herdr refuses a message to a blocked agent."""
    done = herdr(
        "agent",
        "wait",
        name,
        "--until",
        "working",
        "--until",
        "idle",
        "--until",
        "done",
        "--timeout",
        str(UNBLOCK_WAIT_MS),
    )
    return done.returncode == 0


def answer(req):
    """One key press for the open prompt, then an optional message for the worker."""
    sent = herdr("agent", "send-keys", req["worker"], req["key"])
    if sent.returncode:
        raise RuntimeError(f"agent send-keys failed: {(sent.stderr or sent.stdout).strip()}")
    if req.get("message"):
        if not unblocked(req["worker"]):
            raise RuntimeError(
                "key sent, but the message was not: the agent did not leave blocked in time"
            )
        done = herdr("agent", "prompt", req["worker"], req["message"])
        if done.returncode:
            raise RuntimeError(
                f"key sent, but the message failed: {(done.stderr or done.stdout).strip()}"
            )
    return {"sent": True}


def running_agent(wt: Path, kind: str, start: str) -> dict:
    """The one `kind` agent Herdr shows in `wt`, named or not."""
    found = [
        item
        for item in herdr_json("agent", "list")["agents"]
        if item.get("agent") == kind
        and any(
            item.get(key) and Path(item[key]).resolve() == wt.resolve()
            for key in ("foreground_cwd", "cwd")
        )
    ]
    if not found:
        raise RuntimeError(
            f"no running {kind} agent in {wt}; start it in a Herdr pane there with "
            f"`{start}`, then resume again"
        )
    if len(found) > 1:
        panes = ", ".join(item["pane_id"] for item in found)
        raise RuntimeError(f"{len(found)} {kind} agents run in {wt} (panes {panes}); keep only one")
    return found[0]


def check_sandboxed(pane: str, settings: Path, start: str) -> None:
    """The human may have started the agent by hand: read its real command line."""
    from . import worker_sandbox  # here: it loads the installer, which no other verb needs

    info = herdr_json("pane", "process-info", "--pane", pane)["process_info"]
    running = [p.get("argv") or [] for p in info.get("foreground_processes", [])]
    if not any(worker_sandbox.started_with(argv, settings) for argv in running):
        raise RuntimeError(
            f"the agent in pane {pane} runs without the sandbox flags; nothing was sent. Exit it "
            f"and start it there with `{start}`"
        )


def resume(cfg, req):
    """The contract to the agent the human started, or unblocked, in the retained worktree."""
    name, kind, wt = req["worker"], req["kind"], Path(req["worktree"])
    start = shlex.join([kind, *req["agent_args"]])
    agent = running_agent(wt, kind, start)
    pane = agent["pane_id"]
    if req.get("sandbox_settings"):
        check_sandboxed(pane, Path(req["sandbox_settings"]), start)
    if update_prompt(pane):
        raise RuntimeError(
            f"pane {pane} still shows a startup update prompt; no keys sent. "
            "Answer it there yourself, then resume again"
        )
    if agent.get("agent_status") not in READY:
        raise RuntimeError(
            f"the agent in pane {pane} is {agent.get('agent_status')}, not waiting for input; "
            "nothing was sent"
        )
    if agent.get("name") != name:
        herdr_json("agent", "rename", pane, name)
    done = herdr("agent", "prompt", name, req["contract"])
    if done.returncode:
        detail = (done.stderr or done.stdout).strip()
        raise RuntimeError(f"agent prompt failed, the pane is left open: {detail}")
    rejected = rejection(name)
    if rejected:
        raise RuntimeError(f"{name} rejected the contract (check the model and flags): {rejected}")
    confirm_submitted(name, pane, wt, cfg.cli)
    return {"resumed": True}


def send(req):
    """A correction as the next prompt. No key follows it: the pane may show a dialog by then."""
    name = req["worker"]
    done = herdr("agent", "prompt", name, req["message"])
    if done.returncode:
        raise RuntimeError(f"agent prompt failed: {(done.stderr or done.stdout).strip()}")
    if not left_idle(name):
        raise RuntimeError(
            f"{name} stayed idle after the message; look at its pane, where it may sit unsent"
        )
    return {"sent": True}


def answer_background_dialog(name: str) -> bool:
    """Press Enter once when the visible pane is Claude's background-work dialog on option 1.

    "Exit and stop tasks" is right for a finished worker whose worktree is about to go. Any
    other screen (a permission or trust prompt, the cursor on another option) gets no key.
    """
    shown = herdr("agent", "read", name, "--source", "visible")
    if shown.returncode or BACKGROUND_DIALOG not in shown.stdout:
        return False
    if not EXIT_AND_STOP.search(shown.stdout):
        return False
    return herdr("agent", "send-keys", name, "enter").returncode == 0


def workspace_for(root: Path, wt: Path) -> str | None:
    """The Herdr workspace whose worktree is `wt`; None when Herdr shows none.

    Herdr before 0.9.5 puts the path on `workspace list`; 0.9.5 only on `worktree list`.
    """
    done = herdr("workspace", "list")
    if done.returncode:
        raise RuntimeError(f"herdr workspace list failed: {(done.stderr or done.stdout).strip()}")
    target = wt.resolve()
    for item in json.loads(done.stdout)["result"]["workspaces"]:
        path = (item.get("worktree") or {}).get("path")
        if path and Path(path).resolve() == target:
            return item["workspace_id"]
    done = herdr("worktree", "list", "--cwd", str(root))
    if done.returncode:
        return None
    for item in json.loads(done.stdout)["result"].get("worktrees", []):
        if item.get("path") and Path(item["path"]).resolve() == target:
            return item.get("open_workspace_id")
    return None


def exit_agent(name: str) -> subprocess.CompletedProcess:
    """`agent exit`; Herdr 0.9.5 dropped it, so send /exit and wait for the agent to go."""
    done = herdr("agent", "exit", name)
    if not done.returncode or "herdr agent commands" not in done.stdout + done.stderr:
        return done
    gone = subprocess.CompletedProcess(done.args, 0, "", "")
    done = herdr("agent", "prompt", name, "/exit")
    if done.returncode:  # already gone counts as exited
        return gone if "agent_not_found" in done.stdout + done.stderr else done
    answered = False
    for _ in range(EXIT_WAIT_SECONDS):
        got = herdr("agent", "get", name)
        if got.returncode and "agent_not_found" in got.stdout + got.stderr:
            return gone
        if not answered:
            answered = answer_background_dialog(name)
        time.sleep(1)
    return subprocess.CompletedProcess(
        done.args, 1, "", f"still running {EXIT_WAIT_SECONDS}s after /exit"
    )


def stop(cfg, req):
    """End the agent. The workspace is looked up now, while its worktree still exists."""
    done = exit_agent(req["worker"])
    if done.returncode:
        raise RuntimeError((done.stderr or done.stdout).strip() or "herdr agent exit failed")
    workspace = workspace_for(cfg.root, Path(req["worktree"]))
    return {"stopped": True, **({"resource": f"workspace {workspace}"} if workspace else {})}


def close(req):
    done = herdr("workspace", "close", req["resource"].removeprefix("workspace "), "--group")
    if done.returncode:
        raise RuntimeError((done.stderr or done.stdout).strip() or "herdr workspace close failed")
    return {"closed": True}


HANDLERS = {
    "launch": launch,
    "read": lambda cfg, req: read(req),
    "answer": lambda cfg, req: answer(req),
    "resume": resume,
    "send": lambda cfg, req: send(req),
    "stop": stop,
    "close": lambda cfg, req: close(req),
}


def handle(cfg, verb, args, payload):
    return launcher.dispatch("herdr", HANDLERS, cfg, verb, args, payload)
