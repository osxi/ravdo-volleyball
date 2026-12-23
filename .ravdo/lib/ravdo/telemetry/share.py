"""`ravdo telemetry share`: copy this project's records into the per-user telemetry store.

The user store lives at ~/.local/share/ravdo/telemetry (RAVDO_TELEMETRY_HOME overrides it) and
holds the same append-only JSONL collections as a project store. Every record is keyed by
"<project>:<record id>" (outcome ids such as "RV-1:accepted" repeat across projects) and carries
its original id as `source_id` plus a `tags` object with the project name, kind and stack, so a
new project can learn from the others. Nothing here touches the network.
"""

import os
import sys
from pathlib import Path

from ..config import Config
from . import store

MODES = ("ask", "auto", "never")
USAGE = "usage: ravdo telemetry share [--yes]   (honors [telemetry] share = ask|auto|never)"


class UserStore(store.Store):
    """The bundled JSONL layout, rooted at the user-level directory itself."""

    def __init__(self, directory: Path):
        self.dir = directory


def home() -> Path:
    override = os.environ.get("RAVDO_TELEMETRY_HOME")
    return Path(override) if override else Path.home() / ".local/share/ravdo/telemetry"


def tags(cfg: Config) -> dict:
    return {
        "project": cfg.get("project", "name") or cfg.root.name,
        "kind": cfg.get("project", "kind"),
        "stack": cfg.get("project", "stack"),
    }


def pending(cfg: Config, db: store.AdapterStore, user: UserStore) -> tuple[list, int]:
    """(collection, tagged record) pairs the user store lacks, and the project's record count."""
    tag, todo, seen = tags(cfg), [], 0
    for name in store.COLLECTIONS:
        have = user.load(name)
        for rid, rec in db.load(name).items():
            seen += 1
            tagged = {**rec, "id": f"{tag['project']}:{rid}", "source_id": rid, "tags": tag}
            if have.get(tagged["id"]) != tagged:
                todo.append((name, tagged))
    return todo, seen


def confirm(count: int, where: Path) -> bool:
    try:
        answer = input(f"Copy {count} record(s) to {where}? Nothing leaves this machine. [y/N] ")
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def main(argv: list[str], cfg: Config, db: store.AdapterStore) -> int:
    if any(a != "--yes" for a in argv):
        print(USAGE, file=sys.stderr)
        return 2
    mode = cfg.get("telemetry", "share", default="ask")
    if mode not in MODES:
        print(
            f"ravdo: [telemetry] share must be ask, auto or never (got {mode!r})", file=sys.stderr
        )
        return 2
    if mode == "never":
        print("ravdo: not sharing: [telemetry] share = never", file=sys.stderr)
        return 1
    user = UserStore(home())
    todo, seen = pending(cfg, db, user)
    if not todo:
        print(f"nothing new to share ({seen} record(s) already in {user.dir})")
        return 0
    if mode == "ask" and "--yes" not in argv and not confirm(len(todo), user.dir):
        print("ravdo: not shared; answer y at the prompt or pass --yes", file=sys.stderr)
        return 1
    wrote = sum(user.append(name, rec) for name, rec in todo)
    print(f"shared {wrote} record(s) to {user.dir}")
    return 0
