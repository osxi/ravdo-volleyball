"""Presets: a stack's starting ravdo.toml values and project rules (PRE-001).

A preset is a TOML file in `presets/` (or any path): ordinary ravdo.toml tables plus a `[preset]`
table of metadata. `ravdo init` lays it between the defaults and the user's answers:
defaults < preset < answers. Presets also have an adapter profile (ADR-0007, RV-67): `describe`
returns the same content as JSON, so an executable can be a preset; the bundled TOML presets are
served by `ravdo-preset-toml`. Format, profile and selection: docs/process/presets.md.
"""

import contextlib
import re
import shutil
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from . import adapter, config, config_shape, plugins

PRESET_DIR = Path(__file__).resolve().parents[2] / "presets"  # framework/presets (or .ravdo/)
META_KEYS = {
    "name": "the preset's name; matches the file name",
    "description": "one line for humans",
    "project_rules": "text appended to a new AGENTS.md under Project rules",
    "gate_wording": "text appended after the rules: what the stack's gates ask for",
}
# Tables whose sub-keys are chosen by the project, not fixed by DEFAULTS.
FREE_FORM = {"board.roadmap_categories"}
# Keys `ravdo init` always answers; a preset setting one would be overridden, so it is refused.
ANSWERED = {
    "ravdo.mode",
    "ravdo.protocol",
    "project.name",
    "project.prefix",
    "project.kind",
    "project.stack",
    "project.agents",
    "project.spelling",
    "board.backend",
    "policy.base_branch",
    "policy.push_after_integrate",
    "licensing.mode",
}
COMMAND_TABLES = {"commands", "commands.override", "check.extra"}  # values are command strings
OPTIONAL_KEYS = ["commands.setup", "commands.licenses"]  # preset-settable, not in DEFAULTS


class PresetError(Exception):
    """A preset that cannot be found, parsed or used."""


@dataclass
class Preset:
    name: str
    description: str
    config: dict  # ravdo.toml tables only (the [preset] table removed)
    project_rules: str = ""
    gate_wording: str = ""

    def rules(self) -> str:
        return "\n\n".join(t.strip() for t in (self.project_rules, self.gate_wording) if t.strip())


def known_keys() -> list[str]:
    """Dotted key paths a preset may set: the shape of config.DEFAULTS and OPTIONAL_KEYS."""
    return sorted(config_shape.shape(config.DEFAULTS) + OPTIONAL_KEYS)


def free_form_prefixes() -> set[str]:
    """Tables whose keys are open: empty tables in DEFAULTS and FREE_FORM."""
    found = set(FREE_FORM)

    def walk(node: dict, path: str) -> None:
        for name, value in node.items():
            if isinstance(value, dict):
                if value:
                    walk(value, f"{path}{name}.")
                else:
                    found.add(f"{path}{name}")

    walk(config.DEFAULTS, "")
    return found


def _default(path: str):
    node = config.DEFAULTS
    for part in path.split("."):
        node = node[part]
    return node


def _type_problem(path: str, value, expected) -> str | None:
    if isinstance(expected, bool):
        ok = isinstance(value, bool)
    elif isinstance(expected, int):
        ok = isinstance(value, int) and not isinstance(value, bool)
    elif isinstance(expected, list):
        ok = isinstance(value, list) and all(
            type(v) is (type(expected[0]) if expected else str) for v in value
        )
    else:
        ok = isinstance(value, type(expected))
    return None if ok else f"{path}: expected {type(expected).__name__}, got {value!r}"


def _free_form_problem(table: str, name: str, value) -> str | None:
    path = f"{table}.{name}"
    if table in COMMAND_TABLES:
        if not isinstance(value, str) or not value.strip():
            return f"{path}: a command must be a non-empty string (or left out)"
    elif table == "hotspots.files":
        if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
            return f"{path}: a line budget must be a positive integer"
    elif table == "board.roadmap_categories" and not isinstance(value, str):
        return f"{path}: a category label must be a string"
    return None


def problems(data: dict) -> list[str]:
    """Every reason `data` (a parsed preset) is not a valid preset; empty when it is valid."""
    out, known, free = [], set(known_keys()), free_form_prefixes()

    def walk(node: dict, prefix: str) -> None:
        table = prefix.rstrip(".")
        for name, value in node.items():
            path = f"{prefix}{name}"
            if path in ANSWERED:
                out.append(f"{path}: init answers this key; a preset cannot set it")
            elif table in free:  # a project-chosen key: only its value is checked
                if note := _free_form_problem(table, name, value):
                    out.append(note)
            elif path in free:
                if isinstance(value, dict):
                    walk(value, f"{path}.")
                else:
                    out.append(f"{path}: expected a table")
            elif path in known:
                if table == "commands":
                    note = _free_form_problem(table, name, value)
                else:
                    note = _type_problem(path, value, _default(path))
                if note:
                    out.append(note)
            elif isinstance(value, dict) and any(k.startswith(f"{path}.") for k in known):
                walk(value, f"{path}.")
            else:
                out.append(f"{path}: not a ravdo.toml key")

    meta = data.get("preset", {})
    if not isinstance(meta, dict):
        out.append("preset: expected a table")
        meta = {}
    for name, value in meta.items():
        if name not in META_KEYS:
            out.append(f"preset.{name}: not a preset key (known: {', '.join(META_KEYS)})")
        elif not isinstance(value, str):
            out.append(f"preset.{name}: expected a string")
        elif name == "name" and not plugins.NAME.match(value):
            out.append(f"preset.name: {value!r} must be a simple name (letters, digits, . _ -)")
    walk({k: v for k, v in data.items() if k != "preset"}, "")
    return out


def names() -> list[str]:
    return sorted(p.stem for p in PRESET_DIR.glob("*.toml")) if PRESET_DIR.is_dir() else []


def read(path: Path, ref: str) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as err:
        raise PresetError(f"cannot read preset {ref!r}: {err.strerror or err}") from None
    except tomllib.TOMLDecodeError as err:
        raise PresetError(f"preset {ref!r} is not valid TOML: {err}") from None


def from_data(data: dict, ref: str, default_name: str = "") -> Preset:
    """A validated Preset from preset content: a parsed TOML file or a describe result."""
    found = problems(data)
    meta = data.get("preset", {}) if isinstance(data.get("preset", {}), dict) else {}
    name = meta.get("name", default_name)
    if not found and not plugins.NAME.match(name):
        found.append(f"preset.name: {name!r} must be a simple name (letters, digits, . _ -)")
    if found:
        raise PresetError(f"preset {ref!r} is invalid:\n  " + "\n  ".join(found))
    return Preset(
        name=name,
        description=meta.get("description", ""),
        config={k: v for k, v in data.items() if k != "preset"},
        project_rules=meta.get("project_rules", ""),
        gate_wording=meta.get("gate_wording", ""),
    )


# The adapter profile (ADR-0007): `describe {name}` -> {preset: {meta}, config: {tables}}.
SEAM = "preset"
BUNDLED_NAME = "toml"  # ravdo-preset-toml serves PRESET_DIR; in process when bundled
VERBS = ("capabilities", "describe")
RESULTS = {"describe": {"preset": dict, "config": dict}}


def handle(verb: str, args: list[str], payload) -> tuple[int, dict]:
    """The bundled toml adapter: the same answers in process and as `ravdo-preset-toml`."""
    if verb not in VERBS:
        return 1, {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}
    if args or not isinstance(payload, dict):
        return 1, {"error": "input must be an object without arguments", "code": "invalid-input"}
    if verb == "capabilities":
        caps = {"protocol": plugins.PROTOCOL, "name": BUNDLED_NAME, "verbs": list(VERBS)}
        return 0, {**caps, "presets": names()}
    name = payload.get("name")
    if not isinstance(name, str) or name not in names():
        known = ", ".join(names()) or "none"
        return 1, {"error": f"no bundled preset {name!r}; bundled: {known}", "code": "not-found"}
    try:
        data = read(PRESET_DIR / f"{name}.toml", name)
    except PresetError as err:
        return 1, {"error": str(err), "code": "unavailable"}
    tables = {k: v for k, v in data.items() if k != "preset"}
    return 0, {"preset": data.get("preset", {}), "config": tables}


class PresetAdapter(adapter.Adapter):
    def __init__(self, cfg: config.Config, name: str, path: Path, in_process: bool = False):
        super().__init__(
            cfg, SEAM, name, path, required=VERBS, results=RESULTS, extra={"presets": list}
        )
        self.in_process = in_process

    def exchange(self, verb, args, payload):
        if self.in_process:
            return handle(verb, args, {} if payload is None else payload)
        return super().exchange(verb, args, payload)

    def capabilities(self, complete=True):
        caps = super().capabilities(complete)
        listed = caps.get("presets")
        if (
            not isinstance(listed, list)
            or not listed
            or not all(isinstance(n, str) and plugins.NAME.match(n) for n in listed)
        ):
            raise self.fail(
                "capabilities", "presets must be a nonempty list of simple preset names"
            )
        return caps


def describe(found: PresetAdapter, name: str | None = None) -> Preset:
    """The preset `found` describes as `name` (default: its first listed), validated by the host."""
    try:
        listed = found.capabilities()["presets"]
        name = name or listed[0]
        if name not in listed:
            raise found.fail("describe", f"{name!r} is not in its presets ({', '.join(listed)})")
        out = found.call("describe", payload={"name": name})
    except adapter.AdapterError as err:
        raise PresetError(str(err)) from None
    meta, tables = out["preset"], out["config"]
    if "preset" in tables:
        raise PresetError(f"{found.label}: describe: config must not hold a preset table")
    if meta.get("name") != name:
        raise PresetError(
            f"{found.label}: describe: preset name {meta.get('name')!r} is not {name!r}"
        )
    return from_data({"preset": meta, **tables}, name)


@dataclass
class Choice:
    """Where a preset comes from: a TOML file, or an adapter and the name to ask it for."""

    file: Path | None = None
    adapter: PresetAdapter | None = None
    name: str | None = None  # None: the adapter's first listed preset


def bundled(cfg: config.Config) -> PresetAdapter:
    path = plugins.BUNDLED / f"ravdo-{SEAM}-{BUNDLED_NAME}"
    return PresetAdapter(cfg, BUNDLED_NAME, path, in_process=True)


def locate(ref: str, cfg: config.Config) -> Choice:
    """Resolve a `--preset` value. A path (relative to the current directory) ending in .toml is
    a preset file and any other path an executable adapter. A name is ravdo-preset-<name> in the
    project plugin directory, then a bundled preset, then ravdo-preset-<name> on PATH."""
    if "/" in ref or ref.endswith(".toml"):
        path = Path(ref).expanduser().resolve()
        if path.suffix == ".toml":
            return Choice(file=path)
        if not plugins.executable(path):
            raise PresetError(f"preset adapter {ref!r} is missing or not executable")
        return Choice(adapter=PresetAdapter(cfg, path.name, path))
    exe = f"ravdo-{SEAM}-{ref}"
    local = plugins.project_dir(cfg) / exe
    if plugins.NAME.match(ref) and local.is_file():
        return Choice(adapter=PresetAdapter(cfg, ref, local), name=ref)
    if ref in names():
        return Choice(adapter=bundled(cfg), name=ref)
    on_path = shutil.which(exe) if plugins.NAME.match(ref) else None
    if on_path:
        return Choice(adapter=PresetAdapter(cfg, ref, Path(on_path)), name=ref)
    raise PresetError(
        f"unknown preset {ref!r}; bundled: {', '.join(names()) or 'none'}; "
        f"no {exe} in {cfg.get('plugins', 'dir').rstrip('/')}/ or PATH"
    )


@contextlib.contextmanager
def _root(root: Path | None):
    """Where describe runs: `root` when it exists, else an empty scratch directory (init
    describes the preset before it creates the target)."""
    root = Path.cwd() if root is None else Path(root)
    if root.is_dir():
        yield root.resolve()
        return
    with tempfile.TemporaryDirectory(prefix="ravdo-preset-") as tmp:
        yield Path(tmp).resolve()


def load(ref: str, root: Path | None = None) -> Preset:
    """A preset by name or path; PresetError when it is missing or unusable. Adapters run in
    `root` (default: the current directory) with the default configuration."""
    with _root(root) as where:
        choice = locate(ref, config.Config(where, config.DEFAULTS))
        if choice.file:
            return from_data(read(choice.file, ref), ref, choice.file.stem)
        return describe(choice.adapter, choice.name)


def choose(stack: str, explicit: str | None, root: Path | None = None) -> Preset:
    """The explicit preset (name or path), else the one named like the stack, else generic."""
    if explicit:
        return load(explicit, root)
    return load(stack if stack in names() else "generic", root)


def compose(baseline: dict, preset: dict, answers: dict) -> dict:
    """defaults < preset < answers: the tables to write to ravdo.toml.

    `baseline` holds the placeholders init always writes; config.load lays DEFAULTS under it."""
    return config.merge(config.merge(baseline, preset), answers)


HEADER = re.compile(r"^# Preset: (\S+) ", re.M)


def header(name: str) -> str:
    """The ravdo.toml comment that records which preset init used (a name, never a path)."""
    return f"# Preset: {name} (defaults < preset < your answers).\n"


def selected(cfg: config.Config) -> str | None:
    """The preset init recorded in ravdo.toml, if any."""
    try:
        found = HEADER.search((cfg.workflow / config.CONFIG_NAME).read_text(encoding="utf-8"))
    except OSError:
        return None
    return found.group(1) if found else None


def doctor_text(cfg: config.Config) -> str:
    """Doctor's presets line: reads ravdo.toml only, never calls an adapter."""
    known = f"(bundled: {', '.join(names()) or 'none'})"
    chosen = selected(cfg)
    return f"{chosen} selected at init {known}" if chosen else f"none recorded {known}"


def serve() -> None:
    """The bundled `ravdo-preset-toml` executable."""
    import json
    import sys

    try:
        verb = sys.argv[1] if len(sys.argv) > 1 else ""
        rc, out = handle(verb, sys.argv[2:], json.load(sys.stdin))
    except ValueError:
        rc, out = 1, {"error": "invalid preset protocol input", "code": "invalid-input"}
    try:
        text = json.dumps(out)
    except TypeError:
        rc, text = 1, json.dumps({"error": "preset holds a value JSON cannot carry"})
    print(text)
    sys.exit(rc)
