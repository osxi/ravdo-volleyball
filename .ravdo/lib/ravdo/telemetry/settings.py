"""Project-specific telemetry constants, all derived from ravdo.toml."""

import re
import subprocess
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from .. import board_backend, worker_state
from ..config import Config, worker_base

SAFE_LABEL = re.compile(r"^[A-Za-z0-9][\w.:\-\[\]]{0,59}$")


def label(value) -> str:
    """A model/effort/name label if it is a short plain token, else 'unknown'."""
    return value if isinstance(value, str) and SAFE_LABEL.match(value) else "unknown"


def git(root: Path, *args: str) -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return res.stdout if res.returncode == 0 else ""


@dataclass
class Settings:
    root: Path
    prefix: str
    branch_re: re.Pattern
    merge_re: str  # contains {id}
    done_re: str
    fix_re: str  # a post-merge commit subject that also names the task counts as a fix
    categories: dict
    subsystems: dict
    hotspots: list
    project: Config  # for the board, and to know where telemetry is
    trees: list = field(default_factory=list)

    @cached_property
    def base_branch(self) -> str:
        """[telemetry] base_branch, else the branch the project merges to; "" when git cannot
        tell. Looked up on first use: most commands never need it."""
        own = self.project.get("telemetry", "base_branch")
        if own:
            return own
        try:
            return worker_base(self.project, self.root)
        except (OSError, RuntimeError):
            return ""

    def base_problem(self) -> str:
        """Why no history can be read from the base branch, or "" when git knows it."""
        name = self.base_branch
        if name and git(self.root, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}"):
            return ""
        found = f"git does not know the base branch {name!r}" if name else "no base branch found"
        return (
            f"{found}; nothing was derived from its history. Set [policy] base_branch "
            "(or [telemetry] base_branch) in ravdo.toml and harvest again"
        )

    def task_from_branch(self, branch) -> str | None:
        m = self.branch_re.match(branch) if isinstance(branch, str) else None
        return f"{self.prefix}-{int(m.group('n'))}" if m else None

    def current_task(self) -> str | None:
        branch = git(self.root, "rev-parse", "--abbrev-ref", "HEAD").strip()
        return self.task_from_branch(branch if branch != "HEAD" else self.branch_of(self.root))

    def branch_of(self, cwd) -> str:
        """The branch launch recorded for the detached worker worktree that holds `cwd`, or ""."""
        found = worker_state.for_worktree(self.root, Path(cwd)) if cwd else None
        return found["branch"] if found else ""

    def worktrees(self) -> list[Path]:
        """The main checkout and every worktree of it, resolved."""
        if not self.trees:
            paths = [self.root]
            for line in git(self.root, "worktree", "list", "--porcelain").splitlines():
                if line.startswith("worktree "):
                    paths.append(Path(line[9:]))
            self.trees = list(dict.fromkeys(p.resolve() for p in paths))
        return self.trees

    def role(self, cwd: str, branch) -> str:
        """'planner' for a session in the main checkout, 'worker' for one in another worktree.
        A removed worktree inside the main checkout is told apart by its task branch."""
        listed = git(self.root, "worktree", "list", "--porcelain").splitlines()
        trees = [Path(x[9:]).resolve() for x in listed if x.startswith("worktree ")]
        trees = trees or [self.root.resolve()]  # git lists the main checkout first
        here = Path(cwd).resolve()
        holding = [t for t in trees if here == t or t in here.parents]
        if not holding or max(holding, key=lambda t: len(t.parts)) != trees[0]:
            return "worker"
        return "worker" if not here.exists() and self.task_from_branch(branch) else "planner"

    def task_checkouts(self) -> list[Path]:
        """The project root in the main checkout and in each worktree on a task branch."""
        sub = git(self.root, "rev-parse", "--show-prefix").strip()
        blocks = git(self.root, "worktree", "list", "--porcelain").split("\n\n")
        out = []
        for n, block in enumerate(blocks):
            facts = dict(line.partition(" ")[::2] for line in block.splitlines())
            branch = facts.get("branch", "").removeprefix("refs/heads/")
            branch = branch or self.branch_of(facts.get("worktree"))
            if "worktree" in facts and (n == 0 or self.task_from_branch(branch)):
                out.append(Path(facts["worktree"]) / sub)
        return out

    def owns(self, cwd) -> bool:
        """True when `cwd` is this project's main checkout or a worktree of it (or inside one)."""
        if not isinstance(cwd, str) or not cwd:
            return False
        here = Path(cwd).resolve()
        return any(here == t or t in here.parents for t in self.worktrees())

    def owns_removed(self, cwd, branch) -> bool:
        """True for a session whose worktree is gone: its recorded branch names one of this
        project's tasks and its path looks like a worktree of this checkout (a path part is the
        checkout's name, or it sits beside a live worktree). Nothing about the path is stored."""
        if not (isinstance(cwd, str) and cwd and self.task_from_branch(branch)):
            return False
        here = Path(cwd)
        if here.exists():
            return False  # a live directory is decided by owns()
        if self.root.name in here.parts:
            return True
        siblings = {t.parent for t in self.worktrees() if t != self.root}
        return any(s in here.parents for s in siblings)

    def task_meta(self, task: str) -> dict:
        """Category (roadmap prefix of the title) and size label, from the board backend."""
        meta = {"category": "unknown", "size": "unknown"}
        try:
            found = board_backend.for_root(self.project).call("get", task)["task"]
        except board_backend.BackendError:
            return meta
        m = re.match(r"\[([A-Z]+)-\d+\]", found["title"])
        if m and m.group(1) in self.categories:
            meta["category"] = m.group(1)
        if found["size"]:
            meta["size"] = found["size"].upper()
        meta["lane"] = found.get("lane")
        return meta


def load(cfg: Config) -> Settings:
    prefix = cfg.prefix
    tel = cfg.get("telemetry", default={})
    default_re = rf"^feat/{re.escape(prefix.lower())}-(?P<n>\d+)(?:-|$)"
    return Settings(
        root=cfg.root,
        prefix=prefix,
        branch_re=re.compile(tel.get("branch_regex") or default_re, re.I),
        merge_re=tel.get("merge_subject", r"^Merge .*\b{id}\b"),
        done_re=tel.get("done_subject", r"^Done:? .*\b{id}\b"),
        fix_re=tel.get("fix_subject", r"\bfix(e[sd]|up)?\b"),
        categories=cfg.get("board", "roadmap_categories", default={}),
        subsystems=tel.get("subsystems", {}),
        hotspots=list(cfg.get("hotspots", "files", default={})),
        project=cfg,
    )
