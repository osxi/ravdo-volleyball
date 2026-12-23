"""Worker monitor profile: probe backend status; core owns readiness policy."""

from pathlib import Path

from . import adapter, launcher, plugins

TIMEOUT = 20
VERBS = ("capabilities", "status")
STATUSES = ("working", "idle", "done", "blocked", "gone")


def problems(req):
    if not isinstance(req, dict):
        return "status input must be an object"
    if not isinstance(req.get("worker"), str) or not req["worker"]:
        return "worker must be nonempty text"
    if not isinstance(req.get("worktree"), str) or not Path(req["worktree"]).is_absolute():
        return "worktree must be an absolute path"
    return ""


class Monitor(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg,
            "monitor",
            name,
            path,
            required=VERBS,
            results={"status": {"status": str}},
            extra={"statuses": list},
            timeout=TIMEOUT,
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process and self.name == launcher.HEADLESS:
            from . import monitor_headless

            return monitor_headless.handle(self.cfg, verb, args, payload or {})
        if self.in_process:
            from . import monitor_herdr

            return monitor_herdr.handle(verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        if verb == "status":
            bad = problems(payload)
            if bad or args:
                raise self.fail(verb, bad or "status takes no arguments", "invalid-input")
        out = super().call(verb, *args, payload=payload)
        if verb == "status":
            if out["status"] not in STATUSES:
                raise self.fail(verb, f"status must be one of {', '.join(STATUSES)}")
            if "hint" in out and not isinstance(out["hint"], str):
                raise self.fail(verb, "hint must be text")
        return out


def choice(cfg, wt=None):
    """The project's monitor; without one, the bundled one that matches the launcher.

    A bring-your-own launcher without a monitor gets Herdr's, as before there were two.
    """
    value = cfg.get("worker", "monitor")
    if value is not None:
        return value
    picked, _ = launcher.choice(cfg, wt)
    return launcher.HEADLESS if picked == launcher.HEADLESS else launcher.HERDR


def resolve(cfg, wt=None):
    value = choice(cfg, wt)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "worker monitor must be an adapter name or executable path", "monitor"
        )
    name, path = adapter.locate(cfg, "monitor", value)
    return Monitor(
        cfg,
        name,
        path,
        in_process=value in launcher.BUNDLED and path == plugins.BUNDLED / f"ravdo-monitor-{value}",
    )
