"""Bundled headless launcher: a worker as a detached background process, with no terminal app.

One process is one turn: `claude -p` or `codex exec` reads its prompt from a file, writes JSON
lines to a log and ends. A correction starts the next turn of the same session. The record, prompt
and log are in the worker's folder in the main checkout (headless.py).
"""

import contextlib
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import config, headless, launcher, worker_state

PROMPT = "prompt.md"
START_SECONDS = 20  # how long a start is watched for a rejection
SETTLE_SECONDS = 2  # after the first answer, for an error that follows it at once
TERM_SECONDS = 10  # from the polite signal to the hard one
READ_LINES = 30
# The coordinator's own: a worker with RAVDO_ROOT would run ravdo on the main checkout, and the
# rest would tie its session to the coordinator's. Sign-in and provider variables stay.
NOT_INHERITED = {
    "RAVDO_ROOT",
    "RAVDO_CODE_ROOT",
    "RAVDO_CONFIG",
    "RAVDO_PROTOCOL",
    "CLAUDECODE",
    "CLAUDE_CODE_CHILD_NOTES_DIR",
    "CLAUDE_CODE_CHILD_SESSION",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN",
    "CLAUDE_CODE_SESSION_ATTENDED",
    "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_SSE_PORT",
    "CLAUDE_EFFORT",
    "CLAUDE_PID",
}


def environment() -> dict:
    return {
        k: v for k, v in os.environ.items() if k not in NOT_INHERITED and not k.startswith("HERDR_")
    }


def command(agent: dict, fresh: bool) -> list[str]:
    """The agent's command line; every turn passes all flags again, the sandbox's too."""
    args, session = agent["agent_args"], agent["session"]
    if agent["kind"] == "claude":
        if "--permission-mode" not in args:  # nobody can answer a prompt: refuse instead
            args = [*args, "--permission-mode", "dontAsk"]
        turn = ["--session-id" if fresh else "--resume", session]
        return ["claude", "-p", *turn, "--output-format", "stream-json", "--verbose", *args]
    # The host's flags are for the terminal app: `exec` has no `-a`, and `-c` also holds on resume.
    out, rest = [], iter(args)
    for arg in rest:
        if arg == "-s":
            out += ["-c", f"sandbox_mode={next(rest)}"]
        elif arg == "-a":
            next(rest)
            out += ["-c", "approval_policy=never"]
        else:
            out.append(arg)
    return ["codex", "exec", "--json", *out, *([] if fresh else ["resume", session]), "-"]


def need_program(kind: str) -> None:
    if not shutil.which(kind):
        raise RuntimeError(f"{kind} is not on PATH; install it before launching a {kind} worker")


def warn_uncontained(agent: dict) -> None:
    """`claude -p` has no trust dialog; only the sandbox's flags keep the worktree's hooks out."""
    if agent["kind"] == "claude" and "--settings" not in agent["agent_args"]:
        print(
            f"ravdo: worker: warning: {agent['worker']} is not contained: it runs without the OS "
            "sandbox, with your permissions, and Claude Code loads the settings and hooks in "
            f"{agent['worktree']} without asking for folder trust",
            file=sys.stderr,
        )


def start(cfg, agent: dict, prompt: str, fresh: bool) -> None:
    """Start one turn and record its process; then wait until it is clear that it runs."""
    root, wt = cfg.root, Path(agent["worktree"])
    where = worker_state.folder(root, agent["branch"])
    need_program(agent["kind"])
    with worker_state.locked(root):  # two corrections at once must not start two turns
        now = worker_state.agent(root, wt)
        if now and headless.alive(now):
            raise RuntimeError(f"{agent['worker']} is still working; nothing was started")
        warn_uncontained(agent)
        if fresh and agent["kind"] == "claude":
            agent["session"] = str(uuid.uuid4())  # Claude Code takes an id only once
        log = headless.log_path(root, agent)
        agent |= {"offset": log.stat().st_size if log.exists() else 0, "pid": 0, "started": ""}
        agent |= {"turn": agent.get("turn", 0) + 1, "record": str(where / worker_state.AGENT)}
        worker_state.save_agent(root, agent)
        (where / PROMPT).write_text(prompt, encoding="utf-8")
        with (where / PROMPT).open("rb") as given, log.open("ab") as out:
            proc = subprocess.Popen(
                command(agent, fresh), cwd=wt, env=environment(),
                stdin=given, stdout=out, stderr=out, start_new_session=True,
            )  # fmt: skip
        try:
            agent |= {"pid": proc.pid, **headless.identity(proc.pid)}
            worker_state.save_agent(root, agent)
        except BaseException:  # a process nobody has a record of must not stay
            proc.kill()
            proc.wait()
            raise
    try:
        watch_start(cfg, agent, proc)
    finally:
        proc.returncode = proc.returncode or 0  # it outlives this command on purpose


def watch_start(cfg, agent: dict, proc: subprocess.Popen) -> None:
    deadline = time.monotonic() + START_SECONDS
    settled = None  # when a start that got an answer counts as good
    while time.monotonic() < deadline:
        code = proc.poll()
        found = headless.events(cfg.root, agent)
        ok, said = headless.outcome(found)
        if code is not None:
            if code or ok is False:
                raise RuntimeError(
                    f"{agent['worker']} ended at once (exit {code}): {said}. "
                    f"Its log is {headless.log_path(cfg.root, agent)}"
                )
            return
        if settled is None and headless.replied(found):
            settled = time.monotonic() + SETTLE_SECONDS
        # After a logged error, wait for the exit that follows: it can take longer than settling.
        if settled is not None and ok is not False and time.monotonic() >= settled:
            return
        time.sleep(0.05)


def checkout(cfg, req) -> tuple[Path, str]:
    """A new worktree on a new branch, beside the main checkout, never inside it."""
    repo = worker_state.main_checkout(cfg.root)
    base = config.worker_base(cfg, repo)
    # A folder with the checkout's name, so telemetry still knows it once it is removed.
    wt = repo.parent / ".ravdo-worktrees" / repo.name / req["branch"].replace("/", "-")
    try:
        wt.parent.mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise RuntimeError(f"cannot make the worktree folder {wt.parent}: {err}") from None
    done = subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-b", req["branch"], str(wt), base],
        capture_output=True, text=True, check=False, timeout=launcher.TIMEOUT - 20,
    )  # fmt: skip
    if done.returncode:
        raise RuntimeError(f"git worktree add failed: {done.stderr.strip()}")
    return wt.resolve(), base


def record(req, worker: str, wt: Path) -> dict:
    """What later turns need. Written before the first one, so the worker is known as headless."""
    kept = {key: req[key] for key in ("task", "branch", "kind", "agent_args")}
    return {"worker": worker, "worktree": str(wt), "session": "", **kept}


def launch(cfg, req):
    need_program(req["kind"])
    wt, base = checkout(cfg, req)
    launcher.write_permissions(req, wt)
    launcher.run_prepare(cfg, req, wt)
    agent = record(req, req["name"], wt)
    contract = req["contract"].replace("{worktree}", str(wt))
    try:
        start(cfg, agent, contract, fresh=True)
    except (RuntimeError, OSError) as err:
        raise RuntimeError(
            f"{err}. The branch and the worktree {wt} remain. Fix the cause, then run "
            f"`{cfg.cli} worker resume` with this launch's arguments without the slug; "
            "do not repeat launch with the same slug"
        ) from None
    handoff = str(wt / req["handoff"])
    return {"worker": req["name"], "worktree": str(wt), "handoff": handoff, "base": base}


def resume(cfg, req):
    """Start the agent in a retained worktree with its contract: a new session."""
    wt = Path(req["worktree"])
    known = worker_state.agent(cfg.root, wt) or {}
    agent = {**record(req, req["worker"], wt), "turn": known.get("turn", 0)}
    start(cfg, agent, req["contract"], fresh=True)
    return {"resumed": True}


def find(cfg, req) -> dict | None:
    if "worktree" in req:
        return worker_state.agent(cfg.root, Path(req["worktree"]))
    known = worker_state.records(cfg.root, worker_state.AGENT, ("worker", "branch", "worktree"))
    return next((a for a in known if a["worker"] == req["worker"]), None)


def needed(cfg, req) -> dict:
    agent = find(cfg, req)
    if agent is None:
        raise RuntimeError(f"no headless worker {req['worker']} is recorded")
    return agent


def send(cfg, req):
    agent = needed(cfg, req)
    if headless.alive(agent):
        raise RuntimeError(
            f"{agent['worker']} is still working and takes no message until its turn ends"
        )
    if not agent["session"] and agent["kind"] == "codex":
        agent["session"] = headless.codex_thread(headless.events(cfg.root, agent, first=True))
    if not agent["session"]:
        raise RuntimeError(f"{agent['worker']} has no session to continue; use `worker resume`")
    args = agent["agent_args"]
    settings = args[args.index("--settings") + 1] if "--settings" in args else ""
    if settings and not Path(settings).is_file():
        raise RuntimeError(f"the sandbox settings {settings} are missing; nothing was started")
    start(cfg, agent, req["message"], fresh=False)
    return {"sent": True}


def read(cfg, req):
    agent = needed(cfg, req)
    found = headless.events(cfg.root, agent)
    lines = [line for event in found for line in headless.describe(event) if line]
    log = headless.log_path(cfg.root, agent)
    state = "is working" if headless.alive(agent) else "has ended its turn"
    quiet = f", last output {time.time() - log.stat().st_mtime:.0f}s ago" if log.exists() else ""
    head = f"{agent['worker']} ({agent['kind']}) {state}, turn {agent.get('turn', 0)}{quiet}"
    return {"text": "\n".join([head, f"log: {log}", *lines[-READ_LINES:]]) + "\n"}


def end(agent: dict) -> None:
    """End the worker's process group, but only while its leader is the process we started."""
    for sig, seconds in ((signal.SIGTERM, TERM_SECONDS), (signal.SIGKILL, 5)):
        if not headless.alive(agent):
            return
        with contextlib.suppress(ProcessLookupError):
            os.killpg(agent["pid"], sig)
        deadline = time.monotonic() + seconds
        while headless.alive(agent) and time.monotonic() < deadline:
            time.sleep(0.05)
    if headless.alive(agent):
        raise RuntimeError(f"{agent['worker']} (pid {agent['pid']}) does not end")


def stop(cfg, req):
    agent = find(cfg, req)
    if agent is not None:  # none: started by hand or by another launcher, as Herdr's "not found"
        end(agent)
    return {"stopped": True}


HANDLERS = {
    "launch": launch,
    "read": read,
    "resume": resume,
    "send": send,
    "stop": stop,
}


def handle(cfg, verb, args, payload):
    extra = {"one_turn": True}
    return launcher.dispatch("headless", HANDLERS, cfg, verb, args, payload, extra)
