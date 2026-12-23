"""`ravdo worker finish <ID>`: the mechanical half of integration (docs/process/integration.md).

Order: merge --no-ff, unmerged-path check, format, check --full, record the check_full outcome,
exit the agent, harvest telemetry (and share it when [telemetry] share = auto), remove the
worktree, close the Herdr workspace, commit the board and records changes, then push only when
policy.push_after_integrate is true. Deleting the merged branch needs --delete-branch. The first
failure stops the command with everything after it untouched. Judgment stays with the coordinator.

`ravdo worker close <ID>` is the close-out half alone, for a worker merged by hand: it refuses an
unmerged branch or a dirty worktree, then exits the agent, harvests, removes the worktree, closes
the workspace and commits the board and records changes.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import config
from .launcher_herdr import herdr

USAGE = (
    "usage: ravdo worker finish <ID> [--delete-branch]   "
    "(run from the main checkout, after the handoff review)\n"
    "usage: ravdo worker close <ID> [--delete-branch]   "
    "(close out a worker whose branch is already merged)"
)
LEFT = (
    "left for you: confirm a user can reach the work from a fresh start (reachability); "
    "commit the CIR from the handoff draft; file follow-ups with criteria and a milestone; "
    "check off the criteria and mark the task Done (then commit those board and records edits)."
)
BOARD_PATHS = ("backlog", "docs/records")  # the only paths the close-out commit may touch


class Stop(Exception):
    pass


def git_run(cwd: Path, *args: str) -> tuple[int, str]:
    done = subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False, timeout=600
    )
    return done.returncode, (done.stdout + done.stderr).strip()


def run_cli(cfg: config.Config, *args: str) -> int:
    """Run one `.ravdo/ravdo` subcommand from the project root, output passing through."""
    return subprocess.run([str(cfg.root / cfg.cli), *args], cwd=cfg.root, check=False).returncode


def find_worker(cfg: config.Config, task: str) -> tuple[str, Path]:
    """The task's branch and linked worktree, from `git worktree list`."""
    code, text = git_run(cfg.root, "worktree", "list", "--porcelain")
    stem = f"refs/heads/feat/{task.lower()}-"
    path = None
    for line in text.splitlines():
        if line.startswith("worktree "):
            path = Path(line[9:])
        elif line.startswith("branch ") and line[7:].startswith(stem) and path != cfg.root:
            return line[7:].removeprefix("refs/heads/"), path
    raise Stop(f"no worktree on a feat/{task.lower()}-* branch (already cleaned up?)")


EXIT_WAIT_SECONDS = 30


def workspace_for(root: Path, wt: Path) -> str | None:
    """The Herdr workspace whose worktree is `wt`; None when Herdr shows none.

    Herdr before 0.9.5 puts the path on `workspace list`; 0.9.5 only on `worktree list`.
    """
    done = herdr("workspace", "list")
    if done.returncode:
        raise Stop(f"herdr workspace list failed: {(done.stderr or done.stdout).strip()}")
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
    for _ in range(EXIT_WAIT_SECONDS):
        got = herdr("agent", "get", name)
        if got.returncode and "agent_not_found" in got.stdout + got.stderr:
            return gone
        time.sleep(1)
    return subprocess.CompletedProcess(
        done.args, 1, "", f"still running {EXIT_WAIT_SECONDS}s after /exit"
    )


def parse_task(cfg: config.Config, task: str) -> tuple[str, str, str]:
    """(upper-case id, number, agent name) for a `<prefix>-N` id."""
    task = task.upper()
    if not task.startswith(f"{cfg.prefix}-") or not task[len(cfg.prefix) + 1 :].isdigit():
        raise Stop(f"{task!r} is not a {cfg.prefix}-N task id")
    num = task[len(cfg.prefix) + 1 :]
    return task, num, os.environ.get("AGENT_NAME") or f"{cfg.prefix.lower()}{num}"


def step(label: str, code: int, detail: str = "") -> None:
    if code:
        raise Stop(f"{label} failed{': ' + detail if detail else ''}")
    print(f"ok: {label}", flush=True)


def close_out(
    cfg: config.Config, task: str, branch: str, wt: Path, name: str, delete_branch: bool
) -> None:
    """Exit the agent, harvest, remove the worktree, close the workspace; branch only on request."""
    done = exit_agent(name)
    step(f"exit agent {name}", done.returncode, (done.stderr or done.stdout).strip())
    step("telemetry harvest", run_cli(cfg, "telemetry", "harvest", task))
    if cfg.get("telemetry", "share") == "auto":
        step("telemetry share", run_cli(cfg, "telemetry", "share"))
    workspace = workspace_for(cfg.root, wt)  # look it up while the worktree still exists
    code, text = git_run(cfg.root, "worktree", "remove", str(wt))
    step("remove worktree", code, text)
    if delete_branch:
        code, text = git_run(cfg.root, "branch", "-d", branch)
        step(f"delete merged branch {branch}", code, text)
    else:
        print(f"kept branch {branch} (pass --delete-branch to delete it)")
    if workspace:
        done = herdr("workspace", "close", workspace, "--group")
        step(f"close workspace {workspace}", done.returncode, (done.stderr or done.stdout).strip())
    else:
        print("note: no Herdr workspace matched the worktree; nothing to close")


def commit_board(cfg: config.Config, task: str) -> None:
    """Commit board and records changes in the main checkout; nothing else is ever staged.

    The commit is limited to BOARD_PATHS (`git commit --only`), so an unrelated edit or an
    already staged file stays out. Whatever remains dirty afterwards is named, not committed.
    """
    paths = [p for p in BOARD_PATHS if (cfg.root / p).exists()]  # git rejects a missing pathspec
    code, text = git_run(cfg.root, "status", "--porcelain", "--", *paths)
    if code:
        raise Stop(f"git status failed: {text}")
    if text:
        step("stage board and records", git_run(cfg.root, "add", "-A", "--", *paths)[0])
        code, text = git_run(
            cfg.root, "commit", "--only", "-m", f"Close out {task}: board and records", "--", *paths
        )
        step("commit board and records", code, text)
    else:
        print("ok: no board or records changes to commit")
    code, rest = git_run(cfg.root, "status", "--porcelain", "--untracked-files=no")
    if rest:
        print(f"left uncommitted outside the board and records:\n{rest}")


def close(cfg: config.Config, task: str, delete_branch: bool = False) -> None:
    task, _num, name = parse_task(cfg, task)
    branch, wt = find_worker(cfg, task)
    code, text = git_run(cfg.root, "merge-base", "--is-ancestor", branch, "HEAD")
    if code:
        raise Stop(f"{branch} is not merged into the main checkout's HEAD; merge it first")
    code, dirt = git_run(wt, "status", "--porcelain")
    if dirt:
        raise Stop(f"the worker worktree is dirty: {dirt.splitlines()[0]}")
    close_out(cfg, task, branch, wt, name, delete_branch)
    commit_board(cfg, task)


def keep_main_task_file(cfg: config.Config, task: str, unmerged: str) -> str:
    """Resolve conflicts confined to task files in main's favor; return the paths still unmerged.

    The coordinator owns task-file edits during a slice (delegation.md); a worker's note there
    is dropped from the merge (it stays on the branch) and the handoff carries the content. A
    branch may carry several tasks, so every conflicted `backlog/tasks/` file is resolved.
    """
    paths = unmerged.splitlines()
    mine = [p for p in paths if p.startswith("backlog/tasks/")]
    if not mine or len(mine) < len(paths):  # another file conflicts: leave the merge open
        return unmerged
    for path in mine:
        step(f"keep main's {path}", git_run(cfg.root, "checkout", "--ours", "--", path)[0])
        step(f"stage {path}", git_run(cfg.root, "add", "--", path)[0])
        print(f"dropped the worker's edits to {path}: workers leave notes in the handoff")
    code, text = git_run(cfg.root, "commit", "--no-edit")
    step("commit the merge", code, text)
    return ""


def finish(cfg: config.Config, task: str, delete_branch: bool = False) -> None:
    task, _num, name = parse_task(cfg, task)
    branch, wt = find_worker(cfg, task)
    code, dirt = git_run(cfg.root, "status", "--porcelain", "--untracked-files=no")
    if dirt:
        raise Stop("the main checkout has uncommitted changes; commit or stash them first")
    code, dirt = git_run(wt, "status", "--porcelain")
    if dirt:
        raise Stop(f"the worker worktree is dirty: {dirt.splitlines()[0]}")

    code, text = git_run(cfg.root, "merge", "--no-ff", "--no-edit", branch)
    unmerged = git_run(cfg.root, "diff", "--name-only", "--diff-filter=U")[1]
    if unmerged:
        unmerged = keep_main_task_file(cfg, task, unmerged)
        code = code if unmerged else 0
    if unmerged:
        raise Stop(
            f"unmerged paths after merging {branch} (resolve in the coordinator):\n{unmerged}"
        )
    step(f"merge --no-ff {branch}", code, text)
    step("format", run_cli(cfg, "format"))
    step("check --full", run_cli(cfg, "check", "--full"))
    step(
        "telemetry outcome check_full",
        run_cli(cfg, "telemetry", "outcome", task, "check_full", "true"),
    )
    close_out(cfg, task, branch, wt, name, delete_branch)
    commit_board(cfg, task)
    if cfg.get("policy", "push_after_integrate") is True:
        code, text = git_run(cfg.root, "push")
        step("push (policy.push_after_integrate)", code, text)
    else:
        print("not pushing: policy.push_after_integrate is not true")
    print(LEFT)


def main(cfg: config.Config, args: list[str], mode: str = "finish") -> int:
    delete = "--delete-branch" in args
    ids = [a for a in args if a != "--delete-branch"]
    if len(ids) != 1:
        print(f"ravdo: worker: {USAGE}", file=sys.stderr)
        return 2
    try:
        if mode == "close":
            close(cfg, ids[0], delete)
        else:
            finish(cfg, ids[0], delete)
    except (Stop, OSError, subprocess.SubprocessError, RuntimeError, KeyError, ValueError) as err:
        print(f"ravdo: worker {mode}: {err}; nothing after this step ran", file=sys.stderr)
        return 1
    return 0
