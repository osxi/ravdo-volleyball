"""`node-tool licenses`: the license each dependency locked by npm declares (RV-56).

Prints {"dependencies": [{"name", "version", "license"}]} for the licensing check, which applies
the allowlist. Reads npm-shrinkwrap.json or package-lock.json, and an installed package.json only
where the lock entry names no license and the versions match. A license it cannot read is null:
never guessed from LICENSE text, never fetched. Exits 2 when it cannot list every dependency.
"""

import json
import os
import sys

LOCKS = ("npm-shrinkwrap.json", "package-lock.json")  # the first present wins, as in npm
INSTALLED = ("dependencies", "devDependencies", "optionalDependencies")  # locked by name
DECLARED = (*INSTALLED, "peerDependencies")


def fail(message: str):
    print(f"node-tool licenses: {message}", file=sys.stderr)
    sys.exit(2)


def read_object(path: str) -> dict:
    try:
        with open(path, encoding="utf-8-sig") as source:
            value = json.load(source)
    except (OSError, ValueError) as err:
        fail(f"cannot read {path}: {err}")
    if not isinstance(value, dict):
        fail(f"cannot read {path}: not a JSON object")
    return value


def installed_license(folder: str, version: str):
    """The license of the package installed in `folder`, if it is the locked version."""
    path = f"{folder}/package.json"
    if not version or not os.path.isfile(path):
        return None
    package = read_object(path)
    return package.get("license") if package.get("version") == version else None


def locked(lockfile: str, packages: dict) -> list[dict]:
    found = set()
    for key, entry in packages.items():
        if not isinstance(entry, dict):
            fail(f"cannot read {lockfile}: entry {key!r} is not an object")
        # The project itself and its workspace folders sit outside node_modules; links point there.
        if not (key.startswith("node_modules/") or "/node_modules/" in key) or entry.get("link"):
            continue
        name = str(entry.get("name") or key.rsplit("node_modules/", 1)[1])
        version = str(entry.get("version") or "")
        license = entry["license"] if "license" in entry else installed_license(key, version)
        found.add((name, version, license if isinstance(license, str) else ""))
    return [{"name": n, "version": v, "license": x or None} for n, v, x in sorted(found)]


def dependencies() -> list[dict]:
    manifest = read_object("package.json")
    for key in DECLARED:
        if not isinstance(manifest.get(key, {}), dict):
            fail(f"cannot read package.json: {key} is not an object")
    lockfile = next((path for path in LOCKS if os.path.isfile(path)), None)
    if lockfile is None:
        if manifest.get("workspaces") or any(manifest.get(key) for key in DECLARED):
            fail(
                "package.json declares dependencies but there is no lockfile here "
                f"({' or '.join(LOCKS)}); run npm install"
            )
        return []
    packages = read_object(lockfile).get("packages")
    if not isinstance(packages, dict):
        fail(f"{lockfile} has no packages list (lockfileVersion 1?); run npm install with npm 7+")
    missing = sorted(
        name
        for key in INSTALLED
        for name in manifest.get(key, {})
        if f"node_modules/{name}" not in packages
    )
    if missing:
        fail(f"{lockfile} does not list {', '.join(missing)}; run npm install")
    return locked(lockfile, packages)


print(json.dumps({"dependencies": dependencies()}))
