"""Worker telemetry: harvest session logs, record outcomes and timings, report.

The selected store defaults to telemetry/*.jsonl (gitignored). Only counts, labels and ids
are stored.
"""

import json
import sys
import time
import uuid

from .. import adapter
from ..config import Config
from . import harvest, prices, report, settings, share, store, suggest

USAGE = (
    "usage: ravdo telemetry <command>\n\n"
    "  harvest <ID>|--all                 one attempt record per session of this project\n"
    "  outcome <ID> <signal> <value>      signals: check_full, corrections, accepted, "
    "escalated_to, regression\n"
    "  coordinator <ID> [--seconds N]     record a slice the coordinator did itself "
    "(excluded from suggest)\n"
    "  prices [--apply]                   propose price changes from the public pages (network)\n"
    "  report [--by DIM] [--json]         DIM: provider, model, effort, category, size, "
    "period (default: all)\n"
    "  share [--yes]                      copy this project's records to the user store "
    "([telemetry] share)\n"
    "  suggest --size S|M|L --category C [--lane X] [--scope project|user]\n"
    "  conformance [name|path]           test the telemetry store profile\n"
)


def record_timing(cfg: Config, name: str, secs: float, ok: bool, full: bool = False) -> None:
    """Append one command timing record. Never raises: telemetry must not break a run."""
    try:
        cfg_set = settings.load(cfg)
        store.resolve(cfg).append(
            store.TIMINGS,
            {
                "id": f"{name}:{store.now()}:{uuid.uuid4().hex[:8]}",
                "kind": "timing",
                "name": settings.label(name),
                "seconds": round(secs, 1),
                "ok": ok,
                "full": full,
                "task": cfg_set.current_task(),
                "at": store.now(),
            },
        )
    except Exception:  # noqa: BLE001
        pass


def timed(cfg: Config, name: str, full: bool, fn) -> int:
    start = time.monotonic()
    rc = fn()
    record_timing(cfg, name, time.monotonic() - start, rc == 0, full)
    return rc


def main(argv: list[str], cfg: Config, claude=None, codex=None, fetch=None) -> int:
    try:
        return command(argv, cfg, claude, codex, fetch)
    except adapter.AdapterError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1


def command(argv: list[str], cfg: Config, claude=None, codex=None, fetch=None) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("", [])
    if cmd == "conformance":
        from .. import board_conformance
        from . import conformance

        spec = rest[0] if rest else cfg.get("telemetry", "store", default=store.DEFAULT)
        return board_conformance.report(conformance.run(spec, cfg))
    if cmd == "prices":
        return prices.main(rest, fetch)
    cfg_set, db = settings.load(cfg), store.resolve(cfg)
    if cmd == "harvest" and len(rest) == 1:
        task = None if rest[0] == "--all" else rest[0].upper()
        if task and not cfg_set.task_from_branch(f"feat/{task.lower()}"):
            print(f"ravdo: {rest[0]!r} is not a {cfg.prefix}-N task id", file=sys.stderr)
            return 2
        seen, written, skipped = harvest.run(cfg_set, db, task, claude, codex)
        print(f"harvested {seen} session(s), wrote {written} record(s)")
        if skipped:
            print(f"warning: skipped {skipped} unreadable log line(s)", file=sys.stderr)
        return 0
    if cmd == "share":
        return share.main(rest, cfg, db)
    if cmd == "suggest":
        return suggest.main(rest, cfg, db)
    if cmd == "outcome" and len(rest) == 3:
        task, signal, raw = rest[0].upper(), rest[1], rest[2]
        if not cfg_set.task_from_branch(f"feat/{task.lower()}") or signal not in harvest.SIGNALS:
            print(
                f"ravdo: need a {cfg.prefix}-N id and a signal in {', '.join(harvest.SIGNALS)}",
                file=sys.stderr,
            )
            return 2
        try:
            value = harvest.parse_value(signal, raw)
        except ValueError as err:
            print(f"ravdo: {err}", file=sys.stderr)
            return 2
        db.append(store.OUTCOMES, harvest.outcome_record(task, signal, value))
        print(f"{task} {signal} = {json.dumps(value)}")
        return 0
    if cmd == "coordinator" and rest:
        task = rest[0].upper()
        secs, extra = None, rest[1:]
        if len(extra) == 2 and extra[0] == "--seconds" and extra[1].isdigit():
            secs, extra = int(extra[1]), []
        if extra or not cfg_set.task_from_branch(f"feat/{task.lower()}"):
            print(
                f"ravdo: usage: telemetry coordinator <{cfg.prefix}-N> [--seconds N]",
                file=sys.stderr,
            )
            return 2
        harvest.coordinator_run(cfg_set, db, task, secs)
        print(f"{task} recorded as a coordinator slice")
        return 0
    if cmd == "report":
        dims = report.DIMENSIONS
        if "--by" in rest:
            dims = rest[rest.index("--by") + 1 : rest.index("--by") + 2] or ("",)
            if dims[0] not in report.DIMENSIONS:
                print(USAGE, file=sys.stderr)
                return 2
        data = {d: report.summarize(db, d) for d in dims}
        data["timing"] = report.timing_rows(db)
        if "--json" in rest:
            print(json.dumps(data, indent=2))
        else:
            for name, rows in data.items():
                print(f"== {name}\n{report.table(rows)}\n")
        return 0
    print(USAGE, file=sys.stderr)
    return 2
