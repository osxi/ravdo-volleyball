"""`.ravdo/lock.json`: what was installed, from where, and a hash of every managed file (ADR-0002).

The bytes are deterministic: sorted keys and paths, two-space indent, a final newline, no
timestamps or target paths, sha256 over file bytes. Managed files are the files under `.ravdo/`
(the lock, local prices and Python caches excepted); project plugins live outside it and are never
listed.
"""

import hashlib
import json
import subprocess
from pathlib import Path

PATH = ".ravdo/lock.json"
# Applied prices belong to the project, even though they live beside the shipped seed.
LOCAL_PRICES = ".ravdo/data/telemetry_prices.local.json"
# Installed from a ravdo checkout; keep its path out of the lock (privacy, determinism).
LOCAL = "local"


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def managed_files(root: Path) -> dict[str, str]:
    """Project-relative POSIX path -> digest for every managed file under root/.ravdo."""
    out = {}
    for path in sorted((root / ".ravdo").rglob("*")):
        rel = path.relative_to(root).as_posix()
        if (
            not path.is_file()
            or rel in (PATH, LOCAL_PRICES)
            or "__pycache__" in path.parts
            or path.suffix == ".pyc"
        ):
            continue
        out[rel] = digest(path)
    return out


def render(version: str, source: str, source_commit: str, files: dict[str, str]) -> str:
    data = {
        "files": dict(sorted(files.items())),
        "source": source,
        "source_commit": source_commit,
        "version": version,
    }
    return json.dumps(data, sort_keys=True, indent=2) + "\n"


def source_commit(repo: Path, paths: tuple[str, ...] = ("framework", "scaffold")) -> str:
    """Checkout HEAD, with -dirty when `paths` have uncommitted changes; "" outside git."""

    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=False
        )

    head = git("rev-parse", "HEAD")
    if head.returncode:
        return ""
    dirty = git("status", "--porcelain", "--", *paths).stdout.strip()
    return head.stdout.strip() + ("-dirty" if dirty else "")


def write(root: Path, version: str, source: str, commit: str) -> str:
    """Write the lock for root/.ravdo; returns its project-relative path."""
    (root / PATH).write_bytes(
        render(version, source, commit, managed_files(root)).encode("utf-8")
    )  # no newline translation
    return PATH
