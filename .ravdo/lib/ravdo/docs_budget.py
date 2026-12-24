"""Word budgets for agent entry docs, handoffs, CIRs and normalized task bodies.

A project that already has CIRs or task bodies over budget records their sizes with
`docs-budget --baseline` and commits the file: each passes while it grows no further (RV-362).
"""

import json
import sys

from . import adapter, blocks, board, board_backend, init, records_store, recordshape
from .config import Config

USAGE = "usage: ravdo docs-budget [--baseline]"
BASELINE = ".ravdo-docs-budget.json"  # {kind: {id: words}}, tracked with the board
BASELINED = ("cir", "task_description")  # records that accumulate; live documents are never excused


def _own_claude_md(cfg: Config, rel: str) -> bool:
    """Whether a non-UTF-8 document is the project's own: a CLAUDE.md without a ravdo block in a
    project without claude, which upgrade leaves alone too (upgrade.block_files)."""
    if rel != "CLAUDE.md" or rel in init.agent_files(cfg.get("project", "agents")):
        return False
    try:
        return not blocks.mentions((cfg.workflow / rel).read_bytes(), blocks.MD)
    except OSError:
        return False


def _read_baseline(cfg: Config) -> dict[str, dict[str, int]]:
    """The accepted sizes; empty without the file. ValueError when it cannot be used."""
    path = cfg.workflow / BASELINE
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except OSError as err:
        raise ValueError(type(err).__name__) from None
    if not isinstance(data, dict) or not all(
        kind in BASELINED
        and isinstance(sizes, dict)
        and all(type(size) is int and size >= 0 for size in sizes.values())
        for kind, sizes in data.items()
    ):
        raise ValueError(f"expected word counts by id under {' and '.join(BASELINED)}")
    return data


def main(cfg: Config, args: list[str] | tuple[str, ...] = ()) -> int:
    if list(args) in (["--help"], ["-h"]):
        print(USAGE)
        print("\nCheck the word budgets in [docs_budget]. --baseline records the size of every")
        print(f"CIR and task description now over budget in {BASELINE}, replacing the")
        print("file; each then passes until it grows. Commit the file.")
        return 0
    if list(args) not in ([], ["--baseline"]):
        print(USAGE, file=sys.stderr)
        return 2
    writing = bool(args)
    budgets = cfg.get("docs_budget")
    if not isinstance(budgets, dict):
        print("docs budget: expected a table")
        return 1
    invalid = [
        key
        for key, value in budgets.items()
        if not isinstance(value, int) or isinstance(value, bool) or value < 0
    ]
    for key in invalid:
        print(f"{key}: docs budget must be a nonnegative integer")
    if invalid:
        return 1
    try:
        baseline = _read_baseline(cfg)
    except ValueError as err:
        print(f"{BASELINE}: cannot use it ({err}); fix or restore it")
        return 1
    hits = 0
    offer = False
    over: dict[str, dict[str, int]] = {kind: {} for kind in BASELINED}

    def measure(label, body, kind, key=None):
        nonlocal hits, offer
        size = len(body.split())
        if size <= budgets[kind]:
            return
        allowed = baseline.get(kind, {}).get(key)
        if kind in BASELINED:
            over[kind][key] = max(size, over[kind].get(key, 0))
        if writing or (allowed is not None and size <= allowed):
            return
        note = "" if allowed is None else f" (baseline allows {allowed})"
        print(f"{label}: {size} words exceeds {kind} budget {budgets[kind]}{note}")
        hits += 1
        # Old documents: no baseline yet, or one already in it. A new one is to be shortened.
        offer = offer or (kind in BASELINED and (not baseline or allowed is not None))

    def measure_file(path, kind, key=None, base=cfg.root):
        nonlocal hits
        if not path.exists() or path.is_symlink():
            return
        rel = path.relative_to(base).as_posix()
        try:
            measure(rel, path.read_text(encoding="utf-8"), kind, key)
        except (OSError, UnicodeError) as err:
            if isinstance(err, UnicodeError) and _own_claude_md(cfg, rel):
                return
            print(f"{rel}: cannot read document for {kind} budget")
            hits += 1

    if not writing:
        # With a separate workflow repository the instructions are there, behind stubs here.
        for folder in dict.fromkeys((cfg.root, cfg.workflow)):
            for name in ("AGENTS.md", "CLAUDE.md"):
                measure_file(folder / name, "entry", base=folder)
        for path in sorted((cfg.root / "reports").rglob("*handoff*.md")):
            measure_file(path, "handoff")
    try:
        store = records_store.resolve(cfg)
        for rec in store.call("list", "cir")["records"]:
            key = recordshape.label(rec)
            if "path" in rec:  # a file-backed store: measure the document itself
                measure_file(store.home / rec["path"], "cir", key, store.home)
            else:
                measure(key, store.call("get", rec["id"])["record"]["body"], "cir", key)
    except adapter.AdapterError as err:
        print(f"docs budget: {err}")
        hits += 1
    try:
        for task_id, task in sorted(board.load(cfg, include_drafts=True).items()):
            measure(task_id, task["body"], "task_description", task_id)
    except board_backend.BackendError as err:
        print(f"docs budget: {err}")
        hits += 1
    if writing:
        if hits:  # a partial list would silently drop what could not be read
            print(f"docs budget: nothing written to {BASELINE}")
            return 1
        return _write_baseline(cfg, baseline, over)
    if offer:
        print(
            "docs budget: to accept CIRs and task descriptions that already exist at their "
            "present size: .ravdo/ravdo docs-budget --baseline (then commit the file)"
        )
    print(f"docs budget: {hits} issue(s)" if hits else "docs budget: clean")
    return int(hits > 0)


def _write_baseline(cfg: Config, old: dict, new: dict) -> int:
    """Replace the file, naming each size it now accepts that it did not before."""
    for kind, sizes in new.items():
        for key, size in sorted(sizes.items()):
            was = old.get(kind, {}).get(key)
            if was is None or size > was:
                note = "" if was is None else f" (was {was})"
                print(f"accepted {key}: {size} words{note}")
    content = json.dumps(new, sort_keys=True, indent=2) + "\n"
    try:
        (cfg.workflow / BASELINE).write_bytes(content.encode("utf-8"))  # no newline translation
    except OSError as err:
        print(f"docs budget: cannot write {BASELINE} ({type(err).__name__})")
        return 1
    count = sum(len(sizes) for sizes in new.values())
    print(f"docs budget: wrote {count} over-budget document(s) to {BASELINE}; commit it")
    return 0
