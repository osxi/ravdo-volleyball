"""Read-only parsers for Claude and Codex session logs.

Each parser keeps a whitelist of scalar facts (cwd for filtering, branch, model, effort,
token counts, timestamps). Prompt text, tool inputs and outputs, paths and account ids are
never copied out; the cwd is returned only so the caller can filter, and is not stored.
Formats are undocumented: unknown shapes are skipped and counted, never fatal.
"""

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

TOKEN_KEYS = ("input", "output", "cache_read", "cache_write", "cache_write_long")


@dataclass
class Session:
    provider: str
    session_id: str
    cwd: str = ""
    branch: str = ""
    model: str = "unknown"
    effort: str = "unknown"
    started: str = ""
    ended: str = ""
    turns: int = 0
    tokens: dict = field(default_factory=lambda: dict.fromkeys(TOKEN_KEYS, 0))
    skipped: int = 0
    # Tokens of /advisor calls by the advisor's model; the top-level usage excludes them.
    advisor: dict = field(default_factory=dict)


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def codex_dir() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"


def records(path: Path):
    """Parsed dict lines of a JSONL file plus a count of lines that were not usable."""
    bad = 0
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    obj = json.loads(line)
                except ValueError:
                    bad += 1
                    continue
                if isinstance(obj, dict):
                    yield obj
                else:
                    bad += 1
    except OSError:
        bad += 1
    yield {"__bad__": bad}


def num(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def cache_writes(usage: dict) -> dict:
    """Keep TTL buckets disjoint; aggregate-only logs retain the short-rate fallback."""
    creation = usage.get("cache_creation")
    creation = creation if isinstance(creation, dict) else {}
    long = num(creation.get("ephemeral_1h_input_tokens"))
    short = (
        num(creation.get("ephemeral_5m_input_tokens"))
        if "ephemeral_5m_input_tokens" in creation
        else max(num(usage.get("cache_creation_input_tokens")) - long, 0)
    )
    return {"cache_write": short, "cache_write_long": long}


def add_advisor(sess: Session, usage: dict) -> None:
    """Add the advisor_message iterations of one message's usage, per advisor model."""
    iterations = usage.get("iterations")
    for it in iterations if isinstance(iterations, list) else []:
        if not isinstance(it, dict) or it.get("type") != "advisor_message":
            continue
        counts = {
            "input": num(it.get("input_tokens")),
            "output": num(it.get("output_tokens")),
            "cache_read": num(it.get("cache_read_input_tokens")),
            **cache_writes(it),
        }
        if not any(counts.values()):
            continue
        model = it.get("model")
        into = sess.advisor.setdefault(model if isinstance(model, str) else "unknown", {})
        for key, value in counts.items():
            into[key] = into.get(key, 0) + value


def stamp(sess: Session, ts) -> None:
    if isinstance(ts, str) and ts:
        sess.started = min(sess.started or ts, ts)
        sess.ended = max(sess.ended, ts)


def peek_cwd(path: Path, limit: int = 40) -> str:
    """The first cwd in the head of a log, a cheap pre-filter before a full parse."""
    for i, obj in enumerate(records(path)):
        if i >= limit:
            break
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        cwd = obj.get("cwd") or payload.get("cwd")
        if isinstance(cwd, str) and cwd:
            return cwd
    return ""


def parse_claude(path: Path) -> Session:
    sess = Session("claude", path.stem)
    models: Counter = Counter()
    last_usage: dict[str, dict] = {}  # message id -> usage; streamed duplicates collapse
    efforts: Counter = Counter()
    for n, obj in enumerate(records(path)):
        if "__bad__" in obj:
            sess.skipped += obj["__bad__"]
            continue
        sess.cwd = sess.cwd or (obj["cwd"] if isinstance(obj.get("cwd"), str) else "")
        if isinstance(obj.get("gitBranch"), str) and obj["gitBranch"] not in ("", "HEAD"):
            sess.branch = sess.branch or obj["gitBranch"]
        stamp(sess, obj.get("timestamp"))
        for key in ("effort", "effortLevel", "reasoningEffort"):
            if isinstance(obj.get(key), str):
                efforts[obj[key]] += 1
        msg = obj.get("message")
        if obj.get("type") == "user" and isinstance(msg, dict) and msg.get("role") == "user":
            if not obj.get("isMeta") and not obj.get("toolUseResult"):
                sess.turns += 1
        if obj.get("type") != "assistant" or not isinstance(msg, dict):
            continue
        model = msg.get("model")
        if isinstance(model, str) and not model.startswith("<"):
            models[model] += 1
        usage = msg.get("usage")
        if isinstance(usage, dict):
            last_usage[str(msg.get("id") or f"line{n}")] = usage
    for usage in last_usage.values():
        add_advisor(sess, usage)
        sess.tokens["input"] += num(usage.get("input_tokens"))
        sess.tokens["output"] += num(usage.get("output_tokens"))
        sess.tokens["cache_read"] += num(usage.get("cache_read_input_tokens"))
        for key, value in cache_writes(usage).items():
            sess.tokens[key] += value
    sess.model = models.most_common(1)[0][0] if models else "unknown"
    sess.effort = efforts.most_common(1)[0][0] if efforts else "unknown"
    return sess


def parse_codex(path: Path) -> Session:
    sess = Session("codex", path.stem)
    models: Counter = Counter()
    efforts: Counter = Counter()
    total: dict = {}
    for obj in records(path):
        if "__bad__" in obj:
            sess.skipped += obj["__bad__"]
            continue
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        stamp(sess, obj.get("timestamp"))
        kind = obj.get("type")
        if isinstance(payload.get("cwd"), str):
            sess.cwd = sess.cwd or payload["cwd"]
        if kind == "session_meta":
            git = payload.get("git")
            if isinstance(git, dict) and isinstance(git.get("branch"), str):
                sess.branch = sess.branch or git["branch"]
        elif kind == "turn_context":
            sess.turns += 1
            if isinstance(payload.get("model"), str):
                models[payload["model"]] += 1
            eff = payload.get("effort") or payload.get("reasoning_effort")
            if isinstance(eff, str):
                efforts[eff] += 1
        elif kind == "event_msg" and payload.get("type") == "token_count":
            info = payload.get("info")
            if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
                total = info["total_token_usage"]
    cached = num(total.get("cached_input_tokens"))
    sess.tokens["input"] = max(num(total.get("input_tokens")) - cached, 0)
    sess.tokens["cache_read"] = cached
    sess.tokens["output"] = num(total.get("output_tokens"))
    sess.model = models.most_common(1)[0][0] if models else "unknown"
    sess.effort = efforts.most_common(1)[0][0] if efforts else "unknown"
    return sess


def find_logs(base: Path, pattern: str) -> list[Path]:
    try:
        return sorted(base.glob(pattern))
    except OSError:
        return []


def sessions(owns, claude: Path | None = None, codex: Path | None = None) -> list[Session]:
    """Every session whose cwd satisfies `owns(cwd)`, from both providers."""
    out: list[Session] = []
    for base, pattern, parse in (
        (claude or claude_dir(), "*/*.jsonl", parse_claude),
        (codex or codex_dir(), "**/rollout-*.jsonl", parse_codex),
    ):
        for path in find_logs(base, pattern):
            if owns(peek_cwd(path)):
                out.append(parse(path))
    return out
