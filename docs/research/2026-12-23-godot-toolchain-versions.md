# Godot toolchain versions

Date: 2026-12-23

**Question.** Which Godot, GdUnit4 and gdtoolkit versions should the project pin?

**Found.**

| Tool | Latest release | License |
| --- | --- | --- |
| Godot | 4.8 (2026-12-10); newest 4.7 patch is 4.7.2 (2026-08-18) | MIT |
| GdUnit4 | 6.2.3 (2026-11-01) | MIT |
| gdtoolkit | 4.8.0 (2026-12-13), needs Python 3.11+ | MIT |

- GdUnit4 lists 6.2.x as compatible with Godot 4.5 through 4.7.1. Neither 4.7.2 nor 4.8 is listed.
- Its unreleased 7.0.0 branch lists a 4.8 development build.

**Not verified.** Nothing was installed or run. Godot 4.7.2 with GdUnit4 6.2.3 is expected to work
because 4.7.2 is a patch release, but the toolchain task must confirm it. 4.7.1 is the fallback.

**Sources.** GitHub releases and repository metadata for `godotengine/godot`,
`godot-gdunit-labs/gdUnit4` and `Scony/godot-gdscript-toolkit`; the GdUnit4 README compatibility
table; the PyPI page for `gdtoolkit`.
