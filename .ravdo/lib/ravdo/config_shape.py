"""CI guard: the ravdo.toml defaults shape may only change with a migration and a CHANGELOG line.

`framework/data/config_shape.json` is the shape of the last release: its version and the sorted
dotted key paths of config.DEFAULTS (empty tables are free-form and count as one key). When the
shape differs, a migration newer than the snapshot must exist and the CHANGELOG sections after
the snapshot must name every added or removed key. Refresh the snapshot when releasing.
"""

import json
from pathlib import Path

from . import changelog, config, migrations, versions

SNAPSHOT = "data/config_shape.json"


def shape(defaults: dict, prefix: str = "") -> list[str]:
    keys = []
    for name, value in defaults.items():
        path = f"{prefix}{name}"
        if isinstance(value, dict) and value:
            keys += shape(value, path + ".")
        else:
            keys.append(path)
    return sorted(keys)


def problems(defaults: dict, snapshot: dict, migration_versions: list[str], text: str) -> list[str]:
    old, now = snapshot["keys"], shape(defaults)
    if old == now:
        return []
    changed = sorted(set(old) ^ set(now))
    newer = [v for v in migration_versions if versions.compare(snapshot["version"], v) < 0]
    latest = max(newer, key=versions.parse) if newer else snapshot["version"]
    out = []
    if not newer:
        out.append(
            f"ravdo.toml shape changed ({', '.join(changed)}) without a migration newer than "
            f"{snapshot['version']}"
        )
    announced = "\n".join(changelog.entries(text, snapshot["version"], latest))
    missing = [key for key in changed if key not in announced]
    if missing:
        out.append(f"CHANGELOG has no line for changed ravdo.toml keys: {', '.join(missing)}")
    return out


def check_repo(framework: Path) -> list[str]:
    snapshot = json.loads((framework / SNAPSHOT).read_text())
    changelog_file = framework / "CHANGELOG.md"
    text = changelog_file.read_text() if changelog_file.is_file() else ""
    found = [m.version for m in migrations.pending(framework, "0", "999999")]
    return problems(config.DEFAULTS, snapshot, found, text)
