"""Lightweight secret/PII scanner for repository files. Heuristic; not a guarantee.

Scans git-tracked and untracked-unignored files. Allow a line with `# privacy-ok`.
"""

import re
import subprocess
from pathlib import Path

PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "AWS key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "GitHub token": re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),
    "API key (sk-)": re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{24,}"),
    "generic secret assignment": re.compile(
        r"(?i)(api[_-]?key|secret|passw(or)?d|token)\s*[:=]\s*[\"'][^\"']{12,}[\"']"
    ),
    "email address": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "US phone": re.compile(r"\b\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    "home path": re.compile(r"/home/[a-z][a-z0-9_-]*(?:/|$)|/Users/[A-Za-z][^/\s]*/|C:\\Users\\"),
}
# Synthetic placeholders are fine.
HOME_ALLOW = re.compile(r"^/home/(user|example)(?:/|$)")
EMAIL_ALLOW = re.compile(r"@(example\.(com|org|net)|users\.noreply\.github\.com|anthropic\.com)$")
# What follows the host of an SSH git remote: ":owner/repo", or a quote closing a bare prefix.
REMOTE_PATH = re.compile(r""":(?:["'`]|[\w.-]+/[\w.-]+)""")
SSH_URL_PATH = re.compile(r"/[\w.-]+/[\w.-]+")
SKIP_PREFIXES: tuple[str, ...] = ()  # project additions: [privacy] skip_prefixes
SKIP_SUFFIXES = (".png", ".jpg", ".ogg", ".wav", ".ttf", ".otf", ".import", ".uid", ".svg")


def files(root: Path, skip_prefixes: tuple[str, ...] = ()) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return [
        f
        for f in out.splitlines()
        if not f.startswith(SKIP_PREFIXES + skip_prefixes)
        and not f.endswith(SKIP_SUFFIXES)
        and not f.endswith("/privacy_scan.py")
    ]


def lock_source(rel: str, line: str) -> bool:
    """The lock's cleaned source line may carry an ssh user (`git@host:path`, CDR-0005)."""
    return rel == ".ravdo/lock.json" and line.startswith('  "source": ')


def allowed_email(line: str, m: re.Match, allow_emails: tuple[str, ...]) -> bool:
    """A placeholder or allowed address, or the `git@host` of an SSH git remote."""
    return bool(
        (
            m.group(0).startswith("git@")
            and (
                REMOTE_PATH.match(line, m.end())
                or (line[: m.start()].endswith("ssh://") and SSH_URL_PATH.match(line, m.end()))
            )
        )
        or EMAIL_ALLOW.search(m.group(0))
        or m.group(0).lower().endswith(allow_emails)
    )


def main(
    root: Path, skip_prefixes: tuple[str, ...] = (), allow_emails: tuple[str, ...] = ()
) -> int:
    hits = 0
    for rel in files(root, skip_prefixes):
        path = root / rel
        if not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if "privacy-ok" in line:
                continue
            for name, pat in PATTERNS.items():
                if name == "email address":
                    # Every match counts: an allowed one must not hide a later address.
                    if lock_source(rel, line) or all(
                        allowed_email(line, m, allow_emails) for m in pat.finditer(line)
                    ):
                        continue
                elif name == "home path":
                    # Likewise: a placeholder must not hide a later home path.
                    if all(HOME_ALLOW.match(m.group(0)) for m in pat.finditer(line)):
                        continue
                elif not pat.search(line):
                    continue
                print(f"{rel}:{n}: possible {name}")
                hits += 1
    if hits:
        print(f"{hits} possible sensitive item(s). Remove them or mark with `privacy-ok`.")
        return 1
    print("privacy scan: clean")
    return 0
