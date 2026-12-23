"""Read CHANGELOG.md: one `## <version>` section per release, newest first."""

import re

from . import versions

HEADING = re.compile(r"^##\s+\[?(\d+(?:\.\d+)*)\]?(?:\s.*)?$")


def sections(text: str) -> list[tuple[str, str]]:
    """(version, section text with its heading) in file order."""
    out: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        match = HEADING.match(line)
        if match:
            out.append((match.group(1), [line]))
        elif out:
            out[-1][1].append(line)
    return [(v, "\n".join(lines).strip()) for v, lines in out]


def entries(changelog_text: str, old: str, new: str) -> list[str]:
    """Sections for old < version <= new, newest first."""
    due = [
        (v, body)
        for v, body in sections(changelog_text)
        if versions.compare(old, v) < 0 and versions.compare(v, new) <= 0
    ]
    due.sort(key=lambda item: versions.parse(item[0]), reverse=True)
    return [body for _, body in due]
