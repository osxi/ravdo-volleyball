"""`ravdo changelog accept <version> [--file <path>]`: record a reviewed correction of a released
section (RV-228).

The `changelog` check refuses a line that a release tag does not have. This command pins the
section as it stands by its hash in .ravdo-changelog.json, which the project commits; the check
passes the section while it matches, and compares it with the tag again after any other change.
The file is [project] changelog, or with --file one that `changelog_check.py <path>` guards
(RV-242).
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

from . import changelog_check, gitattributes
from .config import Config

USAGE = "usage: ravdo changelog accept <version> [--file <path>]"


class Refused(Exception):
    pass


def main(cfg: Config, args: list[str]) -> int:
    if "--help" in args or "-h" in args:
        print(USAGE)
        print("\nRecord a reviewed correction of a released changelog section, so that check")
        print(f"passes it while it stays as it is. Commit {changelog_check.RECORD}.")
        print("The file is [project] changelog. --file <path> names another one, from the project")
        print("root, that a job running changelog_check.py <path> guards.")
        return 0
    match args:
        case ["accept", version] if not version.startswith("-"):
            source, value = "[project] changelog", None
        case ["accept", version, "--file", value]:
            source = "--file"
        case _:
            print(USAGE, file=sys.stderr)
            return 2
    if value is None:
        value = cfg.get("project", "changelog", default=gitattributes.DEFAULT)
        name = gitattributes.normalize(value)
    else:
        name = project_path(cfg.root, value)
    try:
        if name is None:
            raise Refused(f"{source} {value!r} names no file in the project")
        accept(cfg.root, name, version.removeprefix("v"))
    except Refused as err:
        print(f"changelog accept: {err}; nothing written", file=sys.stderr)
        return 1
    return 0


def project_path(root: Path, value: str) -> str | None:
    """`value`, relative to `root` or absolute, as the name the record uses (the way
    changelog_check.py names its argument when run in `root`); None when it is not under `root`."""
    relative = os.path.relpath(os.path.abspath(root / value), root)
    return gitattributes.normalize(Path(relative).as_posix())


def accept(root: Path, name: str, version: str) -> None:
    """Show how the `version` section of root/name differs from its tag and record its hash."""
    file = root / name
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as err:
        raise Refused(f"cannot read {name} ({type(err).__name__})") from None
    # Bad headings can move a section's end, so the lines under review would not be the section.
    headings = changelog_check.problems(text) + changelog_check.hidden_releases(
        file.resolve(), text
    )
    if headings:
        found = "; ".join(f"{name}:{n}: {message}" for n, message in headings)
        raise Refused(f"fix the headings first ({found})")
    body = changelog_check.releases(text).get(version)
    if body is None:
        raise Refused(f"no '## {version}' section in {name}")
    baseline = changelog_check.tagged_section(file.resolve(), version)
    if baseline is None:
        raise Refused(
            f"no tag v{version} or {version} holds '## {version}', so check does not compare it"
        )
    tag, released = baseline
    added = changelog_check.new_lines(body, released)
    if not added:
        refusal = f"'## {version}' has no line that tag {tag} lacks: nothing to accept"
        try:
            old = version in changelog_check.records(root).get(name, {})
        except ValueError:
            old = False  # `check` reports a record it cannot use
        if old:
            refusal += (
                f", and {changelog_check.RECORD} still accepts a correction of it, which could "
                f'return unnoticed; delete "{version}" under "{name}" there and commit the file'
            )
        raise Refused(refusal)
    record = root / changelog_check.RECORD
    if record.is_symlink() or (record.exists() and not record.is_file()):
        raise Refused(f"{changelog_check.RECORD} is not a regular file")
    try:
        data = changelog_check.records(root)
    except ValueError as err:
        raise Refused(f"cannot use {changelog_check.RECORD} ({err}); fix or restore it") from None
    digest = changelog_check.section_hash(body)
    if data.get(name, {}).get(version) == digest:
        print(f"changelog accept: '## {version}' in {name} is already accepted")
        return
    print(f"changelog accept: '## {version}' in {name} differs from tag {tag}:")
    for line in (Counter(released) - Counter(line for _, line in body)).elements():
        print(f"  removed  {line}")
    for n, line in added:
        print(f"  added    {line}  (line {n})")
    data.setdefault(name, {})[version] = digest
    content = json.dumps(data, sort_keys=True, indent=2) + "\n"
    try:
        record.write_bytes(content.encode("utf-8"))  # no newline translation
    except OSError as err:
        raise Refused(f"cannot write {changelog_check.RECORD} ({type(err).__name__})") from None
    print(
        f"changelog accept: recorded the section's hash in {changelog_check.RECORD}; "
        "commit it with the changelog"
    )
