"""`node-tool licenses`: the license each locked dependency declares (RV-56, RV-369).

Prints {"dependencies": [{"name", "version", "license"}]} for the licensing check, which applies
the allowlist. The argument is the package manager node-tool picked. For npm, reads
npm-shrinkwrap.json or package-lock.json, and an installed package.json only where the lock entry
names no license and the versions match. pnpm, yarn and bun lockfiles name no license, so there it
is always the installed package.json of the locked name and version. A license it cannot read is
null: never guessed from LICENSE text, never fetched. An absent optional package with explicit
OS/CPU/libc constraints excluding this host is reported as not judged, and so is what only such a
package needs in a yarn 4 lockfile (RV-393). Exits 2 when it cannot list every dependency.
"""

import glob
import json
import os
import sys

from optional_platforms import not_judged, other_systems
from other_lockfiles import READERS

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
    return report(found)


def report(found: set[tuple[str, str, str]]) -> list[dict]:
    return [{"name": n, "version": v, "license": x or None} for n, v, x in sorted(found)]


class Installed:
    """Every package in the project's node_modules folders, also those of its workspaces."""

    def __init__(self):
        self.any = False
        self.licenses: dict[tuple, set[str]] = {}  # by (name, version); "" is unknown
        self.bundled: dict[tuple, set[tuple]] = {}  # what a package ships in its own node_modules
        self.optional: set[str] = set()
        self.required: set[str] = set()
        for root, folders, _ in os.walk("."):
            if "node_modules" in folders:
                self.scan(f"{root}/node_modules")
            folders[:] = [f for f in folders if f != "node_modules" and not f.startswith(".")]

    def scan(self, node_modules: str) -> set[tuple]:
        """Index the packages in a node_modules folder; the (name, version, license) of each."""
        found = set()
        for folder in subfolders(node_modules):
            path = f"{node_modules}/{folder}"
            if folder in (".pnpm", ".bun"):  # their stores: <store>/<id>/node_modules/<name>
                for package in subfolders(path):
                    if "node_modules" in subfolders(f"{path}/{package}"):
                        found |= self.scan(f"{path}/{package}/node_modules")
            elif folder.startswith("@"):
                for name in subfolders(path):
                    found |= self.package(f"{path}/{name}", f"{folder}/{name}")
            elif not folder.startswith("."):
                found |= self.package(path, folder)
        return found

    def package(self, path: str, folder: str) -> set[tuple]:
        try:
            with open(f"{path}/package.json", encoding="utf-8-sig") as source:
                package = json.load(source)
        except (OSError, ValueError):
            package = {}
        if not isinstance(package, dict):
            package = {}
        name, version, license = (package.get(key) for key in ("name", "version", "license"))
        if not (isinstance(name, str) and isinstance(version, str)):
            name, version, license = folder, "", ""
        license = license if isinstance(license, str) else ""
        self.any = True
        self.licenses.setdefault((name, version), set()).add(license)
        self.references(package)
        inner = set()
        if "node_modules" in subfolders(path):
            inner = self.scan(f"{path}/node_modules")
        if package.get("bundledDependencies") or package.get("bundleDependencies"):
            self.bundled.setdefault((name, version), set()).update(inner)
        return {(name, version, license), *inner}

    def references(self, package: dict):
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            if isinstance(package.get(key), dict):
                self.required.update(package[key])
        if isinstance(package.get("optionalDependencies"), dict):
            self.optional.update(package["optionalDependencies"])


def subfolders(path: str) -> list[str]:
    """The folders in `path`, without links: they point at a workspace or into a store."""
    try:
        with os.scandir(path) as entries:
            return [entry.name for entry in entries if entry.is_dir(follow_symlinks=False)]
    except OSError as err:
        fail(f"cannot read {path}: {err}")


def workspace_manifests(manifest: dict) -> list[dict]:
    """The manifests of the project's own workspaces."""
    patterns = manifest.get("workspaces")
    if isinstance(patterns, dict):
        patterns = patterns.get("packages")
    manifests = []
    for pattern in patterns if isinstance(patterns, list) else []:
        for path in glob.glob(f"{pattern}/package.json", recursive=True):
            manifests.append(read_object(path))
    return manifests


def installed_dependencies(manager: str, manifest: dict) -> list[dict]:
    """The dependencies in a lockfile that names no licenses, with those of the installed copies."""
    lockfile, read = READERS[manager]
    if not os.path.isfile(lockfile):
        fail("bun.lockb is binary and cannot be read; run bun install --save-text-lockfile")
    try:
        with open(lockfile, encoding="utf-8-sig") as source:
            text = source.read()
            packages, listed = read(text)
            incompatible = other_systems(manager, text)
    except (OSError, ValueError) as err:
        fail(f"cannot read {lockfile}: {err}")
    declared = {name for key in INSTALLED for name in manifest.get(key, {})}
    missing = declared - listed
    if missing:
        missing -= {str(package.get("name")) for package in workspace_manifests(manifest)}
    if missing:
        fail(f"{lockfile} does not list {', '.join(sorted(missing))}; run {manager} install")
    if not packages:
        return []
    if any(os.path.exists(path) for path in (".pnp.cjs", ".pnp.js")):
        fail(
            "Plug'n'Play installs have no node_modules folder to read licenses from; install with "
            "nodeLinker: node-modules (yarn) or node-linker=isolated (pnpm), or remove "
            "[commands].licenses from ravdo.toml to check registered files only"
        )
    installed = Installed()
    installed.references(manifest)
    for package in workspace_manifests(manifest):
        installed.references(package)
    if not installed.any:
        fail(f"{lockfile} names no licenses and nothing is installed here; run {manager} install")
    found = set()
    for package in packages:
        found |= {(*package, license) for license in installed.licenses.get(package, {""})}
        found |= installed.bundled.get(package, set())
    result = report(found)
    present = {name for name, _ in installed.licenses}
    absent = installed.optional - installed.required - present
    excluded = {(name, version) for name, version in incompatible if name in absent}
    try:
        unjudged = not_judged(manager, text, excluded)
    except ValueError as err:
        fail(f"cannot read {lockfile}: {err}")
    for dep in result:
        name, package = dep["name"], (dep["name"], dep["version"])
        # An installed copy is judged, also one whose package.json cannot be read.
        if package in unjudged and not {package, (name, "")} & installed.licenses.keys():
            dep["not_judged"] = "optional dependency for another system"
    return result


def dependencies(manager: str) -> list[dict]:
    manifest = read_object("package.json")
    for key in DECLARED:
        if not isinstance(manifest.get(key, {}), dict):
            fail(f"cannot read package.json: {key} is not an object")
    if manager in READERS:
        return installed_dependencies(manager, manifest)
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


print(json.dumps({"dependencies": dependencies(sys.argv[1])}))
