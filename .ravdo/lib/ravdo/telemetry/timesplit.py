"""Split an attempt's wall time into model, check/test, other tools and idle (RV-30).

A turn is active from its prompt to the last model reply or tool result before the next
prompt. Everything between turns is idle: waiting for input, a resumed conversation's gap, and
the tail after the handoff while hooks and status lines keep logging. Tool calls pair by id,
are clipped to their turn and merged, so parallel calls count once; a call without a result
ends at the next logged event. Check/test time is where the task's timed command runs overlap
those calls, other tools is the rest of the calls, and model time is the residual, so
model_s + check_s + tools_s + idle_s == wall_s and duration_s is the active (non-idle) part.
"""

from bisect import bisect_right
from datetime import datetime


def epoch(ts) -> float | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def union(spans) -> list[tuple[float, float]]:
    out: list[list[float]] = []
    for a, b in sorted(s for s in spans if s[1] >= s[0]):
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def length(spans) -> float:
    return sum(b - a for a, b in spans)


def intersect(xs, ys) -> list[tuple[float, float]]:
    xs, ys, out, i, j = union(xs), union(ys), [], 0, 0
    while i < len(xs) and j < len(ys):
        a, b = max(xs[i][0], ys[j][0]), min(xs[i][1], ys[j][1])
        if a < b:
            out.append((a, b))
        if xs[i][1] < ys[j][1]:
            i += 1
        else:
            j += 1
    return out


def turns(prompts: list[float], work: list[float]) -> list[tuple[float, float]]:
    """Each prompt opens a turn that lasts to the last work event before the next prompt."""
    spans, cur = [], None
    for t, is_work in sorted([(t, 0) for t in prompts] + [(t, 1) for t in work]):
        if not is_work or cur is None:
            if cur:
                spans.append(tuple(cur))
            cur = [t, t]
        else:
            cur[1] = t
    if cur:
        spans.append(tuple(cur))
    return union(spans)


def tool_spans(calls: dict, events: list[float], active) -> list[tuple[float, float]]:
    out = []
    for starts, ends in calls.values():
        begun = [t for t in map(epoch, starts) if t is not None]
        if not begun:
            continue
        s = min(begun)
        done = [t for t in map(epoch, ends) if t is not None and t >= s]
        nxt = bisect_right(events, s)
        e = min(done) if done else (events[nxt] if nxt < len(events) else s)
        turn = next((b for a, b in active if a <= s <= b), None)
        if turn is not None:
            out.append((s, min(e, turn)))
    return union(out)


def runs(timings: dict, task: str) -> list[tuple[float, float]]:
    """The task's timed command runs as (start, end): a timing is recorded when its run ends."""
    out = []
    for rec in timings.values():
        end, secs = epoch(rec.get("at")), rec.get("seconds")
        if rec.get("task") != task or end is None or isinstance(secs, bool):
            continue
        if isinstance(secs, int | float) and secs >= 0:
            out.append((end - secs, end))
    return sorted(out)


def split(sess, command_runs) -> dict:
    """duration_s, wall_s, the time object and, when the provider logs it, active_s."""
    start, end = epoch(sess.started), epoch(sess.ended)
    wall = max(int(end - start), 0) if start is not None and end is not None else 0
    prompts = [t for t in map(epoch, sess.prompts) if t is not None]
    work = [t for t in map(epoch, sess.work) if t is not None]
    active = turns(prompts, work)
    tools = tool_spans(sess.calls, sorted(prompts + work), active)
    act = min(round(length(active)), wall)
    tool = min(round(length(tools)), act)
    check = min(round(length(intersect(tools, command_runs))), tool)
    out = {
        "duration_s": act,
        "wall_s": wall,
        "time": {
            "model_s": act - tool,
            "check_s": check,
            "tools_s": tool - check,
            "idle_s": wall - act,
        },
    }
    if sess.api_ms is not None:
        out["active_s"] = round(sess.api_ms / 1000)
    return out
