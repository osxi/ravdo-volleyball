"""`.ravdo/lock.json`: what was installed, from where, and a hash of every managed file (ADR-0002).

The bytes are deterministic: sorted keys and paths, two-space indent, a final newline, no
timestamps or target paths, sha256 over file bytes. Managed files are the files under `.ravdo/`
(the lock, local prices and Python caches excepted); project plugins live outside it and are never
listed.
"""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

PATH = ".ravdo/lock.json"
# Applied prices belong to the project, even though they live beside the shipped seed.
LOCAL_PRICES = ".ravdo/data/telemetry_prices.local.json"
# What a pinned install (pinned.py) leaves in a clone whose project went back to a committed one.
UNPACKING = (".ravdo/unpacked.local.txt", ".ravdo/unpack.local.lock")
# Installed from a ravdo checkout; keep its path out of the lock (privacy, determinism).
LOCAL = "local"
SCP_STYLE = re.compile(r"^[\w.-]+@[\w.-]+:(?!//)[^\s?#]+$")  # user@host:path (CDR-0005)


def digest(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def managed_files(root: Path) -> dict[str, str]:
    """Project-relative POSIX path -> digest for every managed file under root/.ravdo."""
    out = {}
    for path in sorted((root / ".ravdo").rglob("*")):
        rel = path.relative_to(root).as_posix()
        if (
            not path.is_file()
            or rel in (PATH, LOCAL_PRICES, *UNPACKING)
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
    # No index refresh: a stopped init kills this git, which would leave index.lock behind.
    dirty = git("--no-optional-locks", "status", "--porcelain", "--", *paths).stdout.strip()
    return head.stdout.strip() + ("-dirty" if dirty else "")


def write(root: Path, version: str, source: str, commit: str) -> str:
    """Write the lock for root/.ravdo; returns its project-relative path."""
    (root / PATH).write_bytes(
        render(version, source, commit, managed_files(root)).encode("utf-8")
    )  # no newline translation
    return PATH


def clean_origin(raw: str) -> str:
    """The lock source for an origin URL (CDR-0005): https, ssh:// or scp-style only, https
    userinfo, ssh password, query and fragment dropped; anything else is LOCAL."""
    raw = raw.strip()
    if SCP_STYLE.match(raw):
        return raw
    try:
        parts = urlsplit(raw)
        host, port = parts.hostname, parts.port
    except ValueError:
        return LOCAL
    if parts.scheme not in ("https", "ssh") or not host or any(c.isspace() for c in raw):
        return LOCAL
    if ":" in host:
        host = f"[{host}]"
    user = parts.username if parts.scheme == "ssh" and parts.username else ""
    netloc = (f"{user}@" if user else "") + host + (f":{port}" if port else "")
    return urlunsplit((parts.scheme, netloc, parts.path, "", ""))


def origin_source(repo: Path) -> str:
    """Cleaned `origin` URL of the checkout at repo; LOCAL without git, origin or a network URL."""
    done = subprocess.run(
        ["git", "-C", str(repo), "config", "--get", "remote.origin.url"],
        capture_output=True,
        text=True,
        check=False,
    )
    return clean_origin(done.stdout) if done.returncode == 0 else LOCAL
