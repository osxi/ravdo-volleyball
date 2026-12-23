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

**Verified in RV-2 (2026-12-23).** Godot 4.7.2 imports the project and runs the GdUnit4 6.2.3 suite
headless on macOS (Apple silicon). gdtoolkit 4.8.0 lints and formats the code. The 4.7.1 fallback
is not needed. Windows and Linux have not been tried.

**Sources.** GitHub releases and repository metadata for `godotengine/godot`,
`godot-gdunit-labs/gdUnit4` and `Scony/godot-gdscript-toolkit`; the GdUnit4 README compatibility
table; the PyPI page for `gdtoolkit`.
