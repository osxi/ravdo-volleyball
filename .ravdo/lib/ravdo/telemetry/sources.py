"""Read-only parsers for Claude and Codex session logs.

Each parser keeps a whitelist of scalar facts (cwd for filtering, branch, model, effort,
token counts, timestamps). Prompt text, tool inputs and outputs, paths and account ids are
never copied out; tool call ids only pair a call with its result in memory (timesplit);
the cwd is returned only so the caller can filter, and is not stored.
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
    # Timeline for timesplit: turn starts, model replies and tool results, and call id ->
    # (start stamps, result stamps). In memory only; the store gets durations.
    prompts: list = field(default_factory=list)
    work: list = field(default_factory=list)
    calls: dict = field(default_factory=dict)
    api_ms: int | None = None  # the provider's cumulative API duration, when it logs one
    # Prompt size per model request: peak, avg, requests, cache_read and cache_write (None
    # when the source does not log writes). None when the log has no per-request usage.
    context: dict | None = None
    # Plan quota: window length in minutes -> highest used percent the session logged.
    quota: dict = field(default_factory=dict)


CODEX_CALLS = ("function_call", "custom_tool_call", "local_shell_call")
CODEX_WORK = ("token_count", "agent_message", "agent_reasoning", "item_completed", "task_complete")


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


def context(sizes: list[int], cache_read: int, cache_write: int | None) -> dict | None:
    sizes = [s for s in sizes if s > 0]
    if not sizes:
        return None
    return {
        "peak": max(sizes),
        "avg": round(sum(sizes) / len(sizes)),
        "requests": len(sizes),
        "cache_read": cache_read,
        "cache_write": cache_write,
    }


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


def add_quota(sess: Session, limits) -> None:
    """Keep the peak per window of one Codex `rate_limits` object; only the two numbers."""
    if not isinstance(limits, dict):
        return
    for key in ("primary", "secondary"):
        window = limits.get(key)
        if not isinstance(window, dict):
            continue
        minutes, used = num(window.get("window_minutes")), window.get("used_percent")
        if minutes and type(used) in (int, float) and 0 <= used < float("inf"):
            sess.quota[minutes] = max(sess.quota.get(minutes, 0), used)


def call(sess: Session, cid, ts, result: bool) -> None:
    if isinstance(cid, str) and cid and isinstance(ts, str) and ts:
        sess.calls.setdefault(cid, ([], []))[result].append(ts)


def blocks(msg) -> list[dict]:
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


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


def peek_branch(path: Path, limit: int = 40) -> str:
    """The first recorded git branch in the head of a log (empty when none)."""
    for i, obj in enumerate(records(path)):
        if i >= limit:
            break
        payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else {}
        git = payload.get("git") if isinstance(payload.get("git"), dict) else {}
        for val in (obj.get("gitBranch"), git.get("branch")):
            if isinstance(val, str) and val not in ("", "HEAD"):
                return val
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
        msg, ts = obj.get("message"), obj.get("timestamp")
        if obj.get("type") == "cost-state" and "totalAPIDuration" in obj:
            sess.api_ms = max(sess.api_ms or 0, num(obj["totalAPIDuration"]))
        if obj.get("type") == "user" and isinstance(msg, dict) and msg.get("role") == "user":
            results = [b.get("tool_use_id") for b in blocks(msg) if b.get("type") == "tool_result"]
            if not obj.get("isMeta") and not obj.get("toolUseResult"):
                sess.turns += 1
                if not results:
                    sess.prompts.append(ts)
            if results or obj.get("toolUseResult"):
                sess.work.append(ts)
            for cid in results:
                call(sess, cid, ts, True)
        if obj.get("type") != "assistant" or not isinstance(msg, dict):
            continue
        sess.work.append(ts)
        for b in blocks(msg):
            if b.get("type") == "tool_use":
                call(sess, b.get("id"), ts, False)
        model = msg.get("model")
        if isinstance(model, str) and not model.startswith("<"):
            models[model] += 1
        usage = msg.get("usage")
        if isinstance(usage, dict):
            last_usage[str(msg.get("id") or f"line{n}")] = usage
    sizes, logs_writes = [], False
    for usage in last_usage.values():
        add_advisor(sess, usage)
        writes = cache_writes(usage)
        logs_writes |= "cache_creation_input_tokens" in usage or "cache_creation" in usage
        sizes.append(
            num(usage.get("input_tokens"))
            + num(usage.get("cache_read_input_tokens"))
            + sum(writes.values())
        )
        sess.tokens["input"] += num(usage.get("input_tokens"))
        sess.tokens["output"] += num(usage.get("output_tokens"))
        sess.tokens["cache_read"] += num(usage.get("cache_read_input_tokens"))
        for key, value in writes.items():
            sess.tokens[key] += value
    written = sess.tokens["cache_write"] + sess.tokens["cache_write_long"]
    sess.context = context(sizes, sess.tokens["cache_read"], written if logs_writes else None)
    sess.model = models.most_common(1)[0][0] if models else "unknown"
    sess.effort = efforts.most_common(1)[0][0] if efforts else "unknown"
    return sess


def parse_codex(path: Path) -> Session:
    sess = Session("codex", path.stem)
    models: Counter = Counter()
    efforts: Counter = Counter()
    total: dict = {}
    sizes: list[int] = []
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
            sess.prompts.append(obj.get("timestamp"))
            if isinstance(payload.get("model"), str):
                models[payload["model"]] += 1
            eff = payload.get("effort") or payload.get("reasoning_effort")
            if isinstance(eff, str):
                efforts[eff] += 1
        elif kind == "response_item" and payload.get("role") not in ("user", "developer"):
            sess.work.append(obj.get("timestamp"))
            ptype = str(payload.get("type") or "")
            is_output = ptype.endswith("_output")
            if ptype.removesuffix("_output") in CODEX_CALLS:
                call(sess, payload.get("call_id"), obj.get("timestamp"), is_output)
        if kind == "event_msg" and payload.get("type") in CODEX_WORK:
            sess.work.append(obj.get("timestamp"))
        if kind == "event_msg" and payload.get("type") == "token_count":
            add_quota(sess, payload.get("rate_limits"))
            info = payload.get("info")
            if isinstance(info, dict) and isinstance(info.get("total_token_usage"), dict):
                last = info.get("last_token_usage")
                # A repeated event (same running total) is the same request, counted once.
                if isinstance(last, dict) and info["total_token_usage"] != total:
                    sizes.append(num(last.get("input_tokens")))  # includes cached input
                total = info["total_token_usage"]
    cached = num(total.get("cached_input_tokens"))
    writes = total.get("cache_write_input_tokens")
    written = num(writes)
    # Codex input totals include cache reads and writes; price each bucket once.
    sess.tokens["input"] = max(num(total.get("input_tokens")) - cached - written, 0)
    sess.tokens["cache_read"] = cached
    sess.tokens["cache_write"] = written
    sess.tokens["output"] = num(total.get("output_tokens"))
    sess.context = context(sizes, cached, written if writes is not None else None)
    sess.model = models.most_common(1)[0][0] if models else "unknown"
    sess.effort = efforts.most_common(1)[0][0] if efforts else "unknown"
    return sess


def find_logs(base: Path, pattern: str) -> list[Path]:
    try:
        return sorted(base.glob(pattern))
    except OSError:
        return []


def sessions(
    owns,
    claude: Path | None = None,
    codex: Path | None = None,
    owns_removed=lambda c, b: False,
    branch_of=lambda c: "",
) -> list[Session]:
    """Every session whose cwd satisfies `owns(cwd)`, from both providers. `branch_of(cwd)` names
    the branch of a session that ran on a detached HEAD."""
    out: list[Session] = []
    for base, pattern, parse in (
        (claude or claude_dir(), "*/*.jsonl", parse_claude),
        (codex or codex_dir(), "**/rollout-*.jsonl", parse_codex),
    ):
        for path in find_logs(base, pattern):
            cwd = peek_cwd(path)
            if owns(cwd) or (cwd and owns_removed(cwd, peek_branch(path))):
                sess = parse(path)
                sess.branch = sess.branch or branch_of(sess.cwd)
                out.append(sess)
    return out
