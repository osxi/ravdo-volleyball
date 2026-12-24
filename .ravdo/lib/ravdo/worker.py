"""`ravdo worker launch|watch`: selectable launch/status adapters, core readiness policy.

The contract text is the template in docs/process/worker-contract.md; the permission files are in
framework/worker/. Launch adapters implement the profile in docs/process/worker-launchers.md.
"""

import json
import os
import re
import shlex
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
    modules,
    monitor,
    notifier,
    open_questions,
    pinned,
    telemetry,
    worker_linked,
    worker_sandbox,
    worker_slots,
    worker_state,
    worker_traces,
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
    "  runs in Herdr when it is installed, else as a background process; [worker] launcher in\n"
    "  ravdo.toml chooses (herdr, headless or your own)\n"
    "  env    HERDR_WS: workspace to open from (default: the focused one)\n"
    "         AGENT_NAME: agent name (default <prefix>N; "
    "set it when two parts of one task run at once)\n"
    "  repo   worktrees use that workspace's repo; it must match the current project's repo\n"
    "         --allow-repo-mismatch explicitly permits a different workspace repo"
)
RESUME_USAGE = (
    'usage: ravdo worker resume <N> <claude|codex> <model> <effort> "<refs>" "<notes>"\n'
    "  sends the contract to the agent in the retained worktree (Herdr: the one you started\n"
    "  there; headless: a new process) and claims the task, after a launch that did not start;\n"
    "  same arguments as that launch, without the slug"
)
WATCH_USAGE = (
    "usage: ravdo worker watch <agent> <worktree> <handoff-file> [min-commits] [must-contain]\n"
    "  Speaks only on BLOCKED, READY, a finished handoff over a dirty worktree, "
    "~10 min idle, and gone.\n"
    "  A Codex worker's finished handoff over uncommitted changes is DONE, awaiting your commit."
)
USAGE = (
    f"{LAUNCH_USAGE}\n{RESUME_USAGE}\n{WATCH_USAGE}\n"
    "usage: ravdo worker read <ID>\n"
    'usage: ravdo worker send <ID> "<message>"\n'
    f"{approvals.USAGE}\n"
    "usage: ravdo worker finish <ID> [--delete-branch] [--changelog-reviewed]\n"
    "usage: ravdo worker close <ID> [--delete-branch]\n"
    "usage: ravdo worker commit <ID>\n"
    "usage: ravdo worker refresh <ID>\n"
    "usage: ravdo worker prepare [<ID> <branch>] <worktree>   (a launcher runs it)\n"
    "usage: ravdo worker conformance [name|path]\n"
    "usage: ravdo worker monitor conformance [name|path]\n"
    "usage: ravdo worker notifier conformance [name|path]"
)

CODEX_EXTRAS = (
    " You do not read CLAUDE.md: use only .ravdo/ravdo, never pipe its output, "
    "and if a headless run hangs run suites one at a time. "
    "Git status and diff are allowed. Leave your changes uncommitted: this replaces the rule above "
    "to commit, and add and commit are forbidden for you; the coordinator reads the diff and "
    "commits. Append HANDOFF COMPLETE after the final check, with no commit."
)
CODEX_GIT = (
    " The git directory is read-only in your sandbox: never rebase, merge or amend. "
    "The coordinator rebases, merges and amends your branch; if it is stale, say so in the handoff."
)
# For a launcher whose capabilities say `one_turn`: the agent's process ends with its turn.
ONE_TURN = (
    " You run in the background without a terminal: nobody can answer a question, and your process "
    "ends with your turn. Run commands in the foreground, with a timeout long enough for the full "
    "check, and do not end your turn before the handoff's last line is HANDOFF COMPLETE."
)
# Launch writes one of these into the worktree; the Codex one also marks a Codex worker.
CLAUDE_PERMISSIONS = ".claude/settings.local.json"
CODEX_PERMISSIONS = ".codex/rules/worker.local.rules"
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
    sandboxed: bool = False,
    alone: bool = False,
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
    task = f"`{cfg.cli} backlog task {task_id} --plain`"
    if sandboxed:
        task = f"read {task_file(task_id)} (the board command may need the network)"
    extra = (
        f"\nThe task: {task}. Records to read: {refs or 'none'}. Check: `{cfg.cli} check --jobs 4`."
    )
    if notes:
        extra += f"\n{notes}"
    extra += worker_linked.contract(cfg)
    last = ONE_TURN if alone else ""
    if sandboxed:
        return text + extra + "\n" + worker_sandbox.CONTRACT.strip() + last
    return text + extra + (CODEX_EXTRAS + CODEX_GIT if kind == "codex" else "") + last


def one_turn(selected: launcher.Launcher) -> bool:
    return selected.capabilities().get("one_turn") is True


def task_file(task_id: str) -> str:
    return f"reports/{task_id.lower()}-task.md"


def sandbox_files(task_id: str, task: dict) -> list[dict]:
    """A sandboxed worker's files in the worktree. Its real settings lie outside it; the deny
    rules here are for a human who opens the agent there without them."""
    shipped = json.loads((FILES / "claude-settings.json").read_text(encoding="utf-8"))
    denies = {"permissions": {"deny": shipped["permissions"]["deny"]}}
    body = task.get("body") if isinstance(task.get("body"), str) else ""
    apart = [c for c in task.get("criteria") or [] if c["text"] not in body]
    if apart:  # some boards keep them outside the body
        listed = (f"- [{'x' if c.get('done') else ' '}] {c['text']}" for c in apart)
        body += "\n\n## Acceptance criteria\n\n" + "\n".join(listed)
    return [
        {"path": CLAUDE_PERMISSIONS, "content": json.dumps(denies, indent=2) + "\n"},
        {"path": task_file(task_id), "content": f"# {task_id}: {task_title(task)}\n\n{body}\n"},
    ]


def permission_files(kind: str) -> list[dict]:
    path, source = (
        (CLAUDE_PERMISSIONS, "claude-settings.json")
        if kind == "claude"
        else (CODEX_PERMISSIONS, "codex-worker.rules")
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


def starts_path(cfg: config.Config) -> Path:
    """The start record lives in the main checkout, so every linked worktree shares one cap."""
    return worker_state.main_checkout(cfg.root) / STARTS_FILE


def recent_codex_starts(cfg: config.Config) -> list[float]:
    """Launch times within the last hour, oldest first; a missing or bad file is empty."""
    try:
        times = json.loads(starts_path(cfg).read_text(encoding="utf-8"))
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
    path = starts_path(cfg)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(recent_codex_starts(cfg) + [time.time()]), encoding="utf-8")
    except OSError as err:
        print(f"ravdo: worker: could not record the Codex start: {err}", file=sys.stderr)


def claim(cfg: config.Config, task_id: str, name: str, base: str, record: str) -> str | None:
    """Claim the task on the base branch: In Progress, the assignee and the provider record, then
    one commit of the task file alone. None on success, otherwise why it was not done.

    With a separate workflow repository the claim is a commit there, on that repository's own
    default branch: `base` and [policy] base_branch are the code's.
    """
    home = cfg.workflow
    try:
        if cfg.linked:
            base = config.default_branch(home)
        branch = git_out(home, "rev-parse", "--abbrev-ref", "HEAD").strip()
        if branch != base:
            return f"{home} is on {branch}, not {base}"
        backend = board_backend.resolve(cfg)
        rel = backend.call("get", task_id).get("path")
        if not isinstance(rel, str) or not rel:
            return f"the board gave no task file path for {task_id}"
        target = (home / rel).resolve()
        if not target.is_file() or not target.is_relative_to(home.resolve()):
            return f"the board's task file path {rel!r} is not a file in the project"
        if git_out(home, "status", "--porcelain", "--", rel).strip():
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
        git_out(home, "add", "--", rel)
        git_out(home, "commit", "-q", "-m", f"Claim {task_id} for {name}", "--", rel)
    except (adapter.AdapterError, OSError, RuntimeError) as err:
        return str(err)
    return None


def check_request(cfg: config.Config, num: str, kind: str, model: str, effort: str) -> str | None:
    """Why launch and resume must not go on with these arguments, or None."""
    if not num.isdigit():
        return f"task number must be digits, got {num!r}"
    if kind not in ("claude", "codex"):
        return "kind must be claude or codex"
    agents = cfg.get("project", "agents")
    if kind not in agents:
        return f"{kind} is not in [project] agents ({', '.join(agents)})"
    allowed = cfg.get("models", "allowed")
    if model not in allowed:
        return f"model {model!r} is not in models.allowed ({', '.join(allowed)})"
    if not effort:
        return "an explicit effort is required; never rely on the tool's default"
    return None


def task_title(task: dict | None) -> str:
    title = (task or {}).get("title")
    return title.strip() if isinstance(title, str) else ""


def launched(
    cfg: config.Config,
    task_id: str,
    name: str,
    provider: tuple[str, str, str],
    where: tuple[str, str, str, str],
    verb: str,
) -> None:
    """After the contract is accepted: count a Codex start, claim the task, name the watch."""
    kind, model, effort = provider
    branch, wt, handoff, base = where
    worker_slots.note(cfg, branch, name, kind)
    telemetry.start_counts(cfg, task_id)
    if kind == "codex":
        record_codex_start(cfg)
    print(f"{verb} {name} ({kind} {model} {effort}) on {branch} in {wt}")
    record = f"Launched {name}: provider {kind}, model {model}, effort {effort}."
    problem = claim(cfg, task_id, name, base, record)
    if problem is None:
        print(
            f"claimed {task_id} {f'in {cfg.workflow}' if cfg.linked else f'on {base}'} for @{name}"
        )
    else:
        print(f"ravdo: worker: could not claim {task_id}: {problem}", file=sys.stderr)
        by_hand = f"claim and commit it in {cfg.workflow}" if cfg.linked else f"claim on {base}"
        print(f'{by_hand}: {cfg.cli} backlog task edit {task_id} -s "In Progress" -a @{name}')
    print(f"watch: {cfg.cli} worker watch {name} {wt} {handoff}")


def launch(cfg: config.Config, args: list[str]) -> int:
    allow_mismatch = args[:1] == ["--allow-repo-mismatch"]
    if allow_mismatch:
        args = args[1:]
    if len(args) != 7:
        return fail(LAUNCH_USAGE)
    num, slug, kind, model, effort, refs, notes = args
    refusal = check_request(cfg, num, kind, model, effort)
    if refusal:
        return fail(refusal)
    prefix = cfg.prefix
    task_id = f"{prefix}-{num}"
    task = fetch_task(cfg, task_id)
    title = task_title(task)
    if not title:
        return fail(f"task {task_id} not found on the board", 1)
    refusal = open_question_refusal(task_id, task) or worker_linked.problem(cfg)
    if refusal:
        return fail(refusal, 1)
    refusal = codex_cap_refusal(cfg) if kind == "codex" else None
    refusal = refusal or worker_slots.refusal(cfg, kind)
    if refusal:
        return fail(refusal, 1)
    low = prefix.lower()
    branch, label = f"feat/{low}-{num}-{slug}", f"{low}-{num}"
    name = os.environ.get("AGENT_NAME") or f"{low}{num}"
    try:
        sandboxed = sandbox_preflight(cfg, kind, branch)
    except (worker_state.Refused, OSError) as err:
        return fail(str(err), 1)
    settings = worker_state.folder(cfg.root, branch) / worker_state.SETTINGS
    try:
        value, why = launcher.choice(cfg)
        selected = launcher.resolve(cfg)
        if why:
            chooses = "[worker] launcher in ravdo.toml chooses"
            print(f"launcher: {value} ({why}; {chooses})", flush=True)
        # The headless launcher warns by itself, at every turn, and has more to say.
        if kind == "claude" and not sandboxed and selected.name != launcher.HEADLESS:
            print(
                'ravdo: worker: launching without the OS sandbox ([worker] sandbox = "off"): '
                "this worker runs with your permissions",
                file=sys.stderr,
            )
        handoff_path = f"reports/{label}-handoff.md"
        req = {
            "name": name,
            "task": task_id,
            "branch": branch,
            "label": label,
            "kind": kind,
            "model": model,
            "effort": effort,
            "agent_args": agent_args(kind, model, effort)
            + (worker_sandbox.agent_flags(settings) if sandboxed else []),
            "allow_repo_mismatch": allow_mismatch,
            "handoff": handoff_path,
            "permissions": sandbox_files(task_id, task) if sandboxed else permission_files(kind),
            "contract": render_contract(
                cfg,
                task_id,
                branch,
                Path("{worktree}") / handoff_path,
                title,
                refs,
                notes,
                kind,
                sandboxed,
                one_turn(selected),
            ),
        }
        if sandboxed:
            req["prepare"] = worker_sandbox.prepare_command(task_id, branch)
        elif unpack := unpack_command(cfg):
            req["prepare"] = unpack
        worker_slots.note_launch(cfg, branch, name, kind)
        result = selected.call("launch", payload=req)
        if sandboxed and not settings.is_file():
            raise RuntimeError(
                f"launcher {selected.name} did not run the request's `prepare` command, so "
                f"{name} has no sandbox settings; stop it. A launcher must run it before the "
                "agent starts (.ravdo/docs/process/worker-launchers.md)"
            )
        wt, handoff, base = (result[k] for k in ("worktree", "handoff", "base"))
    except (adapter.AdapterError, OSError, RuntimeError) as err:
        rc = fail(str(err), 1)
        if "worker resume" in str(err):
            again = shlex.join([num, kind, model, effort, refs, notes])
            print(f"resume with: {cfg.cli} worker resume {again}", file=sys.stderr)
        return rc
    provider, where = (kind, model, effort), (branch, wt, handoff, base)
    launched(cfg, task_id, name, provider, where, "launched")
    return 0


def unpack_command(cfg: config.Config) -> list[str] | None:
    """What the launcher runs for a worker without ravdo's sandbox: a pinned framework is unpacked
    before the agent reads `.ravdo/`. None for a committed one."""
    if not pinned.is_pinned(cfg.root):
        return None
    return [sys.executable, str(FRAMEWORK / "ravdo"), "worker", "prepare"]


def sandbox_preflight(cfg: config.Config, kind: str, branch: str) -> bool:
    """True for a sandboxed launch; refuses one that cannot be, before anything is created."""
    if kind != "claude":
        return False
    if not worker_sandbox.enabled(cfg, kind):
        return False
    reason = worker_sandbox.unavailable()
    if reason:
        raise worker_state.Refused(f"{reason}. {worker_sandbox.OPT_OUT}")
    worker_sandbox.check_workflow(cfg)
    worker_sandbox.extra_writes(cfg)
    worker_sandbox.clear_stale(cfg, branch)
    outside = worker_sandbox.leaks_in_user_settings()
    if outside:
        print(
            "ravdo: worker: your own Claude Code settings run these outside the sandbox "
            f"(sandbox.excludedCommands): {', '.join(outside)}",
            file=sys.stderr,
        )
    return True


def is_codex_worktree(wt: Path) -> bool:
    """A Codex worker cannot commit, so its finished work stays uncommitted (RV-340)."""
    return (wt / CODEX_PERMISSIONS).is_file()


def dirty_entries(porcelain: str) -> list[str]:
    """`git status --porcelain` lines, without the placeholder Codex's sandbox leaves."""
    return [line for line in porcelain.splitlines() if line != "?? .aws"]


def git_out(wt: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(wt), *args], capture_output=True, text=True, check=False, timeout=10
    )
    if done.returncode:
        raise RuntimeError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def last_line(path: Path) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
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
    """One line per event worth acting on. 0 when ready or done, 1 when the agent is gone.

    Ready: agent not working, the handoff's last line is HANDOFF COMPLETE, more than `min_commits`
    commits on the branch, a clean worktree and (if given) `must` in the handoff. Codex's sandbox
    leaves an empty read-only `.aws` placeholder; an untracked `.aws` is not dirt. Each line is
    also routed to the selected notifier (docs/process/worker-notifiers.md); that never changes
    the outcome.

    A Codex worker cannot commit: with the same finished handoff and a dirty worktree it is done,
    awaiting the coordinator's commit, whatever the commit count.
    """
    selected, sink = monitor.resolve(cfg, wt), notifier.resolve(cfg)
    base = base or config.worker_base(cfg, wt)
    min_commits = int(min_commits)
    idle = 0
    blocked = dirty_said = False
    time.sleep(delay)
    while True:
        worker_state.guard(cfg.root)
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
        dirt = dirty_entries(git_out(wt, "status", "--porcelain", worker_state.IGNORE))
        done_line = last_line(handoff) == "HANDOFF COMPLETE"
        has_phrase = not must or must in (
            handoff.read_text(encoding="utf-8", errors="replace") if handoff.is_file() else ""
        )
        finished = status != "working" and done_line and has_phrase
        if finished and dirt and is_codex_worktree(wt):
            emit(sink, "dirty", agent, f"DONE, awaiting your commit: {' '.join(dirt[:3])}")
            return 0
        if finished and commits > min_commits:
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
            hint = f" ({result['hint']})" if result.get("hint") else ""
            emit(sink, "gone", agent, f"agent gone{hint}")
            return 1
        time.sleep(interval)


def main(cfg: config.Config, args: list[str]) -> int:
    try:
        worker_state.guard(cfg.root)
    except worker_state.Refused as err:
        return fail(str(err), 1)
    worker_traces.warn(cfg.root)
    if args[:2] == ["notifier", "conformance"]:
        from . import notifier_conformance

        return notifier_conformance.main(cfg, args[2:])
    if args[:2] == ["monitor", "conformance"]:
        from . import monitor_conformance

        return monitor_conformance.main(cfg, args[2:])
    if args[:1] == ["conformance"]:
        from . import launcher_conformance

        return launcher_conformance.main(cfg, args[1:])
    modules.load_all()  # `finish` lands other versions of these files, and `watch` runs for hours
    if args[:1] == ["finish"]:
        from . import worker_finish

        return worker_finish.main(cfg, args[1:])
    if args[:1] == ["close"]:
        from . import worker_finish

        return worker_finish.main(cfg, args[1:], "close")
    if args[:1] == ["commit"]:
        from . import worker_finish

        return worker_finish.main(cfg, args[1:], "commit")
    if args[:1] == ["refresh"]:
        from . import worker_refresh

        return worker_refresh.main(cfg, args[1:])
    if args[:1] == ["prepare"]:
        return worker_sandbox.main(cfg, args[1:])
    if args[:1] == ["launch"]:
        return launch(cfg, args[1:])
    if args[:1] and args[0] in ("resume", "read", "send"):
        from . import worker_resume

        return worker_resume.main(cfg, args[0], args[1:])
    if args[:1] == ["approve"]:
        return approvals.main(cfg, args[1:])
    if args[:1] == ["watch"] and 4 <= len(args) <= 6:
        try:
            notifier.resolve(cfg)  # Fail a missing selection before probing Git or waiting.
            monitor.resolve(cfg, Path(args[2]))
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
            worker_state.Refused,
            RuntimeError,
            OSError,
            ValueError,
            subprocess.SubprocessError,
        ) as err:
            return fail(str(err), 1)
    return fail(USAGE)
