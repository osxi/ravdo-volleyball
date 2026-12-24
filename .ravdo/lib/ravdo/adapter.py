"""The shared adapter transport (ADR-0007), used by every structured seam (board first).

One process per call: `<exe> <verb> [args]` in the adapter's home, a JSON object on stdin, exactly
one JSON object on stdout, the protocol environment (plugins.protocol_env). Exit 0 is success;
exit 1 is {"error": "...", "code"?: "..."}. Anything else (a launch failure, another exit code,
a signal, a timeout, output that is not one JSON object, a missing result field) is a host error
naming the seam and verb. A selected adapter that is missing is an error, never a fallback.
"""

import json
import os
import signal
import subprocess
from pathlib import Path

from . import config, plugins

TIMEOUT = 120  # seconds per call; a seam may pass its own
CODES = ("invalid-input", "not-found", "conflict", "unsupported-verb", "unavailable")
STORES = ("board", "records", "telemetry")  # seams whose data is in the workflow root (ADR-0009)


class AdapterError(Exception):
    def __init__(self, message: str, seam: str = "", verb: str = "", code: str | None = None):
        super().__init__(message)
        self.seam, self.verb, self.code = seam, verb, code


def locate(cfg: config.Config, seam: str, value: str) -> tuple[str, Path]:
    """(name, executable) for a selector value: a path (has a /) or ravdo-<seam>-<name>."""
    if "/" in value:
        return value, plugins.override_path(cfg, value)
    path = plugins.find(f"{seam}-{value}", cfg) if value else None
    if path is None:
        raise AdapterError(
            f"{seam} adapter {value!r}: no ravdo-{seam}-{value} in {plugins.where(cfg)}",
            seam,
            code="unavailable",
        )
    return value, path


def resolve(cfg: config.Config, seam: str, value: str, **kw) -> "Adapter":
    name, path = locate(cfg, seam, value)
    return Adapter(cfg, seam, name, path, **kw)


def _kill(proc: subprocess.Popen) -> None:
    """Kill the adapter and everything it started (it leads its own process group)."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(proc.pid, signal.SIGKILL)
        else:  # Windows (untested): the direct child only
            proc.kill()
    except (ProcessLookupError, PermissionError):
        pass
    proc.wait()
    for pipe in (proc.stdin, proc.stdout, proc.stderr):  # not drained: a stray holder may hang
        if pipe:
            pipe.close()


class Adapter:
    """One selected adapter of one seam.

    `required` are the verbs the seam's profile needs; `results` maps a verb to the result keys
    and types it must carry; `extra` maps optional capability fields to their types. With
    `negotiate`, the first call fetches and validates capabilities and refuses verbs the adapter
    does not list; without it (board, whose `ready` keeps to one process) only callers that ask
    for capabilities or `has` validate them.
    """

    error = AdapterError

    def __init__(
        self,
        cfg: config.Config,
        seam: str,
        name: str,
        path: Path,
        required: tuple[str, ...] = ("capabilities",),
        results: dict | None = None,
        extra: dict | None = None,
        negotiate: bool = True,
        timeout: float | None = None,
    ):
        self.cfg, self.seam, self.name, self.path = cfg, seam, name, path
        self.required, self.results, self.extra = required, results or {}, extra or {}
        self.negotiate, self.timeout = negotiate, timeout or TIMEOUT
        self._capabilities: dict | None = None

    @property
    def label(self) -> str:
        return f"{self.seam} adapter {self.name}"

    @property
    def home(self) -> Path:
        """The adapter's working directory and RAVDO_ROOT; the paths it answers start here."""
        return self.cfg.workflow if self.seam in STORES else self.cfg.root

    def fail(self, verb: str, detail: str, code: str | None = None) -> AdapterError:
        return self.error(f"{self.label}: {verb}: {detail}", self.seam, verb, code)

    def call(self, verb: str, *args: str, payload: dict | None = None) -> dict:
        """Run one verb and return its result object; the seam's error when it fails."""
        if self.negotiate and verb != "capabilities" and not self.has(verb):
            raise self.fail(verb, "not in the adapter's capabilities verbs", "unsupported-verb")
        rc, out = self.exchange(verb, list(args), payload)
        if rc:
            message = out.get("error")
            if not isinstance(message, str) or not message:
                raise self.fail(verb, "failed without an error message")
            code = out.get("code")
            raise self.fail(verb, message, code if isinstance(code, str) else None)
        for key, kind in self.results.get(verb, {}).items():
            if not isinstance(out.get(key), kind):
                raise self.fail(verb, f"result {key!r} is missing or not {kind.__name__}")
        return out

    def exchange(self, verb: str, args: list[str], payload: dict | None) -> tuple[int, dict]:
        """The raw transport: (0 or 1, the JSON object), or a host error."""
        if not plugins.executable(self.path):
            raise self.fail(verb, f"{self.path} is missing or not executable", "unavailable")
        with plugins.protocol_env(self.cfg, self.home) as env:
            try:
                proc = subprocess.Popen(
                    [str(self.path), verb, *args],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    env=env,
                    cwd=self.home,
                    start_new_session=True,
                )
            except OSError as err:
                raise self.fail(verb, f"cannot run {self.path}: {err.strerror}") from None
            try:
                stdout, stderr = proc.communicate(json.dumps(payload or {}), timeout=self.timeout)
            except subprocess.TimeoutExpired:
                _kill(proc)
                raise self.fail(verb, f"timed out after {self.timeout:g}s") from None
            except BaseException:
                _kill(proc)
                raise
        detail = (stderr or stdout).strip()[:300]
        if proc.returncode < 0:
            raise self.fail(verb, f"killed by signal {-proc.returncode}")
        if proc.returncode not in (0, 1):
            raise self.fail(verb, f"exited {proc.returncode}" + (f": {detail}" if detail else ""))
        try:
            out = json.loads(stdout)
        except json.JSONDecodeError:
            raise self.fail(verb, f"output is not one JSON object: {detail}") from None
        if not isinstance(out, dict):
            raise self.fail(verb, "output is not a JSON object")
        return proc.returncode, out

    def capabilities(self, complete: bool = True) -> dict:
        """The validated capabilities object (fetched once). `complete`: the profile's required
        verbs must be listed too; without it only the protocol and shape are checked.
        """
        if self._capabilities is None:
            caps = self.call("capabilities")
            bad = capability_problems(caps, (), self.extra)
            if bad:
                raise self.fail("capabilities", "; ".join(bad), "invalid-input")
            self._capabilities = caps
        missing = [v for v in self.required if v not in self._capabilities["verbs"]]
        if complete and missing:
            raise self.fail(
                "capabilities", f"required verbs missing: {', '.join(missing)}", "unsupported-verb"
            )
        return self._capabilities

    def has(self, verb: str) -> bool:
        return verb in self.capabilities()["verbs"]


def capability_problems(caps: dict, required, extra: dict) -> list[str]:
    """Ways a capabilities object breaks ADR-0007 (empty when it conforms)."""
    if type(caps.get("protocol")) is not int or caps["protocol"] != plugins.PROTOCOL:
        return [
            f"protocol {caps.get('protocol')!r} is not supported (ravdo speaks {plugins.PROTOCOL})"
        ]
    out = []
    if not isinstance(caps.get("name"), str):
        out.append("name must be text")
    verbs = caps.get("verbs")
    if not isinstance(verbs, list) or not all(isinstance(v, str) for v in verbs):
        return [*out, "verbs must be a list of verb names"]
    missing = [v for v in required if v not in verbs]
    if missing:
        out.append(f"required verbs missing: {', '.join(missing)}")
    out += [
        f"{key} must be {kind.__name__}"
        for key, kind in extra.items()
        if key in caps and not isinstance(caps[key], kind)
    ]
    return out
