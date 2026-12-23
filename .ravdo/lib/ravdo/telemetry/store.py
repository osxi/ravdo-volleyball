"""Select the telemetry profile; bundled JSONL keeps the last line per id in telemetry/."""

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

from .. import adapter, config, plugins

ATTEMPTS, OUTCOMES, TIMINGS = "attempts", "outcomes", "timings"
COLLECTIONS = (ATTEMPTS, OUTCOMES, TIMINGS)
DEFAULT = "jsonl"
# Redirects the bundled project store (tests, CI). The user store has its own variable.
OVERRIDE = "RAVDO_TELEMETRY_DIR"
VERBS = ("capabilities", "load", "append")
TIMEOUT = 5  # Per executable call; timing must remain best effort and bounded.


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, root: Path):
        self.dir = root / "telemetry"

    def path(self, name: str) -> Path:
        return self.dir / f"{name}.jsonl"

    def load(self, name: str) -> dict[str, dict]:
        """id -> latest record. Unreadable lines are skipped, never fatal."""
        out: dict[str, dict] = {}
        try:
            text = self.path(name).read_text(encoding="utf-8")
        except OSError:
            return out
        for line in text.splitlines():
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if isinstance(rec, dict) and isinstance(rec.get("id"), str):
                out[rec["id"]] = rec
        return out

    def append(self, name: str, rec: dict) -> bool:
        """Append `rec` unless it equals the current record for its id. True when written."""
        if self.load(name).get(rec["id"]) == rec:
            return False
        self.dir.mkdir(parents=True, exist_ok=True)
        with self.path(name).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, sort_keys=True, separators=(",", ":")) + "\n")
        return True


def project_store(root: Path) -> Store:
    """The bundled store of the project at `root`; a relative override is relative to it."""
    db = Store(root)
    override = os.environ.get(OVERRIDE)
    if override:
        db.dir = root / override
    return db


def input_problem(verb, args, payload):
    if verb not in VERBS:
        return "unknown verb", "unsupported-verb"
    if verb == "capabilities":
        return (
            ("capabilities takes no arguments or payload", "invalid-input")
            if args or payload
            else None
        )
    if args or payload.get("collection") not in COLLECTIONS:
        return "collection must be attempts, outcomes or timings; no arguments", "invalid-input"
    if verb == "append":
        rec = payload.get("record")
        if not isinstance(rec, dict) or not isinstance(rec.get("id"), str) or not rec["id"]:
            return "record must be an object with a nonempty text id", "invalid-input"
    return None


def handle(cfg, verb, args, payload):
    """Bundled protocol entry; the optimized host uses exactly this implementation."""
    bad = input_problem(verb, args, payload)
    if bad:
        return 1, {"error": bad[0], "code": bad[1]}
    if verb == "capabilities":
        return 0, {"protocol": 1, "name": DEFAULT, "verbs": list(VERBS)}
    db = project_store(cfg.root)
    try:
        if verb == "load":
            return 0, {"records": db.load(payload["collection"])}
        return 0, {"written": db.append(payload["collection"], payload["record"])}
    except OSError:
        return 1, {"error": "cannot write telemetry collection", "code": "unavailable"}


class AdapterStore(adapter.Adapter):
    """The selected load/append profile, for both executable and bundled callers."""

    def __init__(self, cfg, name, path, in_process=False):
        super().__init__(
            cfg,
            "telemetry",
            name,
            path,
            required=VERBS,
            results={"load": {"records": dict}, "append": {"written": bool}},
            timeout=TIMEOUT,
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            return handle(self.cfg, verb, args, payload or {})
        return super().exchange(verb, args, payload)

    def call(self, verb, *args, payload=None):
        bad = input_problem(verb, args, payload or {})
        if bad:
            raise self.fail(verb, *bad)
        out = super().call(verb, *args, payload=payload)
        if verb == "load" and any(
            not isinstance(key, str) or not key or not isinstance(rec, dict) or rec.get("id") != key
            for key, rec in out["records"].items()
        ):
            raise self.fail(verb, "records must map nonempty ids to objects with matching ids")
        return out

    def load(self, name):
        return self.call("load", payload={"collection": name})["records"]

    def append(self, name, rec):
        return self.call("append", payload={"collection": name, "record": rec})["written"]


def resolve(cfg: config.Config) -> AdapterStore:
    value = cfg.get("telemetry", "store", default=DEFAULT)
    if not isinstance(value, str) or not value:
        raise adapter.AdapterError(
            "telemetry store must be an adapter name or executable path", "telemetry"
        )
    name, path = adapter.locate(cfg, "telemetry", value)
    return AdapterStore(
        cfg,
        name,
        path,
        in_process=value == DEFAULT and path == plugins.BUNDLED / f"ravdo-telemetry-{DEFAULT}",
    )


def serve():
    """One structured call; configuration is supplied by the host, never reparsed."""
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError
        cfg = config.Config(
            Path(os.environ["RAVDO_ROOT"]), json.loads(Path(os.environ["RAVDO_CONFIG"]).read_text())
        )
        rc, out = handle(cfg, sys.argv[1] if len(sys.argv) > 1 else "", sys.argv[2:], payload)
    except (ValueError, KeyError, OSError):
        rc, out = 1, {"error": "invalid telemetry protocol input", "code": "invalid-input"}
    print(json.dumps(out))
    sys.exit(rc)
