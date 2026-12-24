"""The bundled `backlog-md` board backend (ADR-0006): everything that knows Backlog.md lives here.

It reads backlog/ task frontmatter directly (no npx needed), serializes creates behind a lock that
refuses a roadmap id any task already uses, runs the Backlog.md CLI at the pinned version through
npx, links records into Backlog's Decisions/Documents views and scaffolds backlog/. Core runs it in
process; `.ravdo/plugins/ravdo-board-backlog-md` serves the same verbs over the JSON protocol.
RAVDO_BACKLOG_CLI (a command line) replaces `npx --yes backlog.md@<version>`, for tests.
"""

import contextlib
import errno
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import blocks, config, record_links, task_fields
from .taskshape import PRIORITIES, STATUSES, VERBS, roadmap_id

NAME = "backlog-md"
TEMPLATES = Path(__file__).resolve().parents[2] / "templates" / "backlog-md"
LOCK = ".roadmap-create.lock"  # inside backlog/
LINK_DIRS = {"adr": "backlog/decisions", "cdr": "backlog/decisions", "cir": "backlog/docs"}
FOLDERS = ("tasks", "completed", "archive/tasks")
PAYLOAD_VERBS = ("create", "records-sync", "init")


class Failure(Exception):
    """A verb failed; the message goes back to the caller as {"error": ...}."""


# --- reading -------------------------------------------------------------------------------------


def _frontmatter(text: str) -> tuple[dict, str] | None:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    meta: dict = {"labels": [], "dependencies": []}
    key = None
    for line in m.group(1).splitlines():
        if line.startswith("  - ") and key in ("labels", "dependencies"):
            meta[key].append(line[4:].strip().strip("'\""))
            continue
        if line.startswith("  ") and meta.get(key) in (">-", "|-", ">", "|"):
            meta[key] = line.strip()  # folded scalar: first line is enough for display
            continue
        if line.startswith("  ") and key == "title":
            meta[key] += " " + line.strip()
            continue
        k, _, v = line.partition(":")
        key = k.strip()
        v = v.strip()
        if v and key not in ("labels", "dependencies"):
            meta[key] = v[1:-1].replace("''", "'") if v[:1] == v[-1:] == "'" else v.strip('"')
        elif v.startswith("[") and v != "[]":
            meta[key] = [x.strip().strip("'\"") for x in v.strip("[]").split(",")]
    return meta, text[m.end() :]


def _criteria(body: str) -> list[dict]:
    m = re.search(r"<!-- AC:BEGIN -->\n(.*?)(?:<!-- AC:END -->|\Z)", body, re.S)
    items = re.findall(r"^- \[([ x])\] #\d+ ?(.*)$", m.group(1), re.M) if m else []
    return [{"text": text.strip(), "done": mark == "x"} for mark, text in items]


def _tagged(labels: list[str], prefix: str, upper: bool = False) -> str | None:
    found = [lab[len(prefix) :] for lab in labels if lab.startswith(prefix)]
    return (found[0].upper() if upper else found[0]) if found else None


def normalize(meta: dict, body: str, *, archived: bool = False, draft: bool = False) -> dict:
    labels = list(meta["labels"])
    priority = str(meta.get("priority", "")).lower()
    return {
        "id": meta["id"],
        "title": meta.get("title", ""),
        "status": "To Do" if draft else meta.get("status", "To Do"),
        "lane": _tagged(labels, "lane-"),
        "labels": labels,
        "milestone": meta.get("milestone") or None,
        "dependencies": list(meta["dependencies"]),
        "priority": priority if priority in PRIORITIES else None,
        "size": _tagged(labels, "size-", upper=True),
        "criteria": _criteria(body),
        "body": body.lstrip("\n"),
        "archived": archived,
        "draft": draft,
    }


def _files(root: Path, include_drafts: bool):
    for folder in FOLDERS + (("drafts",) if include_drafts else ()):
        for path in sorted((root / "backlog" / folder).glob("*.md")):
            yield folder, path


def load(root: Path, *, include_drafts: bool = False) -> dict[str, dict]:
    """Task id (upper case) -> normalized task, archived tasks flagged; drafts only on request."""
    tasks = {}
    for folder, path in _files(root, include_drafts):
        parsed = _frontmatter(path.read_text(encoding="utf-8"))
        if parsed and "id" in parsed[0]:
            meta, body = parsed
            task = normalize(
                meta, body, archived=folder == "archive/tasks", draft=folder == "drafts"
            )
            tasks[task["id"].upper()] = task
    return tasks


def milestones(root: Path) -> list[dict]:
    """Milestones (id m-N, title) from backlog/milestones/."""
    out = []
    for path in sorted((root / "backlog/milestones").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        m = re.search(r"^id: (\S+)$", text, re.M)
        if m:
            title = re.search(r"^title: ['\"]?(.*?)['\"]?$", text, re.M)
            out.append({"id": m.group(1), "title": title.group(1) if title else m.group(1)})
    return out


def validate(root: Path) -> list[str]:
    """Problems core cannot see: unreadable task files, statuses outside the fixed set."""
    out = []
    for _folder, path in _files(root, include_drafts=False):
        parsed = _frontmatter(path.read_text(encoding="utf-8"))
        rel = path.relative_to(root).as_posix()
        if not parsed or "id" not in parsed[0]:
            out.append(f"{rel}: no frontmatter with an id (Backlog.md cannot read it)")
        elif parsed[0].get("status", "To Do") not in STATUSES:
            out.append(f"{rel}: status {parsed[0]['status']!r} is not one of {', '.join(STATUSES)}")
    return out


def field_warnings(root: Path) -> list[str]:
    out = []
    for folder, path in _files(root, include_drafts=False):
        parsed = _frontmatter(path.read_text(encoding="utf-8"))
        if folder != "archive/tasks" and parsed and "id" in parsed[0]:
            out.extend(task_fields.warnings(parsed[0]))
    return out


# --- creating: the lock and the roadmap id reservation ---


def title_from(args: list[str]) -> str | None:
    """Backlog's create options take one value except these boolean flags."""
    flags = {"--plain", "--draft", "--no-dod-defaults"}
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            return args[index + 1] if index + 1 < len(args) else None
        if not arg.startswith("-"):
            return arg
        index += 1 if arg in flags or "=" in arg else 2
    return None


@contextlib.contextmanager
def create_lock(root: Path):
    # Atomic mkdir works on every supported OS. Keep the lock through the CLI write;
    # locking only the lookup would let two callers both accept the same id.
    lock = root / "backlog" / LOCK
    deadline = time.monotonic() + 60
    while True:
        try:
            lock.mkdir()
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"task create lock is busy: {lock.name}") from None
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.rmdir()


@contextlib.contextmanager
def reserve(root: Path, rid: str):
    """Hold the create lock while no task (drafts and archived included) uses roadmap id `rid`."""
    with create_lock(root):
        owners = [
            t["id"]
            for t in load(root, include_drafts=True).values()
            if roadmap_id(t["title"]) == rid
        ]
        if owners:
            raise Failure(f"roadmap id {rid} is already used by {', '.join(owners)}")
        yield


def create(args: list[str], root: Path, run) -> int:
    """`backlog task create <args>` through `run` (the CLI call), with the roadmap id reserved."""
    title = title_from(args)
    if title is None:
        print("task create requires an explicit title with a roadmap id", file=sys.stderr)
        return 1
    rid = roadmap_id(title)
    if rid is None:
        print("task create title must start with a roadmap id, e.g. [EN-075]", file=sys.stderr)
        return 1
    try:
        with reserve(root, rid):
            return run()
    except (TimeoutError, Failure) as error:
        print(str(error), file=sys.stderr)
        return 1


# --- the Backlog.md CLI ---


def cli(cfg: config.Config) -> list[str] | None:
    """The Backlog.md command line at the pinned version, or None without npx."""
    if os.environ.get("RAVDO_BACKLOG_CLI"):
        return shlex.split(os.environ["RAVDO_BACKLOG_CLI"])
    npx = shutil.which("npx")
    return [npx, "--yes", f"backlog.md@{cfg.get('board', 'backlog_version')}"] if npx else None


def passthrough(cfg: config.Config, extra: list[str], stdin=None) -> int:
    """`ravdo backlog <extra>`: the Backlog.md CLI, with task create guarded by the reservation."""
    command = cli(cfg)
    if command is None:
        print("ravdo: npx (Node.js) is required for the backlog CLI", file=sys.stderr)
        return 1

    def run() -> int:
        return subprocess.call([*command, *extra], cwd=cfg.workflow, stdin=stdin)

    if extra[:2] == ["task", "create"] and not any(f in extra[2:] for f in ("-h", "--help")):
        extra = [*extra[:2], *task_fields.create_args(extra[2:])]
        return create(extra[2:], cfg.workflow, run)
    result = run()
    statuses = task_fields.values(extra[2:], "-s", "--status")
    if (
        result == 0
        and extra[:2] == ["task", "edit"]
        and statuses
        and statuses[-1].lower() == "done"
    ):
        for task_id in task_fields.values(extra[2:], ""):
            task = _get(cfg.workflow, task_id)
            task_fields.warn_done(task)
            _remind_telemetry(cfg, task["id"])
    return result


def _cli_run(cfg: config.Config, args: list[str]) -> str:
    command = cli(cfg)
    if command is None:
        raise Failure("npx (Node.js) is required for the backlog CLI")
    done = subprocess.run(
        [*command, *args], cwd=cfg.workflow, capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise Failure(
            f"backlog {' '.join(args[:2])} failed: {(done.stderr or done.stdout).strip()}"
        )
    return done.stdout.strip()


def task_path(root: Path, task_id: str) -> str | None:
    """The task file's path relative to the project root (posix), or None."""
    for _folder, path in _files(root, include_drafts=True):
        parsed = _frontmatter(path.read_text(encoding="utf-8"))
        if parsed and str(parsed[0].get("id", "")).upper() == task_id.upper():
            return path.relative_to(root).as_posix()
    return None


def _get(root: Path, task_id: str) -> dict:
    task = load(root, include_drafts=True).get(task_id.upper())
    if task is None:
        raise Failure(f"no task {task_id}")
    return task


def create_task(cfg: config.Config, payload: dict) -> dict:
    title = str(payload.get("title", ""))
    rid = roadmap_id(title)
    if rid is None:
        raise Failure("title must start with a roadmap id, e.g. [EN-075]")
    status = payload.get("status", "To Do")
    if status not in STATUSES:
        raise Failure(f"unknown status {status!r}")
    args = ["task", "create", title, "--plain", "-s", status]
    pairs = (
        ("-l", ",".join(payload.get("labels", []))),
        ("-m", payload.get("milestone")),
        ("--dep", ",".join(payload.get("dependencies", []))),
        ("--priority", payload.get("priority") or task_fields.priority(payload.get("labels", []))),
        ("--type", payload.get("type")),
        ("-d", payload.get("body")),
    )
    args += [x for flag, value in pairs if value for x in (flag, value)]
    args += [x for c in payload.get("criteria", []) for x in ("--ac", c)]
    try:
        with reserve(cfg.workflow, rid):
            _cli_run(cfg, args)
    except TimeoutError as error:
        raise Failure(str(error)) from None
    made = [t for t in load(cfg.workflow).values() if roadmap_id(t["title"]) == rid]
    if not made:
        raise Failure(f"backlog task create reported success but no task has {rid}")
    return made[0]


def update_status(cfg: config.Config, task_id: str, status: str) -> dict:
    if status not in STATUSES:
        raise Failure(f"unknown status {status!r}; use one of {', '.join(STATUSES)}")
    task = _get(cfg.workflow, task_id)
    _cli_run(cfg, ["task", "edit", task["id"], "-s", status])
    updated = _get(cfg.workflow, task_id)
    if status == "Done":
        task_fields.warn_done(updated)
        _remind_telemetry(cfg, updated["id"])
    return updated


def _remind_telemetry(cfg: config.Config, task_id: str) -> None:
    # Imported here: telemetry imports board_backend, which imports this module.
    from .telemetry import prompt

    prompt.remind(cfg, task_id)


# --- records and scaffold ---


def _wanted(root: Path, records: list[dict]) -> dict[Path, Path]:
    out = {}
    for rec in records:
        if rec.get("kind") in LINK_DIRS:
            slug = re.sub(r"[^A-Za-z0-9 ._-]+", "", rec["title"]).strip()
            out[root / LINK_DIRS[rec["kind"]] / f"{rec['id']} - {slug}.md"] = root / rec["path"]
    return out


def records_sync(root: Path, records: list[dict], check: bool, missing_only: bool = False) -> dict:
    """Relative symlinks to each record in backlog/decisions (ADR, CDR) or backlog/docs (CIR).

    Git ignores them (record_links.py), so a clone has none and a missing one is no problem. Only
    links with ravdo's own names are changed or reported: a real file, or a link of the user's, is
    left alone. With missing_only nothing that exists is touched, and a folder that cannot be
    written is not mentioned."""
    wanted = _wanted(root, records)
    found = [
        path
        for folder in record_links.FOLDERS
        for path in sorted((root / folder).glob("*"))
        if record_links.matches(path.relative_to(root).as_posix())
    ]
    if check:
        return {"problems": _link_problems(root, wanted, found)}
    changes = 0
    try:
        for link in found:
            if not missing_only and link.is_symlink() and link not in wanted:
                link.unlink(missing_ok=True)
                changes += 1
        for link, target in wanted.items():
            if link.is_symlink():
                if missing_only or link.resolve() == target.resolve():
                    continue
                link.unlink(missing_ok=True)
            elif link.exists():
                continue
            link.parent.mkdir(parents=True, exist_ok=True)
            up = Path(*[".."] * len(link.parent.relative_to(root).parts))
            with contextlib.suppress(FileExistsError):  # another ravdo command made it just now
                link.symlink_to(up / target.relative_to(root))
                changes += 1
    except OSError as error:
        if error.errno not in (errno.EACCES, errno.EPERM, errno.EROFS):
            raise
        if not missing_only:
            print(f"ravdo: warning: record links not written: {error}", file=sys.stderr)
    return {"changes": changes}


def _link_problems(root: Path, wanted: dict[Path, Path], found: list[Path]) -> list[str]:
    fix = "(run: .ravdo/ravdo records sync)"
    out = [
        f"stale Backlog link {path.relative_to(root).as_posix()} {fix}"
        for path in found
        if path.is_symlink() and (path not in wanted or path.resolve() != wanted[path].resolve())
    ]
    files = [path.relative_to(root).as_posix() for path in found if not path.is_symlink()]
    if files:  # one that git tracks is in no danger
        known = record_links.git(root, "ls-files", "-z", "--", *record_links.FOLDERS).split("\0")
        out += [
            f"{name} has a name that ravdo keeps for its own links, so git ignores it; rename it"
            for name in files
            if name not in known
        ]
    return out


def scaffold(root: Path, name: str, prefix: str) -> list[str]:
    """backlog/config.yml, the starter milestones and the record link folders. Never overwrites, and
    skips a starter milestone whose id an existing milestone already has."""
    files = {
        "backlog/config.yml": blocks.render(
            (TEMPLATES / "config.yml").read_text(encoding="utf-8"),
            name=name,
            prefix_lower=prefix.lower(),
        )
    }
    taken = {m["id"] for m in milestones(root)}
    for path in sorted((TEMPLATES / "milestones").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        found = re.search(r"^id: (\S+)$", text, re.M)
        if not found or found.group(1) not in taken:
            files[f"backlog/milestones/{path.name}"] = text
    created = []
    for rel, text in files.items():
        if not (root / rel).exists():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
            created.append(rel)
    for folder in set(LINK_DIRS.values()):
        (root / folder).mkdir(parents=True, exist_ok=True)
    return created


# --- the verbs ---


def handle(
    cfg: config.Config, verb: str, args: list[str], payload: dict | None
) -> tuple[int, dict]:
    """One verb: (0, result) or (1, {"error": message})."""
    root, payload = cfg.workflow, payload or {}
    try:
        if verb == "capabilities":
            return 0, {
                "protocol": 1,
                "name": NAME,
                "verbs": [*VERBS, "init", "snapshot", "types"],
                "passthrough": True,
                "paths": ["backlog"],
            }
        if verb == "list":
            return 0, {"tasks": list(load(root, include_drafts="--drafts" in args).values())}
        if verb == "get" and len(args) == 1:
            return 0, {"task": _get(root, args[0]), "path": task_path(root, args[0])}
        if verb == "create":
            return 0, {"task": create_task(cfg, payload)}
        if verb == "update-status" and len(args) == 2:
            return 0, {"task": update_status(cfg, *args)}
        if verb == "snapshot":
            return 0, {
                "tasks": list(load(root).values()),
                "milestones": milestones(root),
                "problems": validate(root),
                "warnings": field_warnings(root),
            }
        if verb == "validate":
            return 0, {"problems": validate(root), "warnings": field_warnings(root)}
        if verb == "milestones":
            return 0, {"milestones": milestones(root)}
        if verb == "types":
            listed = _cli_run(cfg, ["config", "get", "types"])
            return 0, {"types": [t.strip() for t in listed.split(",") if t.strip()]}
        if verb == "records-sync":
            rows, only = payload.get("records", []), "--missing" in args
            return 0, records_sync(root, rows, "--check" in args, only)
        if verb == "init":
            return 0, {
                "created": scaffold(root, payload.get("name", ""), payload.get("prefix", "AB"))
            }
    except Failure as error:
        return 1, {"error": str(error)}
    return 1, {"error": f"unknown verb or arguments: {' '.join([verb, *args])}"}


def protocol_main(argv: list[str]) -> int:
    """The executable form: `ravdo-board-backlog-md <verb> [args]`, JSON on stdin and stdout."""
    if os.environ.get("RAVDO_ROOT") and os.environ.get("RAVDO_CONFIG"):
        with open(os.environ["RAVDO_CONFIG"], encoding="utf-8") as fh:
            cfg = config.from_protocol(json.load(fh))
    else:  # started by hand, not by ravdo
        try:
            code, root = config.locate() or (Path.cwd(), Path.cwd())
        except config.LinkError as error:
            print(json.dumps({"error": str(error), "code": "unavailable"}))
            return 1
        cfg = config.Config(code, config.of(root).data, root)
    verb, args = (argv[0], argv[1:]) if argv else ("", [])
    if verb == "cli":
        return passthrough(cfg, args)
    try:
        payload = json.loads(sys.stdin.read() or "{}") if verb in PAYLOAD_VERBS else None
        if payload is not None and not isinstance(payload, dict):
            raise ValueError("stdin must be one JSON object")
    except ValueError as error:
        print(json.dumps({"error": f"stdin is not valid JSON: {error}", "code": "invalid-input"}))
        return 1
    rc, out = handle(cfg, verb, args, payload)
    print(json.dumps(out))
    return rc
