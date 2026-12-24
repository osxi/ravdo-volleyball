"""The OS sandbox of a Claude worker (RV-343): the preflight, the settings file and the flags.

Claude Code runs the worker's shell commands under bubblewrap; its file tools run outside, so the
permission rules here cover the same paths. The settings file lies outside every path the worker
can write and the worktree's own settings are not loaded, so nothing in the worktree weakens it.
`deny` beats `allow` in both layers. docs/process/worker-sandbox.md says what was tested.

A launcher runs `ravdo worker prepare` between creating the worktree and starting the agent: only
then are its path and git directory known. The settings file is written last, and Claude Code does
not start without it, so a launcher that skips the step starts nothing.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import config, cpu_share, install, pinned, worker_state, worker_traces
from .worker_state import Refused, git

FRAMEWORK = Path(__file__).resolve().parents[2]
SETUP_SECONDS = 900
PREPARE_SECONDS = SETUP_SECONDS + 60
LEFT_BEHIND_SECONDS = 600
INSTALL = "install them, e.g. `sudo apt install bubblewrap socat`"
OPT_OUT = (
    'To run workers without it on purpose, set `sandbox = "off"` under [worker] in ravdo.toml '
    "(.ravdo/docs/process/worker-sandbox.md)"
)
# Never hidden from the shell: the agent itself signs in with these.
PROVIDER_AUTH = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN"}
TOKENS = (
    "AWS_ACCESS_KEY_ID",
    "AWS_SECRET_ACCESS_KEY",
    "AWS_SESSION_TOKEN",
    "CARGO_REGISTRY_TOKEN",
    "CLAUDE_CODE_MESSAGING_TOKEN",
    "GH_ENTERPRISE_TOKEN",
    "GH_TOKEN",
    "GITHUB_TOKEN",
    "GITLAB_TOKEN",
    "HF_TOKEN",
    "NODE_AUTH_TOKEN",
    "NPM_TOKEN",
    "OPENAI_API_KEY",
    "PYPI_TOKEN",
    "SSH_AUTH_SOCK",
    "TWINE_PASSWORD",
    "UV_PUBLISH_TOKEN",
)
TOKEN_NAME = re.compile(r"TOKEN|SECRET|PASSW|CREDENTIAL|API_?KEY|ACCESS_?KEY|PRIVATE_?KEY", re.I)
PATTERN = re.compile(r"[*?\[\]{}()!\\\n]")  # what a rule or a sandbox path reads as a pattern
CREDENTIALS = (  # under the home folder; only those that exist can be denied
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".kube",
    ".docker",
    ".codex",
    ".password-store",
    ".netrc",
    ".npmrc",
    ".yarnrc.yml",
    ".pypirc",
    ".git-credentials",
    ".gem/credentials",
    ".cargo/credentials",
    ".cargo/credentials.toml",
    ".terraform.d",
    ".config/anthropic",
    ".config/gcloud",
    ".config/gh",
    ".config/glab-cli",
    ".config/git/credentials",
    ".config/op",
    ".config/rclone",
    ".local/share/keyrings",
    ".claude.json",  # it can hold API keys, and the backups are copies of it
    ".claude/.credentials.json",
    ".claude/backups",
    ".okta",
    ".vault-token",
    ".terraformrc",
)
# All that is shown again of ~/.claude: Claude Code hides more there than is listed above, and what
# is shown again beats what it hides.
CLAUDE_SHOWN = ("CLAUDE.md", "plugins", "session-env", "shell-snapshots", "skills")
# At the top of the shared git directory, and there to stay. A denied path that goes away while the
# worker runs comes back as an empty placeholder, so MERGE_HEAD and other passing files, and other
# workers' folders, are not listed (Claude Code itself keeps worktrees/ closed but for our own).
GIT_HELD = (
    "FETCH_HEAD",
    "HEAD",
    "ORIG_HEAD",
    "branches",
    "commondir",
    "config",
    "config.worktree",
    "hooks",
    "index",
    "info",
    "logs",
    "modules",
    "packed-refs",
    "refs",
)
CONTRACT = (
    " You run in an OS sandbox with no network after setup; do not try to install or download. "
    "Your CLAUDE.md is not loaded by itself: read it after AGENTS.md. HEAD is detached on "
    "purpose: commit on it, and never create, switch or move a branch or tag; the coordinator "
    "moves your branch. Stage by path (`git add <files>`), never `git add -A` or `.`: git status "
    "lists sandbox placeholders such as .bashrc and .mcp.json that are not yours. "
    "You cannot write .claude/, .mcp.json or git's config and hooks; if the task needs that, say "
    "so in the handoff. Run plain commands: one with a shell variable, such as a trailing "
    '`; echo "exit=$?"`, can be refused although the command is allowed. '
    "Any other refused command is the boundary: do not look for a way around it."
)


def mode(cfg: config.Config) -> str:
    value = cfg.get("worker", "sandbox", default="on")
    if value not in ("on", "off"):  # never guess: a typo must not turn the boundary off
        raise Refused(f'worker.sandbox in ravdo.toml must be "on" or "off", got {value!r}')
    return value


def enabled(cfg: config.Config, kind: str) -> bool:
    """Codex brings its own sandbox; this one is for Claude workers."""
    return kind == "claude" and mode(cfg) == "on"


def unavailable() -> str | None:
    """Why the sandbox cannot run here, from a real bubblewrap run; None when it can."""
    if sys.platform != "linux":
        return f"the worker sandbox is tested on Linux only (this is {sys.platform})"
    missing = [tool for tool in ("bwrap", "socat") if not shutil.which(tool)]
    if missing:
        return f"the worker sandbox needs {' and '.join(missing)}: {INSTALL}"
    with tempfile.TemporaryDirectory(prefix="ravdo-probe-") as tmp:
        argv = ["bwrap", "--unshare-user", "--unshare-pid", "--unshare-net", "--ro-bind", "/", "/"]
        argv += ["--dev", "/dev", "--proc", "/proc", "--", "/bin/sh", "-c"]
        argv += ['if touch "$1/x" 2>/dev/null; then echo writable; else echo held; fi', "sh", tmp]
        try:
            done = subprocess.run(argv, capture_output=True, text=True, check=False, timeout=20)
        except (OSError, subprocess.SubprocessError) as err:
            return f"bubblewrap does not run: {err}"
    if done.returncode:
        why = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]
        return f"bubblewrap does not run ({why}); the system may forbid a user namespace"
    if done.stdout.strip() != "held":
        return "bubblewrap ran, but a read-only folder stayed writable"
    return None


def extra_writes(cfg: config.Config) -> list[Path]:
    """`worker.sandbox_write`: caches a project's tools need, checked against what is guarded."""
    listed = cfg.get("worker", "sandbox_write", default=[])
    if not isinstance(listed, list) or not all(isinstance(p, str) and p for p in listed):
        raise Refused("worker.sandbox_write in ravdo.toml must be a list of paths")
    home, main = Path.home().resolve(), worker_state.main_checkout(cfg.root).resolve()
    guarded = [main, home / ".claude", *(home / name for name in CREDENTIALS)]
    guarded += workflow_folder(cfg)
    out = []
    for text in listed:
        path = Path(text).expanduser()
        if not path.is_absolute():
            raise Refused(f"worker.sandbox_write: {text!r} must be absolute or start with ~/")
        path = path.resolve()
        for keep in guarded:
            if path == keep or path in keep.parents or keep in path.parents:
                raise Refused(f"worker.sandbox_write: {text!r} would open {keep}")
        out.append(path)
    return out


def workflow_folder(cfg: config.Config) -> list[Path]:
    """The separate workflow folder, which a worker reads and never writes; empty without one."""
    return [cfg.workflow.resolve()] if cfg.linked else []


def check_workflow(cfg: config.Config, *inside: Path) -> None:
    """Refuse a workflow folder that cannot be held on its own: holding one that has the worktree or
    home in it would close those too."""
    for flow in workflow_folder(cfg):
        if PATTERN.search(str(flow)):
            raise Refused(
                f"the workflow folder {flow} has a character that a permission rule reads as a "
                "pattern; rename it"
            )
        for path in (worker_state.main_checkout(cfg.root), Path.home(), *inside):
            if path.resolve().is_relative_to(flow):
                raise Refused(
                    f"the workflow folder {flow} holds {path}; it must be a folder of its own, or "
                    "the sandbox would close both"
                )


def agent_flags(settings: Path) -> list[str]:
    """The Claude Code flags of a sandboxed worker.

    `--setting-sources user` leaves out the worktree's settings and hooks, and
    `--strict-mcp-config` its MCP servers: both would run outside the sandbox.
    """
    return [
        "--permission-mode",
        "dontAsk",
        "--setting-sources",
        "user",
        "--strict-mcp-config",
        "--settings",
        str(settings),
    ]


def started_with(argv: list[str], settings: Path) -> bool:
    """True when a running agent's command line has every sandbox flag with its value."""
    flags = agent_flags(settings)
    pairs = [flags[0:2], flags[2:4], flags[5:7]]
    found = [argv[n : n + 2] for n in range(len(argv))]
    return (
        all(found.count(pair) == 1 and argv.count(pair[0]) == 1 for pair in pairs)
        and flags[4] in argv
        and not any("dangerously" in arg for arg in argv)
    )


def leaks_in_user_settings() -> list[str]:
    """The user's own excluded commands: they still load, and run outside the sandbox."""
    try:
        text = (Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8")
        listed = json.loads(text)["sandbox"]["excludedCommands"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [str(item) for item in listed] if isinstance(listed, list) else []


def prepare_command(task: str, branch: str) -> list[str]:
    """What the launcher runs in the project root, with the worktree path appended."""
    return [sys.executable, str(FRAMEWORK / "ravdo"), "worker", "prepare", task, branch]


def rule(tool: str, path: Path) -> list[str]:
    """Permission rules for `path` and what is in it; `//` starts an absolute path."""
    return [f"{tool}(/{path})", *([f"{tool}(/{path}/**)"] if path.is_dir() else [])]


def hidden_tokens(env) -> list[str]:
    names = {name for name in env if TOKEN_NAME.search(name)} | set(TOKENS)
    return sorted(names - PROVIDER_AUTH)


def hidden_files() -> list[Path]:
    """The credentials that exist, and copies of ~/.claude.json that a stopped write left behind.

    A copy still being written goes away, and a denied path that does comes back as a placeholder.
    """
    home = Path.home()
    out = [home / name for name in CREDENTIALS if (home / name).exists()]
    for path in sorted(home.glob(".claude.json.*")):
        with contextlib.suppress(FileNotFoundError):
            if time.time() - path.stat().st_mtime > LEFT_BEHIND_SECONDS:
                out.append(path)
    return out


def shown_in_home(opened: list[Path]) -> list[Path]:
    """What stays readable when the home folder as a whole is hidden from the shell.

    A mask on one file ends when the host replaces the file; a hidden folder stays hidden, with
    whatever is put in it later. So each folder above a credential is hidden and only its other
    entries are shown again. The folders above `opened`, which the worker writes, are taken apart
    too: showing one of them read-only could cover the writable mount in it.
    """
    home = Path.home().resolve()
    secrets = {home / name for name in CREDENTIALS}
    secrets |= {path.resolve() for path in secrets}  # a link into a dotfiles folder
    apart = {up for path in (*secrets, *opened) for up in path.parents if up.is_relative_to(home)}
    out = []
    for folder in sorted(apart):
        with contextlib.suppress(OSError):  # not there, or not readable for the worker either
            for path in sorted(folder.iterdir()):
                target = path.resolve()
                near = {path, target}
                if near & (secrets | apart | set(opened)) or not (path.is_dir() or path.is_file()):
                    continue
                if any(secret in at.parents for at in near for secret in secrets):
                    continue
                if path.name.startswith(".claude.json") or PATTERN.search(str(path)):
                    continue
                if folder == home / ".claude" and path.name not in CLAUDE_SHOWN:
                    continue
                out.append(path)
    return out


def git_denies(common: Path, own: Path) -> list[Path]:
    """What the worker must not write in the shared git directory, which is open by default.

    Only names that exist can be denied: for any other the sandbox leaves a placeholder. So
    `packed-refs` and `objects/info`, which git reads and which may be missing, are made first, as
    `commondir` was (worker_state.hold_commondir).
    """
    packed = common / "packed-refs"
    if not packed.exists():
        packed.write_text("# pack-refs with: peeled fully-peeled sorted \n", encoding="utf-8")
    (common / "objects" / "info").mkdir(exist_ok=True)
    held = [*(common / name for name in GIT_HELD), common / "objects" / "info"]
    held += [own / "commondir", own / "gitdir", own / "config.worktree"]
    return [path for path in held if path.exists()]


def settings(cfg: config.Config, wt: Path, state: Path, tmp: Path) -> dict:
    """The settings file. Every denied path exists when this returns."""
    code, text = git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir", "--git-dir")
    if code:
        raise Refused(f"cannot read the git directory of {wt}: {text}")
    common, own = (Path(line).resolve() for line in text.splitlines())
    if common == own:
        raise Refused(f"{wt} is not a linked worktree")
    (wt / ".claude").mkdir(exist_ok=True)
    check_workflow(cfg, wt)
    flow = workflow_folder(cfg)
    writes = extra_writes(cfg)
    if cpu_share.fcntl is not None and os.environ.get(cpu_share.DIR_ENV) != "off":
        writes.append(cpu_share.directory())
    for path in writes:  # a missing folder would stay read-only
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    reads = hidden_files()
    held = [*git_denies(common, own), wt / ".git", wt / ".claude", state, *flow]
    odd = [str(p) for p in (wt, *held, *reads, *writes) if PATTERN.search(str(p))]
    if odd:
        raise Refused(f"{odd[0]} has a character that a permission rule reads as a pattern")
    shipped = json.loads((FRAMEWORK / "worker" / "claude-settings.json").read_text("utf-8"))
    deny = [
        *shipped["permissions"]["deny"],
        *(f"Bash({cli} changelog:*)" for cli in (".ravdo/ravdo", "./.ravdo/ravdo")),
        "WebFetch",
        "WebSearch",
        f"Edit(/{wt}/.mcp.json)",
        *(r for path in held for r in rule("Edit", path)),
        *(r for path in reads for r in rule("Read", path)),
    ]
    # The link may be in the coordinator's environment only, which a Herdr pane does not get.
    link = {config.LINK_ENV: str(flow[0])} if flow else {}
    if pinned.is_pinned(cfg.root) and os.environ.get(pinned.entry.CACHE_ENV):  # for a new pin
        link[pinned.entry.CACHE_ENV] = os.environ[pinned.entry.CACHE_ENV]
    return {
        # uv asks its index again once a cached answer is ten minutes old, and there is no network.
        "env": {"TMPDIR": str(tmp), "UV_OFFLINE": "1", **link},
        "permissions": {
            "defaultMode": "dontAsk",
            "allow": ["Read", "Glob", "Grep", f"Edit(/{wt}/**)"],
            "deny": deny,
        },
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
            "filesystem": {
                "allowWrite": [str(p) for p in writes],
                "denyWrite": [str(p) for p in held],
                "denyRead": [str(Path.home().resolve()), *(str(p) for p in reads)],
                "allowRead": [
                    str(p)
                    for p in dict.fromkeys([*shown_in_home([wt, common, tmp, *writes]), *flow])
                ],
            },
            "network": {"allowedDomains": [], "deniedDomains": ["*"], "strictAllowlist": True},
            "credentials": {
                "envVars": [{"name": n, "mode": "deny"} for n in hidden_tokens(os.environ)]
            },
        },
    }


def project_in(cfg: config.Config, wt: Path) -> Path:
    """The project in a worktree of its repository, which may hold it in a subfolder."""
    _, prefix = git(cfg.root, "rev-parse", "--show-prefix")
    return wt / prefix


def unpack(cfg: config.Config, wt: Path) -> None:
    """Put a pinned framework (pinned.py) in the new worktree while there is a network."""
    try:
        pinned.unpack_for_worker(cfg.root, project_in(cfg, wt))
    except install.Refused as err:
        raise Refused(str(err)) from None


def run_setup(cfg: config.Config, wt: Path) -> None:
    """`[commands].setup` in the worktree, online and unsandboxed: it runs the base branch's code.

    A failure is said, not fatal: the worker can still work, and the human can run it there.
    """
    if not cfg.get("commands", "setup"):
        return
    project = project_in(cfg, wt)
    env = {**os.environ, "RAVDO_ROOT": str(project)}
    env.pop("RAVDO_CONFIG", None)
    argv = [sys.executable, str(FRAMEWORK / "ravdo"), "setup"]
    try:
        done = subprocess.run(
            argv, cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, check=False, timeout=SETUP_SECONDS,
        )  # fmt: skip
        why = "" if not done.returncode else f"exit {done.returncode}: {done.stdout.strip()[-300:]}"
    except (OSError, subprocess.SubprocessError) as err:
        why = str(err)
    if why:
        print(
            f"ravdo: worker: setup failed in {project} ({why}); the worker is offline and may miss "
            "tools. Run `.ravdo/ravdo setup` there yourself",
            file=sys.stderr,
        )


def prepare(cfg: config.Config, args: list[str]) -> None:
    """`worker prepare <task> <branch> <worktree>`: setup, detach, record, then the settings."""
    task, branch, wt = args[0], args[1], Path(args[2]).resolve()
    code, ref = git(wt, "symbolic-ref", "-q", "HEAD")
    if code or ref != f"refs/heads/{branch}":
        raise Refused(f"{wt} is not a new worktree on {branch}")
    unpack(cfg, wt)  # first: setup may run a script from .ravdo/presets/
    run_setup(cfg, wt)
    code, tip = git(wt, "rev-parse", "HEAD")
    code, text = git(wt, "checkout", "-q", "--detach") if not code else (code, tip)
    if code:
        raise Refused(f"cannot detach HEAD in {wt}: {text}")
    state = worker_state.folder(cfg.root, branch)
    tmp = Path(tempfile.mkdtemp(prefix=f"ravdo-{task.lower()}-")).resolve()
    record = {"task": task, "branch": branch, "worktree": str(wt), "tip": tip, "tmp": str(tmp)}
    worker_state.register(cfg.root, record)
    worker_traces.record_tags(cfg.root, branch)
    text = json.dumps(settings(cfg, wt, state.resolve(), tmp), indent=2) + "\n"
    (state / worker_state.SETTINGS).write_text(text, encoding="utf-8")


def clear_stale(cfg: config.Config, branch: str) -> None:
    """Drop what an earlier launch on this branch name left, unless its worktree still exists."""
    for record in worker_state.records(cfg.root):
        if record["branch"] == branch:
            if Path(record["worktree"]).exists():
                raise Refused(f"a worker on {branch} still has its worktree {record['worktree']}")
            worker_state.forget(cfg.root, record)
    shutil.rmtree(worker_state.folder(cfg.root, branch), ignore_errors=True)


def main(cfg: config.Config, args: list[str]) -> int:
    if len(args) not in (1, 3):
        print("usage: ravdo worker prepare [<ID> <branch>] <worktree>", file=sys.stderr)
        return 2
    try:
        if len(args) == 1:  # a worker without this sandbox, in a project with a pinned framework
            unpack(cfg, Path(args[0]).resolve())
        else:
            prepare(cfg, args)
    except (Refused, OSError, ValueError, KeyError) as err:
        print(f"ravdo: worker prepare: {err}", file=sys.stderr)
        return 1
    return 0
