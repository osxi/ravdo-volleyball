"""Turn this project's session logs into attempt records, and fold git into outcomes."""

import hashlib
import re

from . import derive, sources, store, timesplit
from .derive import COORDINATOR, outcome_record
from .settings import Settings, git, label

COMMIT = re.compile(r"^[0-9a-f]{7,40}$")

SIGNALS = {
    "check_full": bool,
    "check_failures": int,
    "corrections": int,
    "accepted": bool,
    "escalated_to": str,
    "regression": bool,
    "handoff_complete": bool,
    "merged": "commit",
    "human_intervention": bool,
}
NOTE_MAX = 200
NOTE_BAD = re.compile(r"[/\\~@]")  # paths and addresses stay out of the store


def diff_shape(cfg: Settings, branch: str) -> dict:
    """Subsystem names and a hotspot count for the branch; path names themselves are dropped."""
    base = cfg.base_branch  # without one, "...branch" would compare with HEAD
    out = git(cfg.root, "diff", "--name-only", f"{base}...{branch}") if base else ""
    files = [f for f in out.splitlines() if f]
    names = sorted(
        n
        for n, prefixes in cfg.subsystems.items()
        if any(f.startswith(tuple(prefixes)) for f in files)
    )
    return {
        "subsystems": [label(n) for n in names],
        "hotspots_touched": sum(f in cfg.hotspots for f in files),
    }


def merge_advisor(advisor: dict) -> dict:
    """Advisor tokens keyed by a safe model label; unsafe names fold into 'unknown'."""
    out: dict[str, dict] = {}
    for model, counts in advisor.items():
        into = out.setdefault(label(model), dict.fromkeys(sources.TOKEN_KEYS, 0))
        for key in sources.TOKEN_KEYS:
            into[key] += counts.get(key, 0)
    return out


def attempt_record(cfg: Settings, sess: sources.Session, timings: dict | None = None) -> dict:
    task = cfg.task_from_branch(sess.branch)
    # A session id is hashed so the store never carries the provider's own identifiers.
    digest = hashlib.sha256(f"{sess.provider}:{sess.session_id}".encode()).hexdigest()[:16]
    rec = {
        "id": f"{sess.provider}:{digest}",
        "kind": "attempt",
        "provider": sess.provider,
        "task": task,
        "model": label(sess.model),
        "effort": label(sess.effort),
        "started": sess.started,
        "ended": sess.ended,
        "turns": sess.turns,
        "tokens": sess.tokens,
        "role": cfg.role(sess.cwd, sess.branch),
    }
    if sess.quota:  # only providers that log plan limits
        rec["quota"] = [
            {"window_minutes": m, "used_percent": sess.quota[m]} for m in sorted(sess.quota)
        ]
    # duration_s is active time (wall_s minus idle_s); wall_s is first-to-last timestamp.
    rec.update(timesplit.split(sess, timesplit.runs(timings or {}, task) if task else []))
    if sess.context:  # absent when the log has no per-request usage
        rec["context"] = sess.context
    if sess.advisor:  # absent for sessions without /advisor, so their records are unchanged
        rec["advisor"] = merge_advisor(sess.advisor)
    rec.update(cfg.task_meta(task) if task else {"category": "unknown", "size": "unknown"})
    rec.update(diff_shape(cfg, sess.branch) if task else {"subsystems": [], "hotspots_touched": 0})
    return rec


def coordinator_attempt(cfg: Settings, task: str, secs: int | None) -> dict:
    """The attempt for a slice the coordinator did itself on the base branch (no session log)."""
    rec = {
        "id": f"coordinator:{task}",
        "kind": "attempt",
        "provider": "coordinator",
        "source": COORDINATOR,
        "task": task,
        "subsystems": [],
        "hotspots_touched": 0,
    }
    if secs is not None:
        rec["duration_s"] = secs
    rec.update(cfg.task_meta(task))
    return rec


def coordinator_run(
    cfg: Settings, db: store.AdapterStore, task: str, secs: int | None = None
) -> None:
    """Record the attempt, and acceptance unless an accepted outcome already exists."""
    db.append(store.ATTEMPTS, coordinator_attempt(cfg, task, secs))
    if f"{task}:accepted" not in db.load(store.OUTCOMES):
        db.append(store.OUTCOMES, outcome_record(task, "accepted", True, COORDINATOR))


def timing_copy(rec: dict) -> dict | None:
    """The known fields of a timing record read from a checkout, or None when unusable."""
    rid, secs, task = rec["id"], rec.get("seconds"), rec.get("task")
    if rec.get("kind") != "timing" or len(rid) > NOTE_MAX or NOTE_BAD.search(rid):
        return None
    if type(secs) not in (int, float) or not 0 <= secs < float("inf"):
        return None
    return {
        "id": rid,
        "kind": "timing",
        "name": label(rec.get("name")),
        "seconds": secs,
        "ok": rec.get("ok") is True,
        "full": rec.get("full") is True,
        "task": None if task is None else label(task),
        "at": label(rec.get("at")),
    }


def gather_timings(cfg: Settings, db: store.AdapterStore, task: str | None) -> int:
    """Import the timing records each checkout wrote to its own telemetry/ (all tasks when
    None). A record id already stored is never written again. Returns the number imported.
    With a separate workflow folder no checkout has a telemetry/ of its own: nothing to import."""
    if cfg.project.linked:
        return 0
    known = set(db.load(store.TIMINGS))
    count = 0
    for root in cfg.task_checkouts():
        try:
            found = store.Store(root).load(store.TIMINGS)
        except UnicodeError:
            continue
        for rid, raw in found.items():
            rec = None if rid in known else timing_copy(raw)
            if rec and (task is None or rec["task"] == task):
                count += db.append(store.TIMINGS, rec)
                known.add(rid)
    return count


def run(
    cfg: Settings, db: store.AdapterStore, task: str | None, claude=None, codex=None
) -> tuple[int, int, int]:
    """Harvest a task (all when None). Returns (sessions seen, records written, lines skipped)."""
    seen = written = skipped = 0
    tasks: set[str] = set()
    timings = db.load(store.TIMINGS)
    for sess in sources.sessions(cfg.owns, claude, codex, cfg.owns_removed, cfg.branch_of):
        rec = attempt_record(cfg, sess, timings)
        if task and rec["task"] != task:
            continue
        seen += 1
        skipped += sess.skipped
        written += db.append(store.ATTEMPTS, rec)
        if rec["task"]:
            tasks.add(rec["task"])
    # Derive from git even when no session is seen any more (the worktree is gone by then),
    # and for every stored task: a later fix on the base branch can belong to an older one.
    if task:
        tasks.add(task)
    for name in (store.ATTEMPTS, store.OUTCOMES):
        tasks.update(r["task"] for r in db.load(name).values() if r.get("task"))
    derive.run(cfg, db, tasks)
    return seen, written, skipped


def parse_value(signal: str, raw: str):
    kind = SIGNALS[signal]
    if kind is bool:
        if raw.lower() in ("true", "yes", "1"):
            return True
        if raw.lower() in ("false", "no", "0"):
            return False
        raise ValueError(f"{signal} takes true or false")
    if kind == "commit":
        if not COMMIT.match(raw.lower()):
            raise ValueError(f"{signal} takes a commit id (7 to 40 hex digits)")
        return raw.lower()
    if kind is int:
        if not raw.isdigit():
            raise ValueError(f"{signal} takes a whole number")
        return int(raw)
    if label(raw) == "unknown":
        raise ValueError(f"{signal} takes a short model name")
    return raw


def parse_flags(signal: str, value, flags: list[str]) -> dict:
    """--attempt N, --note TEXT and --jobs a,b (failed jobs, only with check_full false)."""
    out: dict = {}
    if len(flags) % 2:
        raise ValueError("each of --attempt, --note and --jobs takes a value")
    for flag, raw in zip(flags[::2], flags[1::2], strict=True):
        name = flag.removeprefix("--")
        if name not in ("attempt", "note", "jobs") or not flag.startswith("--") or name in out:
            raise ValueError(f"unknown or repeated flag {flag!r}")
        if name == "attempt":
            if not raw.isdigit() or int(raw) < 1:
                raise ValueError("--attempt takes a whole number from 1")
            out[name] = int(raw)
        elif name == "note":
            if (
                not raw.strip()
                or len(raw) > NOTE_MAX
                or NOTE_BAD.search(raw)
                or not raw.isprintable()
            ):
                raise ValueError(f"--note takes up to {NOTE_MAX} plain characters, no paths")
            out[name] = raw.strip()
        else:
            if (signal, value) != ("check_full", False):
                raise ValueError("--jobs goes only with check_full false")
            jobs = [j.strip() for j in raw.split(",")]
            if not all(jobs) or any(label(j) != j for j in jobs):
                raise ValueError("--jobs takes comma-separated job names")
            out[name] = jobs
    return out
