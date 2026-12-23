"""Shared pieces of `ravdo init`: managed blocks and the project scaffold.

Self mode serves the ravdo repo itself; install.py installs into any other directory.
"""

import sys
from pathlib import Path

from . import blocks, board_backend, config, gitattributes, presets, records

FRAMEWORK = Path(__file__).resolve().parents[2]  # framework/ (or .ravdo/ resolved)
REPO = FRAMEWORK.parent  # the ravdo repo, which holds scaffold/ (absent in installed projects)


# Files only one agent reads: the entry file at the root and the worker permission file under
# .ravdo/. AGENTS.md, which every agent reads, is not listed.
AGENT_FILES = {
    "claude": ("CLAUDE.md", "worker/claude-settings.json"),
    "codex": ("worker/codex-worker.rules",),
}

# The block files that are read as UTF-8 text (.gitattributes is handled as bytes).
TEXT_BLOCK_FILES = ("AGENTS.md", "CLAUDE.md", ".gitignore")


def agent_files(agents: list[str]) -> set[str]:
    """The agent-specific files a project set up for `agents` has (entry files and worker files)."""
    return {rel for name in agents for rel in AGENT_FILES.get(name, ())}


def skipped_framework_files(agents: list[str]) -> set[str]:
    """framework/-relative worker files of the agents the project is not set up for."""
    wanted = agent_files(agents)
    every = agent_files(list(AGENT_FILES))
    return {rel for rel in every - wanted if rel.startswith("worker/")}


def block_problem(root: Path, names: tuple[str, ...] | list[str] = TEXT_BLOCK_FILES) -> str:
    """Why the text blocks cannot be written: unreadable or non-UTF-8 paths, or "".
    init and upgrade ask before their first write."""
    bad, unreadable = [], []
    for name in names:
        path = root / name
        try:
            path.read_bytes().decode("utf-8")
        except FileNotFoundError:
            continue  # a missing block file will be created
        except OSError:
            unreadable.append(name)
        except UnicodeDecodeError:
            bad.append(name)
    problems = []
    if unreadable:
        problems.append(
            f"cannot read: {', '.join(unreadable)}; make each path a readable file and run again"
        )
    if bad:
        problems.append(f"not UTF-8: {', '.join(bad)}; save as UTF-8 and run again")
    if not problems:
        return ""
    return f"{'; '.join(problems)} (nothing was written)"


def init_block_files(agents: list[str]) -> list[str]:
    """The block files apply_blocks reads: CLAUDE.md only when `agents` includes claude."""
    wanted = agent_files(agents)
    return [name for name in TEXT_BLOCK_FILES if name != "CLAUDE.md" or name in wanted]


def version() -> str:
    return (FRAMEWORK / "VERSION").read_text(encoding="utf-8").strip()


def template(name: str) -> str:
    return (FRAMEWORK / "templates" / "blocks" / name).read_text(encoding="utf-8")


def scaffold(name: str) -> str:
    return (REPO / "scaffold" / name).read_text(encoding="utf-8")


def apply_blocks(root: Path, cfg: config.Config, rules: str = "") -> list[str]:
    """Write or refresh the managed blocks. Returns the files that changed.

    `rules` (a preset's project rules) go into a new AGENTS.md only; an existing one is the
    project's. CLAUDE.md is written only when [project] agents includes claude and it is not the
    same file as AGENTS.md; an existing one for a project that dropped claude is left as it is."""
    values = {
        "version": version(),
        "prefix": cfg.prefix,
        "debt_label": cfg.get("gates", "debt_label"),
    }
    changed = []
    title = (
        "# AGENTS.md\n\n"
        f"Rules for any AI agent or human working in {cfg.get('project', 'name')}.\n\n"
    )
    agents = root / "AGENTS.md"
    fresh = not agents.exists()
    if blocks.upsert(agents, blocks.MD, blocks.render(template("agents.md"), **values), title):
        changed.append("AGENTS.md")
    if fresh:
        with agents.open("a", encoding="utf-8") as fh:
            fh.write(scaffold("AGENTS.project.md"))
            if rules.strip():
                fh.write(f"\n{rules.strip()}\n")
    claude = root / "CLAUDE.md"
    if (
        "CLAUDE.md" in agent_files(cfg.get("project", "agents"))
        and not (claude.exists() and claude.samefile(agents))
        and blocks.upsert(
            claude,
            blocks.MD,
            blocks.render(template("claude.md"), **values),
            "# CLAUDE.md\n\n",
        )
    ):
        changed.append("CLAUDE.md")
    ignores = template("gitignore.txt")
    if presets.selected(cfg) == "godot":
        ignores += "/.godot/\n"
    if blocks.upsert(root / ".gitignore", blocks.HASH, ignores):
        changed.append(".gitignore")
    changelog = cfg.get("project", "changelog", default=gitattributes.DEFAULT)
    if gitattributes.apply(root, changelog):
        changed.append(gitattributes.FILE)
    return changed


def write_if_missing(path: Path, text: str) -> bool:
    if path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return True


def scaffold_project(root: Path, cfg: config.Config, sync_records: bool = True) -> list[str]:
    """The project-owned starter files: charter, lessons, vision, the board's own scaffold and the
    records folders and index (sync_records=False leaves the index and tracker links alone).
    Writes only what is missing; returns the files it created."""
    files = {
        "docs/process/charter.md": scaffold("charter.md"),
        "docs/process/lessons.md": scaffold("lessons.md"),
        "docs/product/vision.md": scaffold("vision.md"),
    }
    created = [rel for rel, text in files.items() if write_if_missing(root / rel, text)]
    backend = board_backend.resolve(cfg)
    if backend.has("init"):  # the board's own scaffold (backlog-md: backlog/config.yml, milestones)
        created += backend.call(
            "init", payload={"name": cfg.get("project", "name"), "prefix": cfg.prefix}
        )["created"]
    if sync_records:
        result = records.synchronize(root, cfg)
        created += result.get("created", [])
    return created


def init_self(root: Path) -> int:
    """The ravdo repo as a ravdo project: .ravdo is a relative symlink to framework/."""
    if not (root / "framework" / "VERSION").is_file():
        print(f"ravdo: {root} is not the ravdo repo (no framework/VERSION)", file=sys.stderr)
        return 1
    if not (root / config.CONFIG_NAME).is_file():
        print(
            f'ravdo: write {config.CONFIG_NAME} with [ravdo] mode = "self" first', file=sys.stderr
        )
        return 1
    cfg = config.load(root)
    problem = block_problem(root, init_block_files(cfg.get("project", "agents")))
    if problem:
        print(f"ravdo: {problem}", file=sys.stderr)
        return 1
    link = root / ".ravdo"
    if not link.is_symlink() and not link.exists():
        link.symlink_to("framework")
    if not cfg.is_self:
        print('ravdo: ravdo.toml needs [ravdo] mode = "self" for init --self', file=sys.stderr)
        return 1
    created = apply_blocks(root, cfg) + scaffold_project(root, cfg)
    print(f"ravdo: self-hosted at {root}; wrote {', '.join(created) or 'nothing new'}")
    return 0
