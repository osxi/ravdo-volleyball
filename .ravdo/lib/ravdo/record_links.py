"""The links that show records in the Backlog.md CLI are made locally and never tracked (RV-398).

`records sync` can make them again at any time, so git ignores them. An ignore pattern cannot tell
a link from a file, but it can tell the names apart: Backlog.md calls its own files `decision-N` and
`doc-N`, and only ravdo uses the ids `decision-adr-N`, `decision-cdr-N` and `doc-cir-N`. Only the
bundled board makes such links; a project with another one gets no ignore lines for them.
"""

import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

from . import adapter, config

BOARD = "backlog-md"
FOLDERS = ("backlog/decisions", "backlog/docs")
IGNORES = (
    "/backlog/decisions/decision-adr-[0-9]* - *.md",
    "/backlog/decisions/decision-cdr-[0-9]* - *.md",
    "/backlog/docs/doc-cir-[0-9]* - *.md",
)


def ignore_lines(cfg: config.Config) -> str:
    """The ignore lines for the links; "" with a board that has none."""
    return "".join(f"{line}\n" for line in IGNORES) if bundled(cfg) else ""


def bundled(cfg: config.Config) -> bool:
    return (cfg.get("board", "backend") or BOARD) == BOARD


def matches(rel: str) -> bool:
    """Whether this path, from the workflow root, has a name that ravdo keeps for its links."""
    return rel.count("/") == 2 and any(fnmatchcase(f"/{rel}", line) for line in IGNORES)


def is_link(path: Path) -> bool:
    return path.is_symlink() and matches("/".join(path.parts[-3:]))


def git(root: Path, *args: str, names: list[str] | None = None) -> str:
    """What git prints, with `names` on its stdin; "" when it cannot answer."""
    done = subprocess.run(
        ["git", "-C", str(root), *args],
        input="".join(f"{name}\0" for name in names or []),
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
        check=False,
    )
    return "" if done.returncode else done.stdout


def ignored(root: Path, names: list[str]) -> list[str]:
    """Those of `names` that the ignore rules cover, tracked or not."""
    out = git(root, "check-ignore", "--no-index", "-z", "--stdin", names=names) if names else ""
    return [name for name in out.split("\0") if name]


def tracked(root: Path) -> list[str]:
    """The links that git still has, in the index or in HEAD, although its rules ignore them.
    A real file is never one of them, whatever its name."""
    found = set()
    for ask in (("ls-files", "-s", "-z"), ("ls-tree", "-r", "-z", "HEAD")):
        for entry in git(root, *ask, "--", *FOLDERS).split("\0"):
            facts, _, name = entry.partition("\t")
            if facts.startswith("120000 ") and matches(name):
                found.add(name)
    return ignored(root, sorted(found))


def make(cfg: config.Config, missing_only: bool = True) -> None:
    """Make the links that are missing, or with missing_only=False bring all of them up to date.

    Says nothing and never fails: a sandboxed worker may only read the board, and a broken store is
    reported by the commands that need it. Without the ignore lines it makes none, because they
    would show in `git status`."""
    if not bundled(cfg) or not (cfg.workflow / "backlog").is_dir():
        return
    from . import records_store, records_views  # here: they import the board, which imports this

    try:
        samples = [line[1:].replace("[0-9]*", "1").replace("*", "x") for line in IGNORES]
        if len(ignored(cfg.workflow, samples)) == len(samples):
            store = records_store.resolve(cfg)
            records_views.project(store, check=False, missing_only=missing_only)
    except (adapter.AdapterError, OSError, ValueError):
        pass
