"""Worker notifier profile: deliver watch events to a sink; core owns what an event means."""

from . import adapter, plugins

DEFAULT = "stdout"
TIMEOUT = 10
VERBS = ("capabilities", "notify")
EVENTS = ("blocked", "ready", "dirty", "idle", "gone")
SUMMARY_MAX = 300


def problems(req):
    if not isinstance(req, dict):
        return "notify input must be an object"
    if req.get("event") not in EVENTS:
        return f"event must be one of {', '.join(EVENTS)}"
    if not isinstance(req.get("worker"), str) or not req["worker"]:
        return "worker must be nonempty text"
    if not isinstance(req.get("summary"), str) or not req["summary"]:
        return "summary must be nonempty text"
    if "task" in req and not isinstance(req["task"], str):
        return "task must be text"
    return ""


class Notifier(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg,
            "notifier",
            name,
            path,
            required=VERBS,
            results={"notify": {"delivered": bool}},
            timeout=TIMEOUT,
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            from . import notifier_stdout

            return notifier_stdout.handle(verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        if verb == "notify":
            bad = problems(payload)
            if bad or args:
                raise self.fail(verb, bad or "notify takes no arguments", "invalid-input")
        return super().call(verb, *args, payload=payload)


def resolve(cfg):
    value = cfg.get("worker", "notifier", default=DEFAULT)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "worker notifier must be an adapter name or executable path", "notifier"
        )
    name, path = adapter.locate(cfg, "notifier", value)
    return Notifier(
        cfg,
        name,
        path,
        in_process=value == DEFAULT and path == plugins.BUNDLED / "ravdo-notifier-stdout",
    )
