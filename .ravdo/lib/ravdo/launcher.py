"""Worker launcher profile (ADR-0007): selection, request and result validation, and what the
bundled launchers share."""

import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import adapter, config, plugins, worker_sandbox, worker_state

HERDR, HEADLESS = "herdr", "headless"
BUNDLED = (HERDR, HEADLESS)
TIMEOUT = 120
VERBS = ("capabilities", "launch")
# Listed only when supported. `read` and `answer` also serve `worker approve`.
OPTIONAL_VERBS = ("read", "answer", "resume", "send", "stop", "close")
RESULTS = {
    "launch": {"worker": str, "worktree": str, "handoff": str, "base": str},
    "read": {"text": str},
    "answer": {"sent": bool},
    "resume": {"resumed": bool},
    "send": {"sent": bool},
    "stop": {"stopped": bool},
    "close": {"closed": bool},
}


def relative(path):
    return (
        isinstance(path, str)
        and bool(path)
        and not Path(path).is_absolute()
        and ".." not in Path(path).parts
    )


def texts(req, *keys):
    for key in keys:
        if not isinstance(req.get(key), str) or not req[key]:
            return f"{key} must be nonempty text"
    return ""


def agent_problems(req):
    """The fields that say which agent to start and how."""
    if req["kind"] not in ("claude", "codex"):
        return "kind must be claude or codex"
    if not isinstance(req.get("agent_args"), list) or not all(
        isinstance(a, str) for a in req["agent_args"]
    ):
        return "agent_args must be a list of strings"
    return ""


def problems(req):
    if not isinstance(req, dict):
        return "launch input must be an object"
    bad = texts(req, "name", "task", "branch", "label", "kind", "model", "effort", "contract")
    bad = bad or agent_problems(req)
    if bad:
        return bad
    if not relative(req.get("handoff")):
        return "handoff must be worktree-relative"
    if type(req.get("allow_repo_mismatch")) is not bool:
        return "allow_repo_mismatch must be boolean"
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
    prepare = req.get("prepare", [])
    if not isinstance(prepare, list) or not all(isinstance(a, str) and a for a in prepare):
        return "prepare must be a list of strings"
    return ""


def worktree_problems(req):
    if not isinstance(req.get("worktree"), str) or not Path(req["worktree"]).is_absolute():
        return "worktree must be an absolute path"
    return ""


def read_problems(req):
    if not isinstance(req, dict):
        return "read input must be an object"
    return texts(req, "worker") or ("worktree" in req and worktree_problems(req)) or ""


def answer_problems(req):
    bad = read_problems(req)
    if bad:
        return bad.replace("read", "answer", 1)
    if "message" in req and (not isinstance(req["message"], str) or not req["message"]):
        return "message must be nonempty text"
    return texts(req, "key")


def live_problems(*keys):
    """For a verb about one launched worker: its name, its worktree and `keys`."""

    def check(req):
        if not isinstance(req, dict):
            return "input must be an object"
        return texts(req, "worker") or worktree_problems(req) or texts(req, *keys)

    return check


def resume_problems(req):
    bad = live_problems("task", "branch", "kind", "model", "effort", "contract")(req)
    bad = bad or agent_problems(req)
    if not bad and not isinstance(req.get("sandbox_settings", ""), str):
        return "sandbox_settings must be text"
    return bad


CHECKS = {
    "launch": problems,
    "read": read_problems,
    "answer": answer_problems,
    "resume": resume_problems,
    "send": live_problems("message"),
    "stop": live_problems(),
    "close": live_problems("resource"),
}


class Launcher(adapter.Adapter):
    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg, "launcher", name, path, required=VERBS, results=RESULTS, timeout=TIMEOUT
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            bundled = importlib.import_module(f"{__package__}.launcher_{self.name}")
            return bundled.handle(self.cfg, verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        check = CHECKS.get(verb)
        bad = check(payload or {}) if check else ""
        if bad or (verb in OPTIONAL_VERBS and args):
            raise self.fail(verb, bad or f"{verb} takes no arguments", "invalid-input")
        if verb == "launch" and payload.get("prepare"):  # it runs the project's setup
            self.timeout = TIMEOUT + worker_sandbox.PREPARE_SECONDS
        out = super().call(verb, *args, payload=payload)
        if verb in OPTIONAL_VERBS and any(out[key] is False for key in RESULTS[verb]):
            raise self.fail(verb, f"{verb} was not {'/'.join(RESULTS[verb])}")
        if verb == "stop" and not isinstance(out.get("resource", ""), str):
            raise self.fail(verb, "resource must be text")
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


def herdr_installed():
    return shutil.which("herdr") is not None


def choice(cfg, wt=None):
    """(selector value, why ravdo picked it: "" when it did not).

    A worker the headless launcher started stays with it, whatever is configured or installed
    since: `wt` is that worker's worktree. Then the project's choice, then Herdr if installed.
    """
    if wt is not None and worker_state.agent(cfg.root, wt):
        return HEADLESS, ""
    value = cfg.get("worker", "launcher")
    if value is not None:
        return value, ""
    if herdr_installed():
        return HERDR, "Herdr is installed"
    return HEADLESS, "Herdr is not installed"


def resolve(cfg, wt=None):
    value, _ = choice(cfg, wt)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "worker launcher must be an adapter name or executable path", "launcher"
        )
    name, path = adapter.locate(cfg, "launcher", value)
    return Launcher(
        cfg,
        name,
        path,
        in_process=value in BUNDLED and path == plugins.BUNDLED / f"ravdo-launcher-{value}",
    )


# --- shared by the bundled launchers


def write_permissions(req, wt: Path) -> None:
    (wt / "reports").mkdir(parents=True, exist_ok=True)
    for item in req["permissions"]:
        target = wt / item["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(item["content"], encoding="utf-8")


def run_prepare(cfg, req, wt: Path) -> None:
    """The host's preparation of the new checkout; the agent must not start when it fails."""
    if not req.get("prepare"):
        return
    done = subprocess.run(
        [*req["prepare"], str(wt)],
        cwd=cfg.root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=worker_sandbox.PREPARE_SECONDS,
    )
    said = done.stderr.strip()
    if done.returncode:
        raise RuntimeError(
            f"preparing {wt} failed, so no agent was started: {said or done.returncode}. "
            f"Remove the worktree and its branch {req['branch']} before launching again"
        )
    if said:
        print(said, file=sys.stderr)


def dispatch(name, handlers, cfg, verb, args, payload, extra=None):
    """Answer one protocol call of a bundled launcher: (exit code, JSON object)."""
    if verb == "capabilities":
        return 0, {
            "protocol": 1,
            "name": name,
            "verbs": ["capabilities", *handlers],
            **(extra or {}),
        }
    if verb not in handlers:
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    bad = CHECKS[verb](payload)
    if bad or args:
        return 1, {"error": bad or f"{verb} takes no arguments", "code": "invalid-input"}
    try:
        return 0, handlers[verb](cfg, payload)
    except (
        RuntimeError,
        worker_state.Refused,
        OSError,
        KeyError,
        TypeError,
        ValueError,
        subprocess.SubprocessError,
    ) as err:
        return 1, {
            "error": str(err) or f"{name} {verb} failed; inspect retained worktrees before retrying"
        }


def serve(handle):
    try:
        cfg = config.Config(
            Path(os.environ["RAVDO_ROOT"]), json.loads(Path(os.environ["RAVDO_CONFIG"]).read_text())
        )
        rc, out = handle(
            cfg, sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], json.load(sys.stdin)
        )
    except (OSError, ValueError, TypeError) as err:
        rc, out = 1, {"error": str(err), "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)
