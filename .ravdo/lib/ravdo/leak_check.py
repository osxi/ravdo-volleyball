"""Repository leak gate; identifiers stay exclusively in an ignored local regex file."""

import re
import subprocess
import sys
from pathlib import Path

PATTERNS_FILE = "leak-patterns.local.txt"


def git(root: Path, *args: str, data: bytes | None = None) -> bytes:
    return subprocess.run(
        ["git", *args], cwd=root, input=data, capture_output=True, check=True
    ).stdout


def main(root: Path) -> int:
    try:
        return scan(root)
    except (OSError, UnicodeError, subprocess.CalledProcessError):
        print("leak check: failed to read repository or patterns (details withheld)")
        return 1


def scan(root: Path) -> int:
    tracked = git(root, "ls-files", "-z").split(b"\0")
    old_patterns = git(root, "log", "--all", "--format=", "--name-only", "--", PATTERNS_FILE)
    if PATTERNS_FILE.encode() in tracked or old_patterns.strip():
        print("leak check: patterns file is tracked or present in history; remove before sharing")
        return 1
    path = root / PATTERNS_FILE
    if not path.exists():
        print(f"leak check: skipped ({PATTERNS_FILE} absent)")
        return 0
    if path.is_symlink():
        print("leak check: patterns file must be a regular local file")
        return 1
    git(root, "check-ignore", "-q", "--", PATTERNS_FILE)
    patterns = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            patterns.append(re.compile(line))
        except re.error:
            print(f"leak check: invalid regex on patterns line {n} (details withheld)")
            return 1
    if not patterns:
        print("leak check: patterns file has no regexes")
        return 1

    def matches(data: bytes) -> bool:
        text = data.decode("utf-8", errors="replace")
        return any(p.search(text) for p in patterns)

    # Never echo matched text or paths: those can themselves contain an identifier.
    for rel in filter(None, tracked):
        if matches(rel):
            print("leak check: match in a tracked path (details withheld)")
            return 1
        file = root / rel.decode("utf-8", errors="surrogateescape")
        if file.is_file() and not file.is_symlink() and matches(file.read_bytes()):
            print("leak check: match in tracked content (details withheld)")
            return 1
    history = git(root, "log", "--all", "--format=%B", "--name-only", "--no-renames", "-z")
    if matches(history):
        print("leak check: match in a historical message or path (details withheld)")
        return 1
    # Batch once rather than spawning a process per historical file or commit.
    objects = git(root, "rev-list", "--objects", "--all", "--no-object-names")
    staged = git(root, "ls-files", "--stage", "-z")
    objects += b"".join(
        entry.split(b"\t", 1)[0].split()[1] + b"\n" for entry in staged.split(b"\0") if entry
    )
    batch = git(root, "cat-file", "--batch", data=objects)
    offset = 0
    while offset < len(batch):
        end = batch.index(b"\n", offset)
        _, kind, size = batch[offset:end].split()
        offset = end + 1
        length = int(size)
        if kind == b"blob" and matches(batch[offset : offset + length]):
            print("leak check: match in staged or historical content (details withheld)")
            return 1
        offset += length + 1
    print("leak check: clean (tracked files, paths and all reachable history)")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path.cwd()))
