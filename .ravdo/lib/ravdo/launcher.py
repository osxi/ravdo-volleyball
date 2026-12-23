"""Worker launcher profile (ADR-0007): selection, request and result validation."""

from pathlib import Path

from . import adapter, plugins

DEFAULT = "herdr"
TIMEOUT = 120
VERBS = ("capabilities", "launch")
OPTIONAL_VERBS = ("read", "answer")  # pane access for `worker approve`; listed only when supported
RESULTS = {
    "launch": {"worker": str, "worktree": str, "handoff": str, "base": str},
    "read": {"text": str},
    "answer": {"sent": bool},
}


def relative(path):
    return (
        isinstance(path, str)
        and bool(path)
        and not Path(path).is_absolute()
        and ".." not in Path(path).parts
    )


def problems(req):
    if not isinstance(req, dict):
        return "launch input must be an object"
    for key in ("name", "task", "branch", "label", "kind", "model", "effort", "contract"):
        if not isinstance(req.get(key), str) or not req[key]:
            return f"{key} must be nonempty text"
    if req["kind"] not in ("claude", "codex"):
        return "kind must be claude or codex"
    if not relative(req.get("handoff")):
        return "handoff must be worktree-relative"
    if type(req.get("allow_repo_mismatch")) is not bool:
        return "allow_repo_mismatch must be boolean"
    if not isinstance(req.get("agent_args"), list) or not all(
        isinstance(a, str) for a in req["agent_args"]
    ):
        return "agent_args must be a list of strings"
    files = req.get("permissions")
    if not isinstance(files, list) or not files:
        return "permissions must be a nonempty list"
    for item in files:
        if (
            not isinstance(item, dict)
            or not relative(item.get("path"))
            or not isinstance(item.get("content"), str)
        ):
            return "permissions require worktree-relative path and text content"
    return ""


def read_problems(req):
    if not isinstance(req, dict):
        return "read input must be an object"
    if not isinstance(req.get("worker"), str) or not req["worker"]:
        return "worker must be nonempty text"
    return ""


def answer_problems(req):
    bad = read_problems(req)
    if bad:
        return bad.replace("read", "answer", 1)
    if not isinstance(req.get("key"), str) or not req["key"]:
        return "key must be nonempty text"
    if "message" in req and (not isinstance(req["message"], str) or not req["message"]):
        return "message must be nonempty text"
    return ""


class Launcher(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg, "launcher", name, path, required=VERBS, results=RESULTS, timeout=TIMEOUT
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            from . import launcher_herdr

            return launcher_herdr.handle(self.cfg, verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        check = {"launch": problems, "read": read_problems, "answer": answer_problems}.get(verb)
        bad = check(payload or {}) if check else ""
        if bad or (verb in OPTIONAL_VERBS and args):
            raise self.fail(verb, bad or f"{verb} takes no arguments", "invalid-input")
        out = super().call(verb, *args, payload=payload)
        if verb == "answer" and not out["sent"]:
            raise self.fail(verb, "answer was not sent")
        if verb == "launch":
            if any(not out[k] for k in RESULTS[verb]):
                raise self.fail(verb, "launch result fields must be nonempty")
            if not Path(out["worktree"]).is_absolute() or not Path(out["handoff"]).is_absolute():
                raise self.fail(verb, "worktree and handoff must be absolute paths")
            if (
                out["worker"] != payload["name"]
                or Path(out["handoff"]) != Path(out["worktree"]) / payload["handoff"]
            ):
                raise self.fail(verb, "worker or handoff does not match the launch request")
        return out


def resolve(cfg):
    value = cfg.get("worker", "launcher", default=DEFAULT)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "worker launcher must be an adapter name or executable path", "launcher"
        )
    name, path = adapter.locate(cfg, "launcher", value)
    return Launcher(
        cfg,
        name,
        path,
        in_process=value == DEFAULT and path == plugins.BUNDLED / "ravdo-launcher-herdr",
    )
