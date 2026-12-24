"""Evidence for human-approved model picks; never launches a worker."""

import argparse
from collections import Counter, defaultdict

from . import harvest, prices, report, share, store

MIN_SLICES = 3


def task_key(rec):
    return (rec.get("tags", {}).get("project", ""), rec.get("task"))


def allowed_model(model, allowed):
    if model in allowed:
        return model
    # Session logs carry versioned ids; launchers accept these family aliases.
    for family in ("opus", "sonnet", "haiku"):
        if family in allowed and str(model).startswith(f"claude-{family}-"):
            return family
    return None


def slices(db, cfg, scope, lane):
    outcomes = defaultdict(dict)
    for rec in db.load(store.OUTCOMES).values():
        if rec.get("signal"):
            outcomes[task_key(rec)][rec["signal"]] = rec.get("value")
    grouped = defaultdict(list)
    tags = share.tags(cfg)
    for rec in db.load(store.ATTEMPTS).values():
        if rec.get("source") == harvest.COORDINATOR:
            continue  # no worker ran, so there is no model choice to learn from
        if scope == "user" and any(
            rec.get("tags", {}).get(k) != tags[k] for k in ("kind", "stack")
        ):
            continue
        model = allowed_model(rec.get("model"), cfg.get("models", "allowed", default=[]))
        key = task_key(rec)
        if not model or not key[1] or "accepted" not in outcomes[key]:
            continue
        if lane and rec.get("lane") != lane:
            continue
        provider, effort = rec.get("provider"), rec.get("effort")
        if provider not in ("claude", "codex") or effort not in (
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
        ):
            continue
        grouped[(key, provider, model, effort)].append(rec)
    return [
        {
            "key": key,
            "candidate": (provider, model, effort),
            "attempts": attempts,
            "outcome": outcomes[key],
            "size": attempts[0].get("size"),
            "category": attempts[0].get("category"),
        }
        for (key, provider, model, effort), attempts in grouped.items()
    ]


def average(values):
    return sum(values) / len(values) if values else None


def metrics(items, rates):
    outs = [s["outcome"] for s in items]
    known = [o for o in outs if "corrections" in o]
    costs = [
        report.group_cost(rates, s["attempts"])
        for s in items
        if all("tokens" in a for a in s["attempts"])
    ]
    priced = [c for c in costs if c != "unknown"]
    # Before RV-385 a failure left at most a `check_full` of false, and no count.
    failures = [
        o.get("check_failures", 1)
        for o in outs
        if "check_failures" in o or o.get("check_full") is False
    ]
    times = [
        sum(a["duration_s"] for a in s["attempts"])
        for s in items
        if all("duration_s" in a for a in s["attempts"])
    ]
    return {
        "first": average([bool(o["accepted"]) and o["corrections"] == 0 for o in known]),
        "first_n": len(known),
        "fixes": average([o["corrections"] for o in known]),
        "check": average([bool(o["check_full"]) for o in outs if "check_full" in o]),
        "check_n": sum("check_full" in o for o in outs),
        "failed": sum(n > 0 for n in failures),
        "failed_n": len(failures),
        "cost": average(priced),
        "cost_n": len(priced),
        "time": average(times) if len(times) == len(items) else None,
        "models": Counter(m for s in items for m in {str(a["model"]) for a in s["attempts"]}),
    }


def rank_key(row):
    m = row[2]
    return (
        tuple(
            float("inf") if m[k] is None else sign * m[k]
            for k, sign in (("first", -1), ("fixes", 1), ("check", -1), ("cost", 1), ("time", 1))
        )
        + row[0]
    )


def ask_first(cfg, model, effort, size):
    tiers = [t for t, m in cfg.get("models", "tiers", default={}).items() if m == model]
    hits = {model, effort, f"{model}-{effort}-on-size-{size}"}
    hits.update(f"{tier}-{effort}-on-size-{size}" for tier in tiers)
    return bool(hits.intersection(cfg.get("models", "ask_first", default=[])))


def guideline(cfg, size):
    tier = {"S": "cheap", "M": "standard", "L": "strong"}[size]
    allowed = cfg.get("models", "allowed", default=[])
    preferred = cfg.get("models", "tiers", tier)
    model = preferred if preferred in allowed else next(iter(allowed), None)
    if model is None:
        return None
    provider = "codex" if model.startswith("gpt-") else "claude"
    return provider, model, {"S": "low", "M": "medium", "L": "high"}[size]


def evidence(scope, count, m, cohort):
    first = (
        "unknown first pass"
        if m["first"] is None
        else (f"{m['first']:.0%} first pass ({m['first_n']} known)")
    )
    fixes = "unknown corrections" if m["fixes"] is None else f"{m['fixes']:.1f} corrections"
    check = (
        "unknown check-full"
        if m["check"] is None
        else (f"{m['check']:.0%} check-full ({m['check_n']} known)")
    )
    failed = (
        f"failed check-full in {m['failed']} of {m['failed_n']} counted slices"
        if m["failed_n"]
        else "check-full failures not recorded"
    )
    cost = "unknown cost" if m["cost"] is None else f"about ${m['cost']:.2f} API-equivalent"
    if 0 < m["cost_n"] < count:
        cost += f" ({m['cost_n']} of {count} slices priced)"
    time = "unknown wall time" if m["time"] is None else f"{m['time'] / 60:.1f} min"
    models = ", ".join(
        f"{name} ({n})" for name, n in sorted(m["models"].items(), key=lambda x: (-x[1], x[0]))
    )
    return (
        f"{scope}: {count} slices, {first}, {fixes}, {check}, {failed}, {cost}, {time}; "
        f"models: {models}; cohort={cohort}"
    )


def main(argv, cfg, db):
    parser = argparse.ArgumentParser(prog="ravdo telemetry suggest")
    parser.add_argument("--size", required=True, type=str.upper, choices=("S", "M", "L"))
    parser.add_argument("--category", required=True, type=str.upper)
    parser.add_argument("--lane")
    parser.add_argument("--scope", choices=("project", "user"), default="project")
    try:
        args = parser.parse_args(argv)
    except SystemExit as err:
        return err.code
    db = share.UserStore(share.home()) if args.scope == "user" else db
    history = slices(db, cfg, args.scope, args.lane)
    cohort, selected = "all", history
    for name, subset in (
        (
            "size+category",
            [s for s in history if s["size"] == args.size and s["category"] == args.category],
        ),
        ("size", [s for s in history if s["size"] == args.size]),
    ):
        if len({s["key"] for s in subset}) >= MIN_SLICES:
            cohort, selected = name, subset
            break
    grouped = defaultdict(list)
    for item in selected:
        grouped[item["candidate"]].append(item)
    rates = prices.models()
    ranked = sorted(
        ((key, len(items), metrics(items, rates)) for key, items in grouped.items()), key=rank_key
    )
    rows = []
    if ranked:
        picks = [(candidate, evidence(args.scope, n, m, cohort)) for candidate, n, m in ranked]
    else:
        pick = guideline(cfg, args.size)
        picks = [(pick, "no history: guideline pick")] if pick else []
    for (provider, model, effort), reason in picks:
        rows.append(
            {
                "provider": provider,
                "model": model,
                "effort": effort,
                "approval": "ask-first" if ask_first(cfg, model, effort, args.size) else "wave",
                "evidence": reason,
            }
        )
    print(report.table(rows) if rows else "no allowed candidates")
    return 0
