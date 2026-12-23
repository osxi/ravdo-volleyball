"""A headless worker's process and log, for launcher_headless.py and monitor_headless.py.

The record (`agent.json`) and the log (`agent.log`) are in the worker's folder in the main
checkout's `reports/workers/`, which a sandboxed worker cannot write (worker_state.py).

A pid alone does not name a process: the system hands it out again. So the record holds the start
time and the boot too, and nothing is signaled or called alive unless all of them match.
"""

import json
import os
import subprocess
from pathlib import Path

from . import worker_state

LOG = "agent.log"
TAIL_BYTES = 512 * 1024
LINE_MAX = 300
STAT = Path("/proc/self/stat")


def process_namespace() -> str:
    """Pids mean something only inside one namespace (a container, a sandboxed shell)."""
    try:
        return os.readlink("/proc/self/ns/pid")
    except OSError:
        return ""


def identity(pid: int) -> dict:
    """{started, namespace} of a running process; {} when there is none or only a zombie."""
    if STAT.exists():
        try:
            stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="utf-8").strip()
        except OSError:
            return {}
        fields = stat.rpartition(")")[2].split()  # the name before it can hold anything
        state, started = fields[0], f"{boot} {fields[19]}"
    else:  # macOS: the start in whole seconds, in one time zone; no pid returns that soon
        done = subprocess.run(
            ["ps", "-o", "stat=", "-o", "lstart=", "-p", str(pid)],
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
            capture_output=True, text=True, check=False, timeout=10,
        )  # fmt: skip
        state, _, started = done.stdout.strip().partition(" ")
    if not started or state[:1] in ("", "Z", "X"):
        return {}
    return {"started": started.strip(), "namespace": process_namespace()}


def alive(agent: dict) -> bool:
    """True when the very process this record names still runs."""
    pid = agent.get("pid")
    if type(pid) is not int or pid <= 1 or not agent.get("started"):
        return False
    if agent.get("namespace", "") != process_namespace():
        raise RuntimeError(
            f"{agent['worker']} was started in another process namespace (a container or a "
            "sandboxed shell), so this one cannot see whether it runs. Use the shell that started "
            f"it; if that has ended, delete {agent.get('record', worker_state.AGENT)} and retry"
        )
    return identity(pid).get("started") == agent["started"]


def log_path(root: Path, agent: dict) -> Path:
    return worker_state.folder(root, agent["branch"]) / LOG


def events(root: Path, agent: dict, first: bool = False) -> list:
    """The last part of the current turn's log (or its `first` part), oldest line first: an
    object per JSON line, else the text."""
    start = agent.get("offset", 0)
    try:
        with log_path(root, agent).open("rb") as fh:
            cut = start if first else max(start, fh.seek(0, os.SEEK_END) - TAIL_BYTES)
            fh.seek(cut)
            lines = fh.read(TAIL_BYTES).decode("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    if cut > start:
        lines = lines[1:]  # it starts in the middle of one
    out = []
    for line in filter(str.strip, lines):
        try:
            event = json.loads(line)
        except ValueError:
            event = line
        out.append(event if isinstance(event, dict) else line)
    return out


def text_of(value) -> str:
    """One printable line: the log holds whatever the worker printed, terminal codes too."""
    text = value if isinstance(value, str) else json.dumps(value)
    text = "".join(c if c.isprintable() else " " for c in text)
    text = " ".join(text.split())
    return text if len(text) <= LINE_MAX else text[: LINE_MAX - 3] + "..."


def table(value) -> dict:
    return value if isinstance(value, dict) else {}


def outcome(found: list) -> tuple[bool | None, str]:
    """(did the turn end well, its last word); None when the agent never said how it ended."""
    for event in reversed(found):
        kind = table(event).get("type")
        if kind == "result":  # Claude Code
            said = event.get("result") or event.get("subtype") or "error"
            return event.get("is_error") is False, text_of(said)
        if kind == "turn.completed":  # Codex
            return True, "turn completed"
        if kind in ("turn.failed", "error"):
            return False, text_of(table(event.get("error")).get("message") or event.get("message"))
    return None, text_of(found[-1]) if found else "no output"


def replied(found: list) -> bool:
    """True once the model has answered: the login, the model name and the flags were accepted."""
    return any(table(event).get("type") in ("assistant", "item.completed") for event in found)


def codex_thread(found: list) -> str:
    ids = (e.get("thread_id") for e in found if table(e).get("type") == "thread.started")
    return next((i for i in ids if isinstance(i, str)), "")


def describe(event) -> list[str]:
    """What a person wants to see of one log event; nothing for bookkeeping ones."""
    if isinstance(event, str):
        return [text_of(event)]
    kind = event.get("type")
    if kind in ("result", "turn.completed", "turn.failed", "error"):
        ok, said = outcome([event])
        return [f"turn ended: {said}" if ok else f"error: {said}"]
    if kind == "item.completed":
        item = table(event.get("item"))
        if item.get("type") == "command_execution":
            return [f"$ {text_of(item.get('command'))} (exit {item.get('exit_code')})"]
        if item.get("type") == "file_change":
            changed = item.get("changes") if isinstance(item.get("changes"), list) else []
            return [f"changed {text_of(table(c).get('path'))}" for c in changed]
        return [text_of(item["text"])] if item.get("text") else []
    if kind != "assistant":
        return []
    out = []
    content = table(event.get("message")).get("content")
    for block in content if isinstance(content, list) else []:
        block = table(block)
        if block.get("type") == "text" and block.get("text"):
            out.append(text_of(block["text"]))
        if block.get("type") == "tool_use":
            used = table(block.get("input"))
            keys = ("command", "file_path", "pattern", "description")
            what = next((used[k] for k in keys if used.get(k)), "")
            out.append(f"{text_of(block.get('name'))}: {text_of(what)}")
    return out
