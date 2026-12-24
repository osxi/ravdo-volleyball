"""What pnpm, yarn and bun lockfiles lock, for dependency_licenses.py (RV-369).

Each reader takes the lockfile's text and returns (packages, listed): the (name, version) pairs it
locks, without the project's own folders, and the names the root package's dependencies go by.
None of these files names a license. A reader raises ValueError on anything it does not know,
so a format change is an error and never a shorter list. The YAML reader knows only the subset
pnpm and yarn write (ADR-0003: standard library only).
"""

import json
import re
from urllib.parse import unquote

Locked = tuple[set[tuple[str, str]], set[str]]

# A key ends at the first colon that a space or the end of the line follows.
KEY = re.compile(
    r"""("(?:\\.|[^"\\])*"|'(?:''|[^'])*'|(?!-\s)[^\s"'#\[\]{}&*!|>%@`,?].*?)\s*:(?:\s+(.*))?"""
)
QUOTED = re.compile(r""""(?:\\.|[^"\\])*"|'(?:''|[^'])*'""")
BLOCK_TEXT = re.compile(r"[|>][-+\d]*")
CLASSIC_PATTERN = r'(?:"(?:\\.|[^"\\])*"|[^\s",:]+)'
CLASSIC_ENTRY = re.compile(rf"{CLASSIC_PATTERN}(?:, {CLASSIC_PATTERN})*:")
CLASSIC_FIELD = re.compile(rf"  ({CLASSIC_PATTERN})(?::| (.+))")


def scalar(text: str) -> str:
    if text[0] in "\"'":
        if not QUOTED.fullmatch(text):
            raise ValueError(f"unexpected value {text[:60]!r}")
        return json.loads(text) if text[0] == '"' else text[1:-1].replace("''", "'")
    if text[0] in "&*!" or (text[0] in "{[" and text[-1] not in "}]"):
        raise ValueError(f"unexpected value {text[:60]!r}")
    return text


def yaml(text: str) -> dict:
    """Nested mappings of strings. A list becomes [], block text "" and {a: b} stays as written."""
    lines = []
    for line in text.split("\n"):
        body = line.strip()
        if body and not body.startswith("#"):
            lines.append((len(line) - len(line.lstrip(" ")), body))
    if lines and lines[0][1] == "---":
        lines.pop(0)
    if (0, "---") in lines:
        raise ValueError("more than one YAML document")
    at = 0

    def skip_deeper(indent: int):
        nonlocal at
        while at < len(lines) and lines[at][0] > indent:
            at += 1

    def value(rest: str, indent: int):
        nonlocal at
        if BLOCK_TEXT.fullmatch(rest):
            skip_deeper(indent)
            return ""
        if rest:
            return {} if rest == "{}" else scalar(rest)
        if at == len(lines) or lines[at][0] < indent:
            return ""
        inner, first = lines[at]
        if first.startswith("- "):
            while at < len(lines) and lines[at][0] == inner and lines[at][1].startswith("- "):
                at += 1
                skip_deeper(inner)
            return []
        return mapping(inner) if inner > indent else ""

    def mapping(indent: int) -> dict:
        nonlocal at
        found = {}
        while at < len(lines) and lines[at][0] == indent:
            body = lines[at][1]
            at += 1
            if body.startswith("? "):  # a key over 1024 characters; its value is on the next line
                key = body[2:]
                if at == len(lines) or lines[at][0] != indent or lines[at][1][0] != ":":
                    raise ValueError(f"unexpected line {body[:60]!r}")
                rest = lines[at][1][1:].strip()
                if KEY.fullmatch(rest):
                    lines[at] = (indent + 2, rest)
                    rest = ""
                else:
                    at += 1
            elif match := KEY.fullmatch(body):
                key, rest = match[1], match[2] or ""
            else:
                raise ValueError(f"unexpected line {body[:60]!r}")
            key = scalar(key)
            if key in found:
                raise ValueError(f"{key!r} is there twice")
            found[key] = value(rest, indent)
        if at < len(lines) and lines[at][0] > indent:
            raise ValueError(f"unexpected indent at {lines[at][1][:60]!r}")
        return found

    found = mapping(0)
    if at < len(lines):
        raise ValueError(f"unexpected line {lines[at][1][:60]!r}")
    return found


def table(parent: dict, key: str) -> dict:
    found = parent.get(key) or {}
    if not isinstance(found, dict) or parent.get(key) == []:
        raise ValueError(f"{key} is not a mapping")
    return found


def split(text: str) -> tuple[str, str]:
    """name@spec, where a scoped name starts with an @ of its own."""
    at = text.find("@", 1)
    if at < 0:
        raise ValueError(f"{text[:60]!r} is not name@version")
    return text[:at], text[at + 1 :]


def is_local(spec: str) -> bool:
    """Whether a spec names a folder of the user's, which the npm command does not report either."""
    if spec.startswith("file:"):
        path = re.split("#|::", spec)[0]
        return not path.endswith((".tgz", ".tar.gz", ".tar"))
    return spec.startswith(("workspace:", "link:", "portal:", "root:"))


def pnpm_package(key: str, entry: dict, version: str) -> tuple[str, str] | None:
    """The locked identity across pnpm formats, or None for a local directory."""
    if not isinstance(entry, dict) or not isinstance(entry.get("resolution"), str):
        raise ValueError(f"{key!r} has no resolution")
    if re.search(r"[{,]\s*type: directory\s*[,}]", entry["resolution"]):
        return None
    # 9: name@1.0.0; 6: /name@1.0.0(peer@2.0.0); 5: /name/1.0.0_peer@2.0.0. What does not come
    # from the registry has fields for the version and, before 9, the name.
    if version[0] == "9":
        name, locked = split(key.split("(")[0])
    elif not key.startswith("/"):
        name, locked = entry.get("name"), entry.get("version")
    elif version[0] == "6":
        name, locked = split(key[1:].split("(")[0])
    else:
        name, _, locked = key[1:].rpartition("/")
        locked = locked.split("_")[0]
    locked = entry.get("version") or locked
    if not (name and locked and isinstance(name, str) and isinstance(locked, str)):
        raise ValueError(f"{key!r} has no name and version")
    return name, locked


def pnpm(text: str) -> Locked:
    lock = yaml(text)
    version = str(lock.get("lockfileVersion"))
    if not re.fullmatch(r"[569]\.\d+", version):
        raise ValueError(f"lockfileVersion {version} is not one this command knows (5, 6 or 9)")
    packages = set()
    entries = table(lock, "packages")
    for key in table(lock, "snapshots"):  # 9 only: each package once more, with its peers
        if key.split("(")[0] not in entries:
            raise ValueError(f"packages has no entry for {key!r}")
    for key, entry in entries.items():
        if package := pnpm_package(key, entry, version):
            packages.add(package)
    root = table(table(lock, "importers"), ".") if "importers" in lock else lock
    listed = set()
    for kind in ("dependencies", "devDependencies", "optionalDependencies"):
        for name, chosen in table(root, kind).items():
            ref = str(chosen.get("version") if isinstance(chosen, dict) else chosen).split("(")[0]
            # An alias or a URL is the whole key in 9; before 9, only an empty list is noticed.
            known = {ref, f"{name}@{ref}"} & set(entries) if version[0] == "9" else entries
            if ref.startswith("link:") or known:
                listed.add(name)
    return packages, listed


def yarn(text: str) -> Locked:
    if re.search(r"^__metadata:", text, re.MULTILINE):
        return yarn_berry(text)
    if re.search(r"^# yarn lockfile v1\s*$", text, re.MULTILINE):
        return yarn_classic(text)
    raise ValueError("neither a yarn 1 lockfile nor one of yarn 2 and newer")


def yarn_berry(text: str) -> Locked:
    packages, names, root = set(), set(), None
    for key, entry in yaml(text).items():
        if key == "__metadata":
            continue
        names |= {split(descriptor)[0] for descriptor in key.split(", ")}
        if not isinstance(entry, dict) or not all(
            entry.get(field) and isinstance(entry[field], str)
            for field in ("version", "resolution")
        ):
            raise ValueError(f"{key!r} has no version and resolution")
        name, spec = split(entry["resolution"])
        if spec == "workspace:.":
            root = set(table(entry, "dependencies"))
        if not is_local(spec):
            packages.add((name, entry["version"]))
    if root is None:
        raise ValueError("it has no entry for the project itself")
    return packages, root & names


class BerryGraph:
    """Which entry of a lockfile of yarn 2 and newer needs which (RV-393). A node is its key."""

    def __init__(self, text: str):
        self.packages: dict[str, tuple[str, str]] = {}
        self.workspaces: list[str] = []
        # (name, range, optional); the range of a peer is None: whatever its parent chose
        self.needs: dict[str, list[tuple[str, str | None, bool]]] = {}
        self.names: dict[str, set[str]] = {}
        self.descriptors: dict[str, set[str]] = {}
        for key, entry in yaml(text).items():
            if key == "__metadata":
                continue
            name, spec = split(entry["resolution"])
            self.packages[key] = (name, entry["version"])
            if spec.startswith("workspace:"):
                self.workspaces.append(key)
            self.needs[key] = needs = []
            for kind, meta in (
                ("dependencies", "dependenciesMeta"),
                ("peerDependencies", "peerDependenciesMeta"),
            ):
                marks = table(entry, meta)
                for name, wanted in table(entry, kind).items():
                    if not isinstance(wanted, str):
                        raise ValueError(f"{key!r} has no range for {name!r}")
                    optional = table(marks, name).get("optional") == "true"
                    needs.append((name, wanted if kind == "dependencies" else None, optional))
            for descriptor in key.split(", "):
                name, wanted = split(descriptor)
                self.names.setdefault(name, set()).add(key)
                source = descriptor
                while True:
                    # What follows :: ties the range to the folder it is relative to.
                    source = source.split("::")[0]
                    self.descriptors.setdefault(source, set()).add(key)
                    name, wanted = split(source)
                    if not wanted.startswith("patch:"):
                        break
                    # A patch needs what it patches. A package that needs that may get the patch:
                    # yarn applies its own patches, and `resolutions`, without a word in the entry.
                    source = unquote(wanted.removeprefix("patch:").split("#")[0])
                    needs.append((*split(source), False))

    def resolve(self, name: str, wanted: str) -> set[str]:
        """The entries a range may stand for; none when the lockfile does not say."""
        wanted = wanted.split("::")[0]
        for descriptor in (f"{name}@{wanted}", f"{name}@npm:{wanted}"):  # yarn 3 omits npm:
            if descriptor in self.descriptors:
                return self.descriptors[descriptor]
        return set()


def yarn_classic(text: str) -> Locked:
    entries: list[tuple[list[str], dict]] = []
    for line in text.split("\n"):
        line = line.rstrip()
        if not line or line.startswith("#"):
            continue
        field = CLASSIC_FIELD.fullmatch(line)
        if CLASSIC_ENTRY.fullmatch(line):
            patterns = re.findall(CLASSIC_PATTERN, line[:-1])
            entries.append(([json.loads(p) if p[0] == '"' else p for p in patterns], {}))
        elif entries and field:
            entries[-1][1][field[1]] = field[2]
        elif not (entries and line.startswith("    ")):  # deeper: what the package depends on
            raise ValueError(f"unexpected line {line[:60]!r}")
    packages, listed = set(), set()
    for patterns, fields in entries:
        listed |= {split(pattern)[0] for pattern in patterns}
        version = fields.get("version")
        if not version:
            raise ValueError(f"{patterns[0]!r} has no version")
        name, spec = split(patterns[0])
        if is_local(spec):
            continue
        if spec.startswith("npm:"):  # alias@npm:name@range
            target = spec.removeprefix("npm:")
            name = split(target)[0] if "@" in target[1:] else target
        packages.add((name, scalar(version)))
    return packages, listed


def bun(text: str) -> Locked:
    # JSON with trailing commas; a string is matched first, so a comma inside one stays.
    plain = re.sub(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', lambda m: m[1] or "", text)
    lock = json.loads(plain)
    entries = lock.get("packages") if isinstance(lock, dict) else None
    if not isinstance(entries, dict):
        raise ValueError("it has no packages list")
    packages = set()
    for key, entry in entries.items():
        if not (isinstance(entry, list) and entry and isinstance(entry[0], str)):
            raise ValueError(f"{key!r} is not a package entry")
        name, spec = split(entry[0])
        if not is_local(spec):
            packages.add((name, spec))
    return packages, set(entries)


# The files that make node-tool pick each package manager.
READERS = {"pnpm": ("pnpm-lock.yaml", pnpm), "yarn": ("yarn.lock", yarn), "bun": ("bun.lock", bun)}
