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
from . import derive, harvest, prices, report, settings, share, store, suggest

USAGE = (
    "usage: ravdo telemetry <command>\n\n"
    "  harvest <ID>|--all                 one attempt record per session of this project;\n"
    "                                     git outcomes refresh for every stored task;\n"
    "                                     imports task worktree timings\n"
    "  outcome <ID> <signal> <value> [--attempt N] [--note TEXT] [--jobs a,b]\n"
    "                                     signals: check_full, check_failures, corrections, "
    "accepted,\n"
    "                                     escalated_to, regression, handoff_complete, merged,\n"
    "                                     human_intervention\n"
    "  coordinator <ID> [--seconds N]     record a slice the coordinator did itself "
    "(excluded from suggest)\n"
    "  prices [--apply]                   propose price changes from the public pages (network)\n"
    "  report [--by DIM[,DIM]] [--json]   DIM: provider, model, effort, category, size, "
    "period (default: all)\n"
    "         [--role worker|planner|all] sessions in task worktrees (default), in the main "
    "checkout, or both\n"
    "         [--since YYYY-MM-DD]        only records from that UTC date on\n"
    "  share [--yes]                      copy this project's records to the user store "
    "([telemetry] share)\n"
    "  suggest --size S|M|L --category C [--lane X] [--scope project|user]\n"
    "  conformance [name|path]           test the telemetry store profile\n\n"
    f"{store.OVERRIDE}=DIR  keep the bundled jsonl store in DIR, not telemetry/ (tests, CI);\n"
    "                        a relative DIR is relative to the folder of ravdo.toml\n"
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


def start_counts(cfg: Config, task: str) -> None:
    """A launched slice has no corrections and no failed full checks yet. Never raises: without
    the record `suggest` says that they are unknown."""
    try:
        derive.start_counts(store.resolve(cfg), task)
    except Exception:  # noqa: BLE001
        pass


def count(cfg: Config, task: str, signal: str) -> None:
    """Count one more. Never raises, but says so: a lost count would read as a better slice."""
    try:
        derive.count(store.resolve(cfg), task, signal)
    except Exception as err:  # noqa: BLE001
        print(
            f"ravdo: could not count this for {task} ({err}); record the number yourself: "
            f"{cfg.cli} telemetry outcome {task} {signal} <N>",
            file=sys.stderr,
        )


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
        # Before the sessions: their check_s comes from these records.
        imported = harvest.gather_timings(cfg_set, db, task)
        seen, written, skipped = harvest.run(cfg_set, db, task, claude, codex)
        print(f"harvested {seen} session(s), wrote {written} record(s)")
        if imported:
            print(f"imported {imported} timing record(s)")
        if skipped:
            print(f"warning: skipped {skipped} unreadable log line(s)", file=sys.stderr)
        if problem := cfg_set.base_problem():  # exit 0: `worker finish` must carry on
            print(f"warning: {problem}", file=sys.stderr)
        return 0
    if cmd == "share":
        return share.main(rest, cfg, db)
    if cmd == "suggest":
        return suggest.main(rest, cfg, db)
    if cmd == "outcome" and len(rest) >= 3:
        task, signal, raw = rest[0].upper(), rest[1], rest[2]
        if not cfg_set.task_from_branch(f"feat/{task.lower()}") or signal not in harvest.SIGNALS:
            print(
                f"ravdo: need a {cfg.prefix}-N id and a signal in {', '.join(harvest.SIGNALS)}",
                file=sys.stderr,
            )
            return 2
        try:
            value = harvest.parse_value(signal, raw)
            extra = harvest.parse_flags(signal, value, rest[3:])
        except ValueError as err:
            print(f"ravdo: {err}", file=sys.stderr)
            return 2
        db.append(store.OUTCOMES, harvest.outcome_record(task, signal, value, **extra))
        if (signal, value) == ("check_full", False):  # a later pass replaces the record above
            derive.count(db, task, "check_failures")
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
        try:
            opts = report.parse_options(rest)
        except ValueError as err:
            print(f"ravdo: {err}\n{report.USAGE}", file=sys.stderr)
            return 2
        attempts = report.select(db, opts["role"], opts["since"])
        data = {d: report.summarize(db, d, attempts=attempts) for d in opts["by"]}
        if quota := report.quota_rows(attempts):  # absent for providers that report none
            data["quota"] = quota
        data["timing"] = report.timing_rows(db, opts["since"])
        if opts["json"]:
            print(json.dumps(data, indent=2))
        else:
            for name, rows in data.items():
                print(f"== {name}\n{report.table(rows)}\n")
        return 0
    print(USAGE, file=sys.stderr)
    return 2
