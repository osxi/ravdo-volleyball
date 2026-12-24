"""ravdo.toml: loading, defaults and project-root discovery."""

import copy
import datetime
import json
import os
import subprocess
from pathlib import Path

CONFIG_NAME = "ravdo.toml"

DEFAULTS: dict = {
    "ravdo": {"mode": "installed", "protocol": 1},  # mode "self" for the ravdo repo itself
    "project": {
        "name": "",
        "prefix": "AB",
        "kind": "app",  # game | app | cli | library
        "stack": "generic",
        "agents": ["claude", "codex"],  # which agents the project is set up for
        "spelling": "off",  # "en-US" turns the British-spelling lint on
        # Optional "changelog": the file .gitattributes merges with union (gitattributes.py)
        # and whose headings `check` guards (changelog_check.py).
    },
    "commands": {
        "format": "",
        "lint": "",
        "test": "",
        "test_full": "",
        "run": "",
        "format_check": "",  # fails on unformatted files; `check` runs it before `test`
        "shot": "",
        "smoke": "",
        "override": {},  # <cmd> = "<path to an executable>" replaces that command (ADR-0005)
    },
    "plugins": {"dir": ".ravdo-plugins"},  # where project plugins (ravdo-<cmd>) live
    "records": {"store": "markdown-files"},  # ravdo-records-<name> or executable path
    "check": {
        "jobs": ["lint", "test"],
        "timeout": 900,
        "extra": {},
        "runner": "shell",  # bundled, in process; or ravdo-check-<name> / a path (ADR-0007)
        # [check.time_budget] fast (seconds), hard, exceptions; empty means off (time_budgets.py).
        "time_budget": {},
        # [check.suite_limit] fast, full (seconds for the `test` job); empty means off.
        "suite_limit": {},
        # Optional "changelog_guard": false drops the `changelog` step (check.py).
    },
    "board": {
        # Bundled; another name runs ravdo-board-<name>, or give a path (ADR-0006).
        "backend": "backlog-md",
        "backlog_version": "2.0.5",  # read by the backlog-md backend only
        "lanes": [],
        "roadmap_categories": {"EN": "engineering", "HU": "human check"},
    },
    "gates": {"debt_label": "review-debt", "threshold": 3},
    "hotspots": {"files": {}},
    "docs_budget": {"entry": 1200, "handoff": 1500, "cir": 1200, "task_description": 1500},
    "spelling": {
        "scan_dirs": ["."],  # git files under these paths; records and backlog are exempt
        "words": {},  # British word = American word, added to the bundled list (spelling.py)
        "exclude": [],  # path globs the lint skips
    },
    "privacy": {"skip_prefixes": [], "allow_emails": []},
    "models": {
        "allowed": ["opus", "sonnet", "haiku"],
        "ask_first": ["xhigh", "max"],
        "tiers": {"cheap": "haiku", "standard": "sonnet", "strong": "opus"},
    },
    "policy": {
        "base_branch": "",  # empty: detect the repository's default branch
        "push_after_integrate": False,
        "approval_table": True,
        "max_workers": 3,
        "max_codex": 1,
        # Capacity-error "continue" re-prompts, 10 minutes apart, before reporting.
        "codex_retry_cap": 6,
        "codex_starts_per_hour": 2,  # launch refuses a Codex start over this; 0 disables the cap
        "wait_on_limits": True,
    },
    "licensing": {
        "mode": "open",  # open | closed: how the project itself ships (docs/process/licensing.md)
        "allowlist": ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"],
        "check": False,  # true adds the licensing step to `ravdo check`
        "registry": "licenses/registry.toml",
        "credits": "CREDITS.md",
        "third_party": ["third_party/"],  # path prefixes whose files must be registered
    },
    "telemetry": {
        "share": "ask",
        "base_branch": "",  # empty: [policy] base_branch, else the detected default branch
        "subsystems": {},  # name -> list of repo path prefixes
        # Optional: branch_regex (named group n), merge_subject / done_subject ({id} placeholder),
        # fix_subject (a post-merge fix commit that also names the task).
    },
}


def default_branch(root: Path) -> str:
    """Use origin's local HEAD metadata, conventional branches, then the primary HEAD.

    No network access is needed. The primary branch also works before the first commit.
    Init records the result so later launches from feature branches keep the same base.
    """

    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
        )
        return done.stdout.strip() if done.returncode == 0 else ""

    remote = git("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if remote.startswith("refs/remotes/origin/"):
        return remote.removeprefix("refs/remotes/origin/")
    for branch in ("main", "master"):
        if git("rev-parse", "--verify", f"refs/heads/{branch}"):
            return branch
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    current = (
        git(f"--git-dir={common}", "symbolic-ref", "--quiet", "--short", "HEAD") if common else ""
    )
    if current:
        return current
    raise RuntimeError("cannot detect the default branch; set [policy].base_branch in ravdo.toml")


def worker_base(cfg: "Config", root: Path | None = None) -> str:
    return cfg.get("policy", "base_branch") or default_branch(root or cfg.root)


def merge(base: dict, over: dict) -> dict:
    """`over` laid on a copy of `base`, tables merged key by key."""
    out = copy.deepcopy(base)
    for key, value in over.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


class Config:
    """The resolved settings and the project's two folders (ADR-0009): `root` is the code checkout,
    `workflow` holds ravdo.toml, the board, records, telemetry and project plugins. They are the
    same folder unless the project is linked to a separate workflow repository."""

    def __init__(self, root: Path, data: dict, workflow: Path | None = None):
        self.root = root
        self.workflow = workflow or root
        self.data = data

    @property
    def linked(self) -> bool:
        return self.workflow != self.root

    def having(self, over: dict) -> "Config":
        """A copy for the same two folders with `over` laid on the settings."""
        return Config(self.root, merge(self.data, over), self.workflow)

    def get(self, *path, default=None):
        node = self.data
        for key in path:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    @property
    def prefix(self) -> str:
        return self.get("project", "prefix").upper()

    @property
    def is_self(self) -> bool:
        return self.get("ravdo", "mode") == "self"

    @property
    def cli(self) -> str:
        return ".ravdo/ravdo"


Project = Path | Config  # what the store callers take; config.of() gives the Config


def _jsonable(value):
    if isinstance(value, (datetime.date, datetime.time)):
        return value.isoformat()
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def to_json(cfg: Config) -> str:
    """The resolved config as JSON: sorted keys, TOML dates as ISO text, nothing generated."""
    return json.dumps(cfg.data, sort_keys=True, indent=2, default=_jsonable) + "\n"


def find_root(start: Path | None = None) -> Path | None:
    """The nearest directory at or above `start` holding ravdo.toml ($RAVDO_ROOT wins)."""
    if os.environ.get("RAVDO_ROOT"):
        return Path(os.environ["RAVDO_ROOT"]).resolve()
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / CONFIG_NAME).is_file():
            return candidate
    return None


def load(root: Path, workflow: Path | None = None) -> Config:
    """The settings in `workflow` (default `root`). Never looks for a link: locate() does."""
    path = (workflow or root) / CONFIG_NAME
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found (is ravdo installed here?)")
    import tomllib  # here: bundled plugins get their config as JSON and start faster without it

    with path.open("rb") as fh:
        return Config(root, merge(DEFAULTS, tomllib.load(fh)), workflow)


def of(project: Project) -> Config:
    """A Config as it is; a folder's own settings, or the defaults when it has no ravdo.toml.

    A folder stands for both roots, so code that has a Config passes it on, not its root.
    """
    if isinstance(project, Config):
        return project
    has_config = (project / CONFIG_NAME).is_file()
    return load(project) if has_config else Config(project, DEFAULTS)


# --- the link to a separate workflow repository (ADR-0009 point 3) ---

LINK_KEY, LINK_ENV = "ravdo.workflow", "RAVDO_WORKFLOW"
SET_LINK = f"`git config {LINK_KEY} <absolute path>` (in CI, set {LINK_ENV})"


class LinkError(Exception):
    """The project is linked to a workflow folder that cannot be used."""


def workflow_link(where: Path) -> Path | None:
    """The workflow folder the project at `where` is linked to, or None without a link.

    $RAVDO_WORKFLOW wins over `ravdo.workflow` in the repository's local git config, which every
    worktree shares. A global git setting is not read: it would link every project.
    """
    value, source = os.environ.get(LINK_ENV, ""), LINK_ENV
    if not value:
        source = f"git config {LINK_KEY}"
        try:
            done = subprocess.run(
                ["git", "-C", str(where), "config", "--local", "--get", LINK_KEY],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:  # no git, so no link
            return None
        if done.returncode:  # not set, or not a repository
            return None
        value = done.stdout.removesuffix("\n")
    path = os.path.expanduser(value)  # os.path: these answer for any text, pathlib's may raise
    if not value:
        problem = "is empty"
    elif not os.path.isabs(path):  # it would mean another folder in each worktree
        problem = "is not an absolute path"
    elif not os.path.exists(path):
        problem = "does not exist"
    elif not os.path.isdir(path):
        problem = "is not a folder"
    elif not os.path.isfile(os.path.join(path, CONFIG_NAME)):
        problem = f"has no {CONFIG_NAME}"
    else:
        return Path(path).resolve()
    raise LinkError(
        f"the workflow folder {value!r} ({source}) {problem}; clone the project's workflow "
        f"repository and set its path with {SET_LINK}"
    )


def code_root(start: Path) -> Path | None:
    """The nearest folder at or above `start`, in its repository, with an installed ravdo."""
    for candidate in (start, *start.parents):
        if (candidate / ".ravdo" / "ravdo").is_file():
            return candidate
        if (candidate / ".git").exists():
            break
    return None


def _links_to(code: Path, workflow: Path) -> bool:
    try:
        return workflow_link(code) == workflow
    except LinkError:
        return False


def locate(start: Path | None = None) -> tuple[Path, Path] | None:
    """(code root, workflow root) of the project at or above `start`, or None outside one.

    A link counts even when the code checkout has a ravdo.toml of its own; one that cannot be used
    raises LinkError. $RAVDO_ROOT names the code root, except in a call from a store adapter, whose
    RAVDO_ROOT is the workflow root: there $RAVDO_CODE_ROOT does.
    """
    if os.environ.get("RAVDO_ROOT"):
        root = Path(os.environ["RAVDO_ROOT"]).resolve()
        code = os.environ.get("RAVDO_CODE_ROOT")
        # Checked, not trusted: a RAVDO_ROOT set on purpose may meet an inherited code root.
        if code and Path(code).resolve() != root and _links_to(Path(code).resolve(), root):
            return Path(code).resolve(), root
        return root, workflow_link(root) or root
    here = (start or Path.cwd()).resolve()
    workflow = workflow_link(here)
    root = code_root(here) if workflow else find_root(here)
    return (root, workflow or root) if root else None


def from_protocol(data: dict) -> Config:
    """The Config of a store adapter's executable, from the environment ravdo gives it."""
    root = Path(os.environ["RAVDO_ROOT"])
    return Config(Path(os.environ.get("RAVDO_CODE_ROOT") or root), data, root)
