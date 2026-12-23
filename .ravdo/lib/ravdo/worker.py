"""`ravdo worker launch|watch`: selectable launch/status adapters, core readiness policy.

The contract text is the template in docs/process/worker-contract.md; the permission files are in
framework/worker/. Launch adapters implement the profile in docs/process/worker-launchers.md.
"""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from . import (
    adapter,
    approvals,
    board_backend,
    config,
    launcher,
    monitor,
    notifier,
    open_questions,
)

FRAMEWORK = Path(__file__).resolve().parents[2]
FILES = FRAMEWORK / "worker"
CONTRACT_DOC = FRAMEWORK / "docs" / "process" / "worker-contract.md"

LAUNCH_USAGE = (
    "usage: ravdo worker launch [--allow-repo-mismatch] <N> <slug> <claude|codex> "
    '<model> <effort> "<refs>" "<notes>"\n'
    "  N      task number (<prefix>-N)      slug   branch suffix: feat/<prefix>-N-<slug>\n"
    '  refs   records to read, e.g. "ADR-0012, CIR-0073"\n'
    "  notes  one or two lines of slice notes not in the task (may be empty)\n"
    "  env    HERDR_WS: workspace to open from (default: the focused one)\n"
    "         AGENT_NAME: agent name (default <prefix>N; "
    "set it when two parts of one task run at once)\n"
    "  repo   worktrees use that workspace's repo; it must match the current project's repo\n"
    "         --allow-repo-mismatch explicitly permits a different workspace repo"
)
WATCH_USAGE = (
    "usage: ravdo worker watch <agent> <worktree> <handoff-file> [min-commits] [must-contain]\n"
    "  Speaks only on BLOCKED, READY, a finished handoff over a dirty worktree, "
    "~10 min idle, and gone."
)
USAGE = (
    f"{LAUNCH_USAGE}\n{WATCH_USAGE}\n{approvals.USAGE}\n"
    "usage: ravdo worker finish <ID> [--delete-branch]\n"
    "usage: ravdo worker close <ID> [--delete-branch]\n"
    "usage: ravdo worker conformance [name|path]\n"
    "usage: ravdo worker monitor conformance [name|path]\n"
    "usage: ravdo worker notifier conformance [name|path]"
)

CODEX_EXTRAS = (
    " You do not read CLAUDE.md: use only .ravdo/ravdo, never pipe its output, "
    "and if a headless run hangs run suites one at a time. "
    "Git status, diff, add and commit are allowed and required; do not ask."
)
CODEX_GIT = (
    " The git directory is read-only in your sandbox: never rebase, merge or amend. "
    "The coordinator rebases, merges and amends your branch; if it is stale, say so in the handoff."
)
STARTS_FILE = "reports/codex-starts.json"  # Codex launch times (epoch seconds), gitignored
POLL_SECONDS = 15
IDLE_POLLS = 40  # 40 polls of 15 s: about 10 minutes
START_DELAY = 20  # let a fresh agent settle before the first poll


def fail(message: str, code: int = 2) -> int:
    print(f"ravdo: worker: {message}", file=sys.stderr)
    return code


def contract_template() -> str:
    """The fenced block under `## Template` in worker-contract.md."""
    text = CONTRACT_DOC.read_text(encoding="utf-8")
    match = re.search(r"^## Template\n+```[a-z]*\n(.*?)^```", text, re.S | re.M)
    if not match:
        raise RuntimeError(f"{CONTRACT_DOC}: no fenced block under '## Template'")
    return match.group(1).rstrip("\n")


def fetch_task(cfg: config.Config, task_id: str) -> dict | None:
    try:
        task = board_backend.resolve(cfg).call("get", task_id)["task"]
    except board_backend.BackendError:
        return None
    return task if isinstance(task, dict) else None


def open_question_refusal(task_id: str, task: dict) -> str | None:
    """Launch waits for the operator: answered or deferred questions pass, open ones do not."""
    pending = open_questions.unanswered(task.get("body"))
    if not pending:
        return None
    listed = "; ".join(q["text"] for q in pending)
    return (
        f"{task_id} has unanswered open questions: {listed}. Ask them in the up-front "
        "confirmation, then mark each answered [x] or deferred [~] in the task and launch again"
    )


def render_contract(
    cfg: config.Config,
    task_id: str,
    branch: str,
    handoff: Path,
    title: str,
    refs: str,
    notes: str,
    kind: str,
) -> str:
    prefix = cfg.prefix
    text = contract_template()
    text = text.replace("feat/{prefix}-N-slug", branch).replace("{prefix}-N", task_id)
    text = (
        text.replace("{prefix}", prefix)
        .replace("{check}", f"{cfg.cli} check")
        .replace("{handoff}", str(handoff))
    )
    text = text.replace(f"task {task_id} in", f"task {task_id} ({title}) in", 1)
    extra = (
        f"\nThe task: `{cfg.cli} backlog task {task_id} --plain`. "
        f"Records to read: {refs or 'none'}. "
        f"Check: `{cfg.cli} check --jobs 4`."
    )
    if notes:
        extra += f"\n{notes}"
    return text + extra + (CODEX_EXTRAS + CODEX_GIT if kind == "codex" else "")


def permission_files(kind: str) -> list[dict]:
    path, source = (
        (".claude/settings.local.json", "claude-settings.json")
        if kind == "claude"
        else (".codex/rules/worker.local.rules", "codex-worker.rules")
    )
    return [{"path": path, "content": (FILES / source).read_text(encoding="utf-8")}]


def agent_args(kind: str, model: str, effort: str) -> list[str]:
    if kind == "claude":
        return ["--model", model, "--effort", effort]
    return [
        "-m",
        model,
        "-c",
        f"model_reasoning_effort={effort}",
        "-s",
        "workspace-write",
        "-a",
        "on-request",
    ]


def recent_codex_starts(cfg: config.Config) -> list[float]:
    """Launch times within the last hour, oldest first; a missing or bad file is empty."""
    try:
        times = json.loads((cfg.root / STARTS_FILE).read_text(encoding="utf-8"))
        cutoff = time.time() - 3600
        return sorted(t for t in times if isinstance(t, (int, float)) and t > cutoff)
    except (OSError, ValueError, TypeError):
        return []


def codex_cap_refusal(cfg: config.Config) -> str | None:
    cap = cfg.get("policy", "codex_starts_per_hour", default=2)
    recent = recent_codex_starts(cfg)
    if not cap or len(recent) < cap:
        return None
    minutes = max(1, -(-int(recent[len(recent) - cap] + 3600 - time.time()) // 60))
    return (
        f"Codex is capped at {cap} starts per hour (policy.codex_starts_per_hour); the next slot "
        f"opens in {minutes} min. Launch a Claude worker instead, or wait."
    )


def record_codex_start(cfg: config.Config) -> None:
    path = cfg.root / STARTS_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(recent_codex_starts(cfg) + [time.time()]), encoding="utf-8")
    except OSError as err:
        print(f"ravdo: worker: could not record the Codex start: {err}", file=sys.stderr)


def claim(cfg: config.Config, task_id: str, name: str, base: str, record: str) -> str | None:
    """Claim the task on the base branch: In Progress, the assignee and the provider record, then
    one commit of the task file alone. None on success, otherwise why it was not done.
    """
    root = str(cfg.root)
    try:
        branch = git_out(cfg.root, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch != base:
            return f"{root} is on {branch}, not {base}"
        backend = board_backend.resolve(cfg)
        rel = backend.call("get", task_id).get("path")
        if not isinstance(rel, str) or not rel:
            return f"the board gave no task file path for {task_id}"
        target = (cfg.root / rel).resolve()
        if not target.is_file() or not target.is_relative_to(cfg.root.resolve()):
            return f"the board's task file path {rel!r} is not a file in the project"
        if git_out(cfg.root, "status", "--porcelain", "--", rel).strip():
            return f"{rel} has uncommitted changes"
        rc = backend.passthrough(
            [
                "task",
                "edit",
                task_id,
                "-s",
                "In Progress",
                "-a",
                f"@{name}",
                "--append-notes",
                record,
            ],
            stdin=subprocess.DEVNULL,
        )
        if rc:
            return f"the board's task edit exited {rc}"
        git_out(cfg.root, "add", "--", rel)
        git_out(cfg.root, "commit", "-q", "-m", f"Claim {task_id} for {name}", "--", rel)
    except (adapter.AdapterError, OSError, RuntimeError) as err:
        return str(err)
    return None


def launch(cfg: config.Config, args: list[str]) -> int:
    allow_mismatch = args[:1] == ["--allow-repo-mismatch"]
    if allow_mismatch:
        args = args[1:]
    if len(args) != 7:
        return fail(LAUNCH_USAGE)
    num, slug, kind, model, effort, refs, notes = args
    if not num.isdigit():
        return fail(f"task number must be digits, got {num!r}")
    if kind not in ("claude", "codex"):
        return fail("kind must be claude or codex")
    agents = cfg.get("project", "agents")
    if kind not in agents:
        return fail(f"{kind} is not in [project] agents ({', '.join(agents)})")
    allowed = cfg.get("models", "allowed")
    if model not in allowed:
        return fail(f"model {model!r} is not in models.allowed ({', '.join(allowed)})")
    if not effort:
        return fail("an explicit effort is required; never rely on the tool's default")
    prefix = cfg.prefix
    task_id = f"{prefix}-{num}"
    task = fetch_task(cfg, task_id)
    title = (task or {}).get("title")
    title = title.strip() if isinstance(title, str) else ""
    if not title:
        return fail(f"task {task_id} not found on the board", 1)
    refusal = open_question_refusal(task_id, task)
    if refusal:
        return fail(refusal, 1)
    refusal = codex_cap_refusal(cfg) if kind == "codex" else None
    if refusal:
        return fail(refusal, 1)
    low = prefix.lower()
    branch, label = f"feat/{low}-{num}-{slug}", f"{low}-{num}"
    name = os.environ.get("AGENT_NAME") or f"{low}{num}"
    try:
        handoff_path = f"reports/{label}-handoff.md"
        req = {
            "name": name,
            "task": task_id,
            "branch": branch,
            "label": label,
            "kind": kind,
            "model": model,
            "effort": effort,
            "agent_args": agent_args(kind, model, effort),
            "allow_repo_mismatch": allow_mismatch,
            "handoff": handoff_path,
            "permissions": permission_files(kind),
            "contract": render_contract(
                cfg, task_id, branch, Path("{worktree}") / handoff_path, title, refs, notes, kind
            ),
        }
        result = launcher.resolve(cfg).call("launch", payload=req)
        wt, handoff, base = (result[k] for k in ("worktree", "handoff", "base"))
    except (adapter.AdapterError, OSError, RuntimeError) as err:
        return fail(str(err), 1)
    if kind == "codex":
        record_codex_start(cfg)
    print(f"launched {name} ({kind} {model} {effort}) on {branch}, workspace {label}")
    record = f"Launched {name}: provider {kind}, model {model}, effort {effort}."
    problem = claim(cfg, task_id, name, base, record)
    if problem is None:
        print(f"claimed {task_id} on {base} for @{name}")
    else:
        print(f"ravdo: worker: could not claim {task_id}: {problem}", file=sys.stderr)
        print(f'claim on {base}: {cfg.cli} backlog task edit {task_id} -s "In Progress" -a @{name}')
    print(f"watch: {cfg.cli} worker watch {name} {wt} {handoff}")
    return 0


def git_out(wt: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(wt), *args], capture_output=True, text=True, check=False, timeout=10
    )
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def last_line(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""


def emit(sink, event: str, agent: str, line: str) -> None:
    """Print the event line, then route it. Delivery trouble is reported, never fatal."""
    print(line, flush=True)
    summary = line[: notifier.SUMMARY_MAX]
    try:
        sent = sink.call("notify", payload={"event": event, "worker": agent, "summary": summary})
        if not sent["delivered"]:
            print(f"ravdo: notifier {sink.name}: {event} event not delivered", file=sys.stderr)
    except (adapter.AdapterError, OSError) as err:
        print(f"ravdo: {err}", file=sys.stderr, flush=True)


def watch(
    cfg: config.Config,
    agent: str,
    wt: Path,
    handoff: Path,
    min_commits: int | str = 0,
    must: str = "",
    *,
    base: str | None = None,
    interval: float = POLL_SECONDS,
    idle_polls: int = IDLE_POLLS,
    delay: float = 0,
) -> int:
    """One line per event worth acting on. 0 when ready, 1 when the agent is gone.

    Ready: agent not working, the handoff's last line is HANDOFF COMPLETE, more than `min_commits`
    commits on the branch, a clean worktree and (if given) `must` in the handoff. Codex's sandbox
    leaves an empty read-only `.aws` placeholder; an untracked `.aws` is not dirt. Each line is
    also routed to the selected notifier (docs/process/worker-notifiers.md); that never changes
    the outcome.
    """
    selected, sink = monitor.resolve(cfg), notifier.resolve(cfg)
    base = base or config.worker_base(cfg, wt)
    min_commits = int(min_commits)
    idle = 0
    blocked = dirty_said = False
    time.sleep(delay)
    while True:
        result = selected.call("status", payload={"worker": agent, "worktree": str(wt.resolve())})
        status = result["status"]
        if status == "blocked":
            if not blocked:
                hint = f" ({result['hint']})" if result.get("hint") else ""
                parsed = approvals.blocked_line(cfg, agent, str(wt.resolve()))
                emit(sink, "blocked", agent, f"BLOCKED: needs approval{hint}{parsed}")
            blocked = True
        else:
            blocked = False
        count = git_out(wt, "rev-list", "--count", f"{base}..HEAD").strip()
        commits = int(count) if count.isdigit() else 0
        dirt = [
            line for line in git_out(wt, "status", "--porcelain").splitlines() if line != "?? .aws"
        ]
        done_line = last_line(handoff) == "HANDOFF COMPLETE"
        has_phrase = not must or must in (
            handoff.read_text(encoding="utf-8", errors="replace") if handoff.is_file() else ""
        )
        if status != "working" and done_line and commits > min_commits and has_phrase:
            if not dirt:
                emit(sink, "ready", agent, f"READY: {commits} commits")
                return 0
            if not dirty_said:
                line = f"HANDOFF COMPLETE but worktree dirty: {' '.join(dirt[:3])}"
                emit(sink, "dirty", agent, line)
            dirty_said = True
        idle = idle + 1 if status in ("idle", "done") else 0
        if idle == idle_polls:
            emit(sink, "idle", agent, f"IDLE ~10 min without handoff (commits={commits})")
        if status == "gone":
            emit(sink, "gone", agent, "agent gone")
            return 1
        time.sleep(interval)


def main(cfg: config.Config, args: list[str]) -> int:
    if args[:2] == ["notifier", "conformance"]:
        from . import notifier_conformance

        return notifier_conformance.main(cfg, args[2:])
    if args[:2] == ["monitor", "conformance"]:
        from . import monitor_conformance

        return monitor_conformance.main(cfg, args[2:])
    if args[:1] == ["conformance"]:
        from . import launcher_conformance

        return launcher_conformance.main(cfg, args[1:])
    if args[:1] == ["finish"]:
        from . import worker_finish

        return worker_finish.main(cfg, args[1:])
    if args[:1] == ["close"]:
        from . import worker_finish

        return worker_finish.main(cfg, args[1:], "close")
    if args[:1] == ["launch"]:
        return launch(cfg, args[1:])
    if args[:1] == ["approve"]:
        return approvals.main(cfg, args[1:])
    if args[:1] == ["watch"] and 4 <= len(args) <= 6:
        try:
            monitor.resolve(cfg)  # Fail a missing selection before probing Git or waiting.
            notifier.resolve(cfg)
            base = config.worker_base(cfg, Path(args[2]))
            return watch(
                cfg,
                args[1],
                Path(args[2]),
                Path(args[3]),
                *args[4:],
                base=base,
                delay=START_DELAY,
            )
        except (
            adapter.AdapterError,
            RuntimeError,
            OSError,
            ValueError,
            subprocess.SubprocessError,
        ) as err:
            return fail(str(err), 1)
    return fail(USAGE)
