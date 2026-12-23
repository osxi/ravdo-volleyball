# Presets

Reading tier: worker (read when you author or change a preset).

A preset is a TOML file in `.ravdo/presets/<name>.toml` (or any path) holding a stack's starting
`ravdo.toml` values, or an executable that describes the same content (the profile below).
`ravdo init` picks one and lays it between the defaults and your answers:
**defaults < preset < answers**. `--preset <name|path>` chooses it; without the flag the preset named
like the stack is used, else `generic` (with a note on stderr). Init records the name (never a
path) in the `# Preset: <name>` line at the top of `ravdo.toml`; `doctor` reports that line and the
bundled presets, without running any adapter.

## Format

Ordinary `ravdo.toml` tables plus a `[preset]` table:

```toml
[preset]
name = "generic"           # matches the file name
description = "one line"
project_rules = "text"     # appended to a new AGENTS.md under Project rules
gate_wording = "text"      # appended after the rules

[commands]                 # a command is a non-empty string, or left out
test = "..."
[check]
jobs = ["lint", "test"]
[board]
lanes = ["core"]
[board.roadmap_categories]
EN = "engineering"
[hotspots.files]           # path = line budget
```

Rules, enforced by `presets.problems` on load and by `tests/test_presets.py` for every bundled preset:

- Only keys from `config.DEFAULTS` (plus any key under `board.roadmap_categories`, `hotspots.files`,
  `check.extra`, `commands.override` and the other free-form tables). Values match the default's type.
- Command strings (`[commands]`, `[check.extra]`) are non-empty or absent.
- Keys `init` always answers (`project.*`, `board.backend`, `policy.base_branch`,
  `policy.push_after_integrate`, `licensing.mode`, `ravdo.*`) are refused: the answer would win anyway.
- Project rules reach a new `AGENTS.md` only; an existing one belongs to the project.
- `preset.name` is a simple name (letters, digits, `.`, `_`, `-`).

## Selection

`--preset <value>`, resolved before init writes anything (any failure refuses the install):

1. A path ending in `.toml` (relative to the current directory): a preset file.
2. Any other path: an executable preset adapter, asked for the first preset it lists.
3. A name: `ravdo-preset-<name>` in the project plugin directory (`.ravdo-plugins/`), then the
   bundled `presets/<name>.toml`, then `ravdo-preset-<name>` on PATH. Nothing found is an error;
   there is no fallback to another preset.

## Adapter profile (protocol 1)

The shared transport in [adapters.md](adapters.md) (ADR-0007): one process per call in the project
root, a JSON object on stdin and stdout, `RAVDO_ROOT`, `RAVDO_PROTOCOL=1`, `RAVDO_CONFIG` (the
default configuration at init time), the 120-second timeout. When init installs into a directory
that does not exist yet, describe runs in an empty scratch directory. No verb takes arguments.

| Verb | Input | Successful result |
| --- | --- | --- |
| `capabilities` | `{}` | `{protocol: 1, name, verbs: ["capabilities", "describe"], presets: [name, ...]}` |
| `describe` | `{name}` | `{preset: {name, description?, project_rules?, gate_wording?}, config: {tables}}` |

`presets` (required) lists the names the adapter describes, first the default. `describe` is
read-only. The host validates every result as it validates a TOML file: `preset.name` equals the
requested name, `config` holds no `preset` table and passes the rules above. Unknown result fields
are ignored (license findings are planned as one, RV-56). Errors are `{error, code?}` with exit 1:
`not-found` for a name it does not describe, `unsupported-verb`, `invalid-input`.

The bundled TOML presets are served by `ravdo-preset-toml` (in process when bundled; the executable
gives identical results). A bundled preset therefore passes the same suite as any adapter.

## Conformance

`ravdo preset conformance [name|path]` (default: the recorded preset, else `generic`) selects the
preset as init does and runs it in a scratch project with synthetic answers: describe changes
nothing, known keys, command values, init loads it, merge order (`install.config_text` keeps
defaults < preset < answers), and project-file ownership (`init.apply_blocks` leaves an existing
`AGENTS.md` and other project files alone and adds rules only below the managed block of a new
one). Executable adapters also get the shared capabilities and unknown-verb checks.
`tests/test_preset_profile.py` gates every bundled preset (in process and through the executable),
the independent `tests/fixtures/ravdo-preset-synthetic` adapter and a synthetic TOML file, and
proves the suite catches broken presets.
