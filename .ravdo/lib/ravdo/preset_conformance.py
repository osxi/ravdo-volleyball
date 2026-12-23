"""Reusable preset suite (RV-67): known keys, command values, merge order, project-file ownership.

Runs against a bundled preset, a preset TOML file or an executable adapter, in scratch projects
with synthetic answers, through the code init uses (presets.describe, install.config_text,
init.apply_blocks). Executable adapters also get the shared ADR-0007 checks around these.
"""

import re
import sys
import tempfile
import tomllib
from pathlib import Path

from . import adapter_conformance, blocks, config, init, init_questions, install, presets

ANSWERS = init_questions.Answers(
    name="Conformance",
    prefix="CF",
    stack="generic",
    kind="app",
    agents=["claude"],
    push=False,
    spelling="off",
    license="open",
    backend="backlog-md",
)
BASE_BRANCH = "main"
PROJECT_AGENTS = "# AGENTS.md\n\nSynthetic rules that belong to the project.\n"
PROJECT_FILES = {"README.md": "# Synthetic project\n", "docs/notes.md": "Synthetic notes.\n"}
COMMAND = "a command must be"  # the wording presets.problems uses for a bad command value
HELPER = re.compile(r"\.ravdo/presets/([\w.-]+/[\w.-]+)")  # a helper a command calls (presets.md)
USAGE = "usage: ravdo preset conformance [name|path]"


def leaves(node: dict, path: tuple = ()) -> dict:
    """Key path -> value for every non-table value (an empty table counts as one value)."""
    out = {}
    for name, value in node.items():
        if isinstance(value, dict) and value:
            out.update(leaves(value, (*path, name)))
        else:
            out[(*path, name)] = value
    return out


def nested(flat: dict) -> dict:
    out: dict = {}
    for path, value in flat.items():
        node = out
        for part in path[:-1]:
            node = node.setdefault(part, {})
        node[path[-1]] = value
    return out


def dotted(paths) -> str:
    return ", ".join(sorted(".".join(p) for p in paths))


def helpers(data: dict) -> list[tuple[str, str]]:
    """(path as the command spells it, <name>/<tool>) for each helper the commands call."""
    found = []
    for table in presets.COMMAND_TABLES:
        node = data
        for part in table.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        for command in (node or {}).values() if isinstance(node, dict) else ():
            if isinstance(command, str):
                found += [(m.group(0), m.group(1)) for m in HELPER.finditer(command)]
    return found


def checks(
    s: adapter_conformance.Suite, raw, load, root: Path, homes: tuple[Path, ...] = ()
) -> None:
    """`raw()` is the preset content as described ({preset: meta, **tables}); `load()` is the
    host's validated Preset; `root` is the scratch project describe runs in; `homes` are
    directories beside the preset that may hold its helper files (the bundled one always does)."""
    got: dict = {}

    def content() -> dict:
        assert "data" in got, "describe failed"
        return got["data"]

    def preset() -> presets.Preset:
        if "preset" not in got:
            try:
                got["preset"] = load()
            except presets.PresetError as err:
                raise AssertionError(str(err)) from None
        return got["preset"]

    def described():
        before = adapter_conformance.tree(root)
        try:
            got["data"] = raw()
        except presets.PresetError as err:
            raise AssertionError(str(err)) from None
        changed = adapter_conformance.tree(root).items() ^ before.items()
        assert not changed, f"changed {', '.join(sorted({k for k, _ in changed}))}"

    def known_keys():
        bad = [p for p in presets.problems(content()) if COMMAND not in p]
        assert not bad, "; ".join(bad)

    def command_values():
        bad = [p for p in presets.problems(content()) if COMMAND in p]
        assert not bad, "; ".join(bad)

    def helper_files():
        bases = (presets.PRESET_DIR, *homes)
        gone = [p for p, rel in helpers(content()) if not any((b / rel).is_file() for b in bases)]
        assert not gone, f"helper file missing: {', '.join(sorted(set(gone)))}"

    def host_loads():
        return preset().name

    def merge_order():
        chosen = preset()
        text = install.config_text(ANSWERS, BASE_BRANCH, chosen)
        assert presets.header(chosen.name) in text, "ravdo.toml does not record the preset"
        resolved = leaves(config.merge(config.DEFAULTS, tomllib.loads(text)))
        answers = leaves(install.answer_tables(ANSWERS, BASE_BRANCH))
        mine = leaves(chosen.config)
        wrong = {p for p, v in answers.items() if resolved.get(p) != v}
        wrong |= {p for p, v in mine.items() if p not in answers and resolved.get(p) != v}
        covered = set(answers) | set(mine)
        wrong |= {
            p
            for p, v in leaves(config.DEFAULTS).items()
            if not any(c[: len(p)] == p or p[: len(c)] == c for c in covered)
            and resolved.get(p) != v
        }
        # Answers win over the preset for every key they share.
        top = leaves(presets.compose({}, chosen.config, nested({p: f"answer:{p}" for p in mine})))
        wrong |= {p for p in mine if top.get(p) != f"answer:{p}"}
        assert not wrong, f"defaults < preset < answers broken at {dotted(wrong)}"

    def ownership():
        rules = preset().rules()
        data = config.merge(config.DEFAULTS, {"project": {"name": "conformance", "prefix": "CF"}})
        with tempfile.TemporaryDirectory(prefix="ravdo-preset-owned-") as tmp:
            mine = Path(tmp).resolve() / "existing"
            for rel, text in {"AGENTS.md": PROJECT_AGENTS, **PROJECT_FILES}.items():
                (mine / rel).parent.mkdir(parents=True, exist_ok=True)
                (mine / rel).write_text(text, encoding="utf-8")
            init.apply_blocks(mine, config.Config(mine, data), rules)
            agents = (mine / "AGENTS.md").read_text(encoding="utf-8")
            assert agents.startswith(PROJECT_AGENTS), "the project's AGENTS.md text changed"
            assert not rules or rules not in agents, "rules were added to an existing AGENTS.md"
            changed = [r for r, t in PROJECT_FILES.items() if (mine / r).read_text() != t]
            assert not changed, f"changed project files: {', '.join(changed)}"
            if not (init.REPO / "scaffold").is_dir():
                return "new AGENTS.md not checked: no scaffold in an installed project"
            fresh = mine.parent / "fresh"
            fresh.mkdir()
            init.apply_blocks(fresh, config.Config(fresh, data), rules)
            after = (fresh / "AGENTS.md").read_text(encoding="utf-8").split(blocks.MD[1])[-1]
            assert rules in after, "rules missing below the managed block of a new AGENTS.md"
        return ""

    for name, test in (
        ("describe changes nothing", described),
        ("known keys", known_keys),
        ("command values", command_values),
        ("helper files", helper_files),
        ("init loads it", host_loads),
        ("merge order", merge_order),
        ("project-file ownership", ownership),
    ):
        s.check(name, test)


def run(ref: str, cfg: config.Config | None = None) -> list[tuple[str, bool, str]]:
    """(check, passed, detail) for `ref` as `ravdo init --preset` would select it from `cfg`'s
    project; PresetError when nothing is selected. Describe runs in a fresh scratch project."""
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    choice = presets.locate(ref, cfg)
    with tempfile.TemporaryDirectory(prefix="ravdo-preset-conformance-") as tmp:
        root = Path(tmp).resolve()
        if choice.file:
            suite = adapter_conformance.Suite(None)
            checks(
                suite,
                lambda: presets.read(choice.file, ref),
                lambda: presets.load(str(choice.file), root),
                root,
                (choice.file.parent,),
            )
            return suite.results
        data = config.merge(config.DEFAULTS, {"project": {"name": "conformance", "prefix": "CF"}})
        found = choice.adapter
        scoped = presets.PresetAdapter(
            config.Config(root, data), found.name, found.path, in_process=found.in_process
        )
        suite = adapter_conformance.Suite(scoped)

        def raw():
            name = choice.name or scoped.capabilities()["presets"][0]
            out = suite.call("describe", payload={"name": name})
            return {"preset": out["preset"], **out["config"]}

        adapter_conformance.first(suite)
        checks(
            suite, raw, lambda: presets.describe(scoped, choice.name), root, (found.path.parent,)
        )
        adapter_conformance.last(suite)
        return suite.results


def main(cfg: config.Config, args: list[str]) -> int:
    if args[:1] != ["conformance"] or len(args) > 2:
        print(USAGE, file=sys.stderr)
        return 2
    recorded = presets.selected(cfg) if len(args) == 1 else None
    ref = args[1] if len(args) == 2 else (recorded or "generic")
    try:
        results = run(ref, cfg)
    except presets.PresetError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        if recorded:
            print(
                "ravdo: init records only the preset name. If it was selected by path, "
                "pass its path: ravdo preset conformance <path>",
                file=sys.stderr,
            )
        return 1
    print(f"preset {ref}")
    for name, ok, detail in results:
        line = f"{'ok      ' if ok else 'FAILED  '}{name}"
        print(line + (f": {detail}" if detail else ""))
    passed = sum(ok for _, ok, _ in results)
    print(f"preset conformance: {passed} of {len(results)} passed")
    return int(passed != len(results))
