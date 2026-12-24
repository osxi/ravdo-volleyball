# Development

## Set up

1. Install Godot 4.7.2 (standard build, not .NET) from
   <https://godotengine.org/download/archive/4.7.2-stable/>. Put it on your PATH as `godot`, or set
   the `GODOT` environment variable to the binary.
2. Install Python 3.11 or newer.
3. Run `.ravdo/ravdo setup`. It installs gdtoolkit into `.venv/` and GdUnit4 into
   `addons/gdUnit4/` at pinned versions, and verifies the GdUnit4 checksum. Git ignores both.

The first `.ravdo/ravdo` command in a new clone needs the network: it downloads the pinned version of
the ravdo workflow into `.ravdo/` and verifies its checksum. Later clones on the same computer reuse
that download.

Playing the game needs only step 1: open the project in Godot and press Play.

## Commands

| Command | What it does |
| --- | --- |
| `.ravdo/ravdo run` | Starts the game |
| `.ravdo/ravdo test` | Runs the tests without a window |
| `.ravdo/ravdo lint` | Checks style and formatting |
| `.ravdo/ravdo format` | Formats the code |
| `.ravdo/ravdo shot` | Plays a scripted match in a window and saves a picture of each screen to `reports/shot/` |
| `.ravdo/ravdo smoke` | Starts the game without a window and fails on any Godot error |
| `.ravdo/ravdo check` | Runs everything required before a commit |
| `sh tools/dev.sh frame` | Remakes the README picture from a picture in `reports/shot/` (see below) |
| `sh tools/build.sh` | Builds the game for three systems (see below) |

The `.ravdo/ravdo` commands call `tools/dev.sh`, which also holds the pinned versions.

## README picture

`docs/images/match.png` is a real picture of the game inside a drawn window. The title bar, buttons,
border and shadow come from `tools/frame.gd`, not from macOS, and only the bottom corners of the game
picture are rounded. To remake it:

1. Run `.ravdo/ravdo shot` and look at `reports/shot/3-hit.png`. The sparks differ on every run.
2. Run `sh tools/dev.sh frame`. It opens a window for a moment and replaces `docs/images/match.png`.

To use another picture or write elsewhere, name both:
`sh tools/dev.sh frame reports/shot/2-rally.png reports/framed.png`.

## Builds

`sh tools/build.sh` writes one zip each for macOS, Windows and Linux to `build/dist/`, with the
license notices inside. It needs Godot 4.7.2 exactly. The first run downloads Godot's export
templates (1.3 GB) to `build/` and checks them by SHA-512. The builds are not signed by a
registered developer, so macOS and Windows warn before the first start.
