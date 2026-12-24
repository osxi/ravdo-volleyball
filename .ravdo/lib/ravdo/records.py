"""Records commands and internal callers, routed through the selected records store."""

import re
import sys
from pathlib import Path

from . import adapter, brief, records_store, records_views, recordshape
from .config import Project, of


def index_path(cfg) -> str | None:
    """Optional index location advertised by the store, for install preservation."""
    return records_store.resolve(cfg).capabilities().get("index")


def proposed(project: Project) -> list[dict]:
    return [
        {
            "id": recordshape.label(rec),
            "title": rec["title"],
            **({"path": rec["path"]} if "path" in rec else {}),
        }
        for rec in records_store.for_root(project).call("list")["records"]
        if rec["kind"] != "cir" and rec["status"] == "proposed"
    ]


def validate(project: Project) -> list[str]:
    store = records_store.for_root(project)
    problems = store.call("validate")["problems"]
    return problems or records_views.project(store, check=True)["problems"]


def synchronize(project: Project) -> dict:
    store = records_store.for_root(project)
    result = store.call("sync")
    return {
        **result,
        "changes": result["changes"] + records_views.project(store, check=False)["changes"],
    }


def sync(project: Project) -> int:
    return synchronize(project)["changes"]


def new(
    kind: str,
    title: str,
    project: Project,
    today: str | None = None,
    prefix: str = "AB",
    body: str | None = None,
    cir_draft: str | None = None,
) -> Path | str:
    payload = {"kind": kind, "title": title, "prefix": prefix}
    if body is not None:
        payload["body"] = body
    if cir_draft is not None:
        payload["cir_draft"] = cir_draft
    if today is not None:
        payload["date"] = today
    store = records_store.for_root(project)
    rec = store.call("create", payload=payload)["record"]
    sync(project)
    return store.home / rec["path"] if "path" in rec else recordshape.label(rec)


def handoff_draft(path: str) -> str:
    """The `## CIR draft` section of a handoff file; ValueError when unreadable or absent."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as err:
        raise ValueError(f"cannot read handoff {path}: {err.strerror}") from err
    draft = brief.handoff_section(text, "CIR draft")
    if draft is None:
        raise ValueError(f"{path} has no non-empty '## CIR draft' section")
    if re.match(r"\W*not needed\b", draft, re.IGNORECASE):
        raise ValueError(f"{path} says no CIR is needed ('## CIR draft'); write the Final Summary")
    reason = ""
    if m := re.match(r"Needed:.*?(?=\n\s*\n|\n# |\Z)", draft, re.DOTALL):
        reason, draft = f"{m.group().strip()}\n\n", draft[m.end() :].strip()
    if draft.startswith("# "):
        draft = draft.partition("\n")[2].strip()
    return f"\n{reason}{draft}\n"


def main(argv: list[str], project: Project, prefix: str = "AB") -> int:
    cfg = of(project)
    try:
        if argv == ["template", "spike"]:
            template = Path(__file__).resolve().parents[2] / "templates" / "spike.md"
            print(template.read_text(encoding="utf-8").replace("{prefix}", prefix), end="")
            return 0
        if argv[:1] == ["conformance"]:
            from . import board_conformance, records_conformance

            spec = argv[1] if len(argv) > 1 else cfg.get("records", "store")
            return board_conformance.report(records_conformance.run(spec, cfg))
        if argv in (["sync"], ["sync", "--check"]):
            print(f"records: {sync(cfg)} link change(s)")
            return main(["check"], cfg, prefix) if "--check" in argv else 0
        if argv == ["check"]:
            problems = validate(cfg)
            for problem in problems:
                print("records:", problem)
            print("records: clean" if not problems else f"records: {len(problems)} problem(s)")
            return 1 if problems else 0
        if len(argv) >= 3 and argv[0] == "new" and argv[1] in recordshape.KINDS:
            words, body = argv[2:], None
            if "--from-handoff" in words:
                at = words.index("--from-handoff")
                if argv[1] != "cir" or at == len(words) - 1 or at == 0:
                    print("usage: ravdo records new cir <title...> --from-handoff <file>")
                    return 2
                body = handoff_draft(words[at + 1])
                words = words[:at] + words[at + 2 :]
            made = new(argv[1], " ".join(words), cfg, prefix=prefix, cir_draft=body)
            print(made.relative_to(cfg.workflow) if isinstance(made, Path) else made)
            return 0
        print(
            "usage: ravdo records sync [--check] | check | new <adr|cdr|cir> <title...> "
            "[--from-handoff <file>] | conformance [name|path] | template spike"
        )
        return 2
    except ValueError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
    except adapter.AdapterError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
