"""Records commands and internal callers, routed through the selected records store."""

import sys
from pathlib import Path

from . import adapter, records_store, records_views, recordshape


def index_path(cfg) -> str | None:
    """Optional index location advertised by the store, for install preservation."""
    return records_store.resolve(cfg).capabilities().get("index")


def proposed(root: Path) -> list[dict]:
    return [
        {
            "id": recordshape.label(rec),
            "title": rec["title"],
            **({"path": rec["path"]} if "path" in rec else {}),
        }
        for rec in records_store.for_root(root).call("list")["records"]
        if rec["kind"] != "cir" and rec["status"] == "proposed"
    ]


def validate(root: Path) -> list[str]:
    store = records_store.for_root(root)
    problems = store.call("validate")["problems"]
    return problems or records_views.project(store, check=True)["problems"]


def synchronize(root: Path, cfg=None) -> dict:
    store = records_store.resolve(cfg) if cfg else records_store.for_root(root)
    result = store.call("sync")
    return {
        **result,
        "changes": result["changes"] + records_views.project(store, check=False)["changes"],
    }


def sync(root: Path) -> int:
    return synchronize(root)["changes"]


def new(
    kind: str, title: str, root: Path, today: str | None = None, prefix: str = "AB"
) -> Path | str:
    payload = {"kind": kind, "title": title, "prefix": prefix}
    if today is not None:
        payload["date"] = today
    rec = records_store.for_root(root).call("create", payload=payload)["record"]
    sync(root)
    return root / rec["path"] if "path" in rec else recordshape.label(rec)


def main(argv: list[str], root: Path, prefix: str = "AB") -> int:
    try:
        if argv == ["template", "spike"]:
            template = Path(__file__).resolve().parents[2] / "templates" / "spike.md"
            print(template.read_text(encoding="utf-8").replace("{prefix}", prefix), end="")
            return 0
        if argv[:1] == ["conformance"]:
            from . import board_conformance, records_conformance

            cfg = records_store.for_root(root).cfg
            spec = argv[1] if len(argv) > 1 else cfg.get("records", "store")
            return board_conformance.report(records_conformance.run(spec, cfg))
        if argv in (["sync"], ["sync", "--check"]):
            print(f"records: {sync(root)} link change(s)")
            return main(["check"], root, prefix) if "--check" in argv else 0
        if argv == ["check"]:
            problems = validate(root)
            for problem in problems:
                print("records:", problem)
            print("records: clean" if not problems else f"records: {len(problems)} problem(s)")
            return 1 if problems else 0
        if len(argv) >= 3 and argv[0] == "new" and argv[1] in recordshape.KINDS:
            made = new(argv[1], " ".join(argv[2:]), root, prefix=prefix)
            print(made.relative_to(root) if isinstance(made, Path) else made)
            return 0
        print(
            "usage: ravdo records sync [--check] | check | new <adr|cdr|cir> <title...> | "
            "conformance [name|path] | template spike"
        )
        return 2
    except adapter.AdapterError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
