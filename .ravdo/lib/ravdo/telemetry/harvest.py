"""Turn this project's session logs into attempt records, and fold git into outcomes."""

import hashlib
import re
from datetime import datetime

from . import sources, store
from .settings import Settings, git, label

COORDINATOR = "coordinator"  # the `source` of records for slices without a worker

SIGNALS = {
    "check_full": bool,
    "corrections": int,
    "accepted": bool,
    "escalated_to": str,
    "regression": bool,
}


def seconds(a: str, b: str) -> int:
    try:
        fmt = lambda s: datetime.fromisoformat(s.replace("Z", "+00:00"))  # noqa: E731
        return max(int((fmt(b) - fmt(a)).total_seconds()), 0)
    except ValueError:
        return 0


def diff_shape(cfg: Settings, branch: str) -> dict:
    """Subsystem names and a hotspot count for the branch; path names themselves are dropped."""
    out = git(cfg.root, "diff", "--name-only", f"{cfg.base_branch}...{branch}")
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


def attempt_record(cfg: Settings, sess: sources.Session) -> dict:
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
        "duration_s": seconds(sess.started, sess.ended),
        "turns": sess.turns,
        "tokens": sess.tokens,
    }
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


def git_outcomes(cfg: Settings, db: store.AdapterStore, task: str) -> None:
    """accepted=true when the base branch has this task's merge or done commit subject."""
    if db.load(store.OUTCOMES).get(f"{task}:accepted", {}).get("source") == "manual":
        return
    subjects = git(cfg.root, "log", cfg.base_branch, "--format=%s").splitlines()
    pats = [
        re.compile(p.replace("{id}", re.escape(task)), re.I) for p in (cfg.merge_re, cfg.done_re)
    ]
    if any(p.search(s) for p in pats for s in subjects):
        db.append(store.OUTCOMES, outcome_record(task, "accepted", True, "git"))


def outcome_record(task: str, signal: str, value, source: str = "manual") -> dict:
    return {
        "id": f"{task}:{signal}",
        "kind": "outcome",
        "task": task,
        "signal": signal,
        "value": value,
        "source": source,
        "at": store.now(),
    }


def run(
    cfg: Settings, db: store.AdapterStore, task: str | None, claude=None, codex=None
) -> tuple[int, int, int]:
    """Harvest a task (all when None). Returns (sessions seen, records written, lines skipped)."""
    seen = written = skipped = 0
    tasks: set[str] = set()
    for sess in sources.sessions(cfg.owns, claude, codex):
        rec = attempt_record(cfg, sess)
        if task and rec["task"] != task:
            continue
        seen += 1
        skipped += sess.skipped
        written += db.append(store.ATTEMPTS, rec)
        if rec["task"]:
            tasks.add(rec["task"])
    for t in sorted(tasks):
        git_outcomes(cfg, db, t)
    return seen, written, skipped


def parse_value(signal: str, raw: str):
    kind = SIGNALS[signal]
    if kind is bool:
        if raw.lower() in ("true", "yes", "1"):
            return True
        if raw.lower() in ("false", "no", "0"):
            return False
        raise ValueError(f"{signal} takes true or false")
    if kind is int:
        if not raw.isdigit():
            raise ValueError(f"{signal} takes a whole number")
        return int(raw)
    if label(raw) == "unknown":
        raise ValueError(f"{signal} takes a short model name")
    return raw
