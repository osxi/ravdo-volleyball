"""Licensing check: third-party files must be registered, allowed, hashed and credited.

Driven by [licensing] in ravdo.toml (policy in docs/process/licensing.md). Heuristic on purpose:
it proves the paperwork is consistent, not that a license is correctly identified.
"""

import hashlib
import subprocess
import tomllib
from pathlib import Path

MODES = ("open", "closed")
FIELDS = ("path", "source", "author", "license", "date", "modification", "hash")


def tracked(root: Path) -> list[str]:
    """Tracked and untracked-unignored files, the same view the privacy scan takes."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return out.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]


def load_registry(path: Path) -> tuple[list[dict], list[str]]:
    if not path.is_file():
        return [], []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        return [], [f"{path.name}: cannot read registry: {exc}"]
    return [e for e in data.get("file", []) if isinstance(e, dict)], []


def problems(root: Path, lic: dict) -> list[str]:
    errs: list[str] = []
    if lic.get("mode") not in MODES:
        errs.append(f"[licensing] mode must be one of {', '.join(MODES)}, not {lic.get('mode')!r}")
    allowed = {x.lower() for x in lic.get("allowlist", [])}
    entries, load_errs = load_registry(root / lic["registry"])
    errs += load_errs
    credits = root / lic["credits"]
    credited = credits.read_text(encoding="utf-8", errors="replace") if credits.is_file() else None
    registered = set()
    for e in entries:
        rel = str(e.get("path", "")).strip()
        registered.add(rel)
        label = rel or "(entry without a path)"
        errs += [
            f"{label}: registry field '{f}' is missing or empty"
            for f in FIELDS
            if not str(e.get(f, "")).strip()
        ]
        name = str(e.get("license", "")).strip()
        if name and name.lower() not in allowed:
            errs.append(
                f"{label}: license {name} is not on the allowlist ({', '.join(lic['allowlist'])})"
            )
        target = root / rel
        if rel and not target.is_file():
            errs.append(f"{label}: registered file is missing")
        elif (
            rel
            and e.get("hash")
            and hashlib.sha256(target.read_bytes()).hexdigest() != str(e["hash"]).lower()
        ):
            errs.append(f"{label}: sha256 hash does not match the file")
        if rel and (credited is None or rel not in credited):
            errs.append(f"{label}: not credited in {lic['credits']}")
    prefixes = tuple(lic.get("third_party", []))
    for rel in tracked(root):
        if prefixes and rel.startswith(prefixes) and rel not in registered:
            errs.append(f"{rel}: third-party file is not registered in {lic['registry']}")
    return errs


def main(root: Path, lic: dict) -> int:
    errs = problems(root, lic)
    for line in errs:
        print(line)
    return 1 if errs else 0
