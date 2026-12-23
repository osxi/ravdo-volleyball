"""Shared pieces of `ravdo init`: managed blocks and the project scaffold.

Self mode serves the ravdo repo itself; install.py installs into any other directory.
"""

import sys
from pathlib import Path

from . import blocks, board_backend, config, records

FRAMEWORK = Path(__file__).resolve().parents[2]  # framework/ (or .ravdo/ resolved)
REPO = FRAMEWORK.parent  # the ravdo repo, which holds scaffold/ (absent in installed projects)


# Files only one agent reads: the entry file at the root and the worker permission file under
# .ravdo/. AGENTS.md, which every agent reads, is not listed.
AGENT_FILES = {
    "claude": ("CLAUDE.md", "worker/claude-settings.json"),
    "codex": ("worker/codex-worker.rules",),
}


def agent_files(agents: list[str]) -> set[str]:
    """The agent-specific files a project set up for `agents` has (entry files and worker files)."""
    return {rel for name in agents for rel in AGENT_FILES.get(name, ())}


def skipped_framework_files(agents: list[str]) -> set[str]:
    """framework/-relative worker files of the agents the project is not set up for."""
    wanted = agent_files(agents)
    every = agent_files(list(AGENT_FILES))
    return {rel for rel in every - wanted if rel.startswith("worker/")}


def version() -> str:
    return (FRAMEWORK / "VERSION").read_text(encoding="utf-8").strip()


def template(name: str) -> str:
    return (FRAMEWORK / "templates" / "blocks" / name).read_text(encoding="utf-8")


def scaffold(name: str) -> str:
    return (REPO / "scaffold" / name).read_text(encoding="utf-8")


def apply_blocks(root: Path, cfg: config.Config, rules: str = "") -> list[str]:
    """Write or refresh the managed blocks. Returns the files that changed.

    `rules` (a preset's project rules) go into a new AGENTS.md only; an existing one is the
    project's. CLAUDE.md is written only when [project] agents includes claude; an existing one
    for a project that dropped claude is left as it is."""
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
    if "CLAUDE.md" in agent_files(cfg.get("project", "agents")) and blocks.upsert(
        root / "CLAUDE.md",
        blocks.MD,
        blocks.render(template("claude.md"), **values),
        "# CLAUDE.md\n\n",
    ):
        changed.append("CLAUDE.md")
    if blocks.upsert(root / ".gitignore", blocks.HASH, template("gitignore.txt")):
        changed.append(".gitignore")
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
    link = root / ".ravdo"
    if not link.is_symlink() and not link.exists():
        link.symlink_to("framework")
    cfg = config.load(root)
    if not cfg.is_self:
        print('ravdo: ravdo.toml needs [ravdo] mode = "self" for init --self', file=sys.stderr)
        return 1
    created = apply_blocks(root, cfg) + scaffold_project(root, cfg)
    print(f"ravdo: self-hosted at {root}; wrote {', '.join(created) or 'nothing new'}")
    return 0
