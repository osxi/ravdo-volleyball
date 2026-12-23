"""Refuse a changelog that a union merge has combined (RV-188) or a tagged release section
that gained lines (RV-212).

`ravdo check` runs this as its `changelog` step on [project] changelog, the file that gets the
union rule (RV-211). To guard another file, from the project root:

    python3 changelog_check.py <changelog>

With `merge=union`, a release that edits the `## Unreleased` line while another branch adds an
entry under it merges without a conflict and keeps both lines. The result has two Unreleased
headings, or a release heading beside the Unreleased one: out of order, or with no blank line
between the sections. All three fail here. A changelog with no Unreleased heading passes this
part when each `## ` heading has a blank line above it. A `## ` line inside a code fence or an
HTML comment is not a heading, here and below (RV-224). Two stray markers can hide a release
heading that way, so a version with no visible heading whose hidden `## <version>` line is also
in its tag's file fails (RV-240). A missing space in `##<version>` also fails when that version
has no readable section and its tag's file has the heading (RV-273), even without a record entry.

A union merge can also leave normal headings and put an entry in the release section: when the
release added a new Unreleased heading above the version, or the entry went at the section end.
The text alone does not show that, so each `## <version>` section is compared with the same
section in its git tag, `v<version>` or `<version>`: a line the tag does not have fails. A
section no tag holds is not compared, and nothing is ever moved.

A reviewed correction of a released section is the exception (RV-228): `ravdo changelog accept`
records the section's hash in .ravdo-changelog.json in the project root (the current directory
when run as a script), and the section passes while it matches that hash. Once the section has no
line the tag lacks, that entry excuses nothing but would let the same correction back in, so it
fails until someone deletes it (RV-243). An entry for a version without a section fails too
(RV-252); where a line names that version as a hidden or malformed heading would, the line is
reported instead, with no advice to delete the entry. For a file given to the script, `ravdo
changelog accept <version> --file <changelog>` records the hash (RV-242).

`ravdo check` also has an `acceptance record` step, whatever the settings for the `changelog` step
are: an entry whose path from the project root is no file in the project fails it (RV-257).
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path

SECTION = re.compile(r"^##\s")
UNRELEASED = re.compile(r"^##\s+\[?unreleased\b", re.I)
VERSION = re.compile(r"^##\s+\[?v?(\d+(?:\.\d+)*(?:-[0-9A-Za-z][0-9A-Za-z.-]*)?)(?=[\]\s(:]|$)")
# A fence or comment opener, with what precedes it on the line: indent, maybe a list marker.
OPENER = re.compile(r"^( {0,3}(?:(?:[-*+]|\d{1,9}[.)])[ \t]+)?)(```+(?=[^`]*$)|~~~+|<!--)")
CLOSER = re.compile(r"^(\s*)(```+|~~~+)\s*$")
# A `#` or HTML heading of any shape, also quoted, in a list or after a marker; `#12` is not one.
HASH = re.compile(r"^(?:[ \t>]|<!--|```+|~~~+|(?:[-*+]|\d{1,9}[.)])[ \t])*(?:##|#(?!\d)|<h[1-6]\b)")
UNDERLINE = re.compile(r"^ {0,3}(?:=+|-+)[ \t]*$")  # makes the line above it a heading
DATE = re.compile(r"\d{4}-\d\d-\d\d")
RECORD = ".ravdo-changelog.json"  # {changelog path: {version: hash}}, tracked by the project
ACCEPT = ".ravdo/ravdo changelog accept <version>"


def closes(opened: str, line: str, nested: bool) -> bool:
    """Whether `line` closes the block that `opened` began."""
    if opened == "<!--":
        return "-->" in line
    fence = CLOSER.match(line)
    return bool(fence) and fence[2].startswith(opened) and (nested or len(fence[1]) <= 3)


def headings(lines: list[str]) -> list[int]:
    """Numbers of the `## ` lines that are headings: not in a code fence or an HTML comment.

    Only a block opened at the start of a line hides them. A block that is indented or follows a
    list marker hides none, and ends at the next unindented line that does not close it, as a
    list item does. A block that hides and is still open at the end is a mistake that can mispair
    the ones above it, so then every `## ` line counts.
    """
    every, shown = [], []
    opened, nested = None, False
    for n, line in enumerate(lines, 1):
        section = SECTION.match(line)
        if section:
            every.append(n)
            if nested:
                opened = None
        if opened:
            if closes(opened, line, nested):
                opened = None
                continue
            if not (nested and line[:1].strip()):
                continue
            opened = None
        if section:
            shown.append(n)
        start = OPENER.match(line)
        # `<!-->` and `<!-- x -->` close on their own line.
        if start and not (start[2] == "<!--" and "-->" in line[start.start(2) + 2 :]):
            opened, nested = start[2], bool(start[1])
    return every if opened and not nested else shown


def problems(text: str) -> list[tuple[int, str]]:
    """(line number, message) for every heading problem, in file order."""
    lines = text.splitlines()
    sections = headings(lines)
    unreleased = [n for n in sections if UNRELEASED.match(lines[n - 1])]
    out = []
    if len(unreleased) > 1:
        where = ", ".join(map(str, unreleased))
        out.append(
            (unreleased[1], f"{len(unreleased)} '## Unreleased' headings (lines {where}); keep one")
        )
    if unreleased and unreleased[0] != sections[0]:
        out.append((unreleased[0], "'## Unreleased' must be the first '## ' section"))
    for n in sections:
        if n > 1 and lines[n - 2].strip():
            out.append((n, f"no blank line above '{lines[n - 1].strip()}'"))
    return sorted(out)


def releases(text: str) -> dict[str, list[tuple[int, str]]]:
    """{version: [(line number, line)]}: the non-blank lines under each version heading,
    versions in file order."""
    out: dict[str, list[tuple[int, str]]] = {}
    body = None
    lines = text.splitlines()
    sections = set(headings(lines))
    for n, line in enumerate(lines, 1):
        if n in sections:
            heading = VERSION.match(line)
            body = out.setdefault(heading.group(1), []) if heading else None
        elif body is not None and line.strip():
            body.append((n, line.rstrip()))
    return out


def tagged(file: Path, tag: str) -> str | None:
    """`file` as `tag` holds it; None without git, a repository, the tag or the file in it."""
    # A git hook sets GIT_DIR, which would make git resolve ./ against the wrong directory.
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE")}
    try:
        done = subprocess.run(
            ["git", "cat-file", "blob", f"refs/tags/{tag}:./{file.name}"],
            cwd=file.parent,
            env=env,
            capture_output=True,
            check=False,
        )
        return done.stdout.decode("utf-8-sig") if done.returncode == 0 else None
    except (OSError, UnicodeError):
        return None


def tagged_section(file: Path, version: str) -> tuple[str, list[str]] | None:
    """(tag, lines) of the `version` section in the release tag that holds one."""
    for tag in (f"v{version}", version):
        text = tagged(file, tag)
        if text is not None:
            found = releases(text).get(version)
            if found is not None:
                return tag, [line for _, line in found]
    return None


def tag_with_heading(file: Path, version: str) -> str | None:
    """The `version` release tag whose file has a `## <version>` line, hidden or not."""
    for tag in (f"v{version}", version):
        for line in (tagged(file, tag) or "").splitlines():
            heading = VERSION.match(line)
            if heading and heading.group(1) == version:
                return tag
    return None


def hidden_releases(file: Path, text: str) -> list[tuple[int, str]]:
    """(line number, message) for each tagged version whose `## <version>` lines are all in a
    code fence or HTML comment, so releases() has no section to compare with the tag."""
    shown = releases(text)
    first: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        heading = VERSION.match(line)
        if heading and heading.group(1) not in shown:
            first.setdefault(heading.group(1), n)
    out = []
    for version, n in first.items():
        tag = tag_with_heading(file, version)
        if tag:
            message = (
                f"'## {version}' is only inside a code fence or HTML comment, so its section "
                f"is not compared with tag {tag}"
            )
            out.append((n, message))
    return out


def malformed_releases(file: Path, text: str) -> list[tuple[int, str]]:
    """Tagged versions with no readable section because `##<version>` lacks its space."""
    shown = releases(text)
    first: dict[str, int] = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.startswith("##") or SECTION.match(line):
            continue
        heading = VERSION.match("## " + line[2:])
        if heading and heading[1] not in shown:
            first.setdefault(heading[1], n)
    out = []
    for version, n in first.items():
        tag = tag_with_heading(file, version)
        if tag:
            out.append(
                (
                    n,
                    f"missing space after '##' in '##{version}', so its section is not "
                    f"compared with tag {tag}; restore '## {version}' outside code fences "
                    "and comments",
                )
            )
    return out


def unread_heading(lines: list[str], version: str) -> int | None:
    """Number of the first line that names `version` as its heading would, hidden or malformed.
    An entry or a link reference that only mentions it, and another version's heading, do not."""
    # Not part of a longer version: 10.2.0, 0.2.0.1 and 0.2.0-rc.1 do not name 0.2.0.
    token = rf"(?<![0-9A-Za-z.])[vV]?{re.escape(version)}(?!\.?\d|-?[A-Za-z])"
    named = re.compile(token)
    # The heading text without its `##`: [0.2.0] - date, **0.2.0**.
    bare = re.compile(rf"^[ \t>]*[\[*_]*{token}[\]*_]*[ \t]*(?:[-(\u2013\u2014].*)?$")
    for n, line in enumerate(lines, 1):
        read = VERSION.match(line)
        if read:
            # `## 0.2.0-2026-01-02` reads as a pre-release, but is 0.2.0 with its date glued on,
            # and `## 2026-01-02 0.2.0` reads as the date.
            before, _, after = read[1].partition(f"{version}-")
            glued = not before and DATE.fullmatch(after)
            dated = DATE.fullmatch(read[1]) and named.search(line, read.end(1))
            if read[1] == version or glued or dated:
                return n
        elif named.search(line) and (
            HASH.match(line) or bare.match(line) or (n < len(lines) and UNDERLINE.match(lines[n]))
        ):
            return n
    return None


def leftover_entries(
    text: str, accepted: dict[str, str], hidden: list[tuple[int, str]], path: str, name: str
) -> list[str]:
    """A message for each `accepted` version that has no section in `text`, unless `hidden`
    (from hidden_releases()) already reports its heading."""
    lines = text.splitlines()
    sections = releases(text)
    reported = {VERSION.match(lines[n - 1])[1] for n, _ in hidden}
    out = []
    for version in accepted:
        if version in sections:
            continue
        # A key that does not start with a digit matches no section, whatever the file says.
        n = unread_heading(lines, version) if version[:1].isdigit() else None
        if n is None:
            out.append(
                f"{path} has no '## {version}' section, but {RECORD} still accepts a correction "
                "of it; restore the section, or, if it was removed on purpose, delete "
                f'"{version}" under "{name}" there and commit the file'
            )
        elif version not in reported:
            out.append(
                f"{path}:{n}: this line names {version}, but no heading is read as "
                f"'## {version}' and {RECORD} accepts a correction of it under \"{name}\"; make "
                "it that heading, outside code fences and comments, or reword it if the section "
                "is gone"
            )
    return out


def record_step(root: Path) -> int:
    """The `check` step for root/RECORD itself: every path that accepts a version is a file in
    the project. It reads no changelog, so no changelog setting turns it off."""
    from . import gitattributes  # here: run as a script, this file has no package

    try:
        accepted = records(root)
    except ValueError as err:
        print(f"changelog check: cannot use {RECORD} ({err}); fix or restore it")
        return 1
    failed = 0
    for path, versions in accepted.items():
        name = gitattributes.normalize(path)  # None: absolute, with "..", or no file path
        # os.path.isfile is False, not an error, for a path the system cannot look up.
        if not versions or (name and os.path.isfile(root / name)):
            continue
        sections = ", ".join(f"'## {version}'" for version in versions)
        print(
            f"changelog check: no file in the project at {path}, but {RECORD} still accepts a "
            f"correction of {sections} in it; restore the file, or, if it was removed or moved "
            f'on purpose, delete "{path}" there and commit the record'
        )
        failed = 1
    return failed


def new_lines(body: list[tuple[int, str]], released: list[str]) -> list[tuple[int, str]]:
    """The entries of `body` that the `released` lines do not cover, each line once per copy."""
    left = Counter(released)
    new = []
    for n, line in body:
        if left[line]:
            left[line] -= 1
        else:
            new.append((n, line))
    return new


def section_hash(body: list[tuple[int, str]]) -> str:
    """What an acceptance pins: the lines of a releases() section, in order. The heading, blank
    lines, trailing space and line endings are not part of it."""
    text = "\n".join(line for _, line in body)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def records(root: Path) -> dict[str, dict[str, str]]:
    """The accepted hashes in root/RECORD, {} without the file; ValueError when it is unusable."""
    try:
        data = json.loads((root / RECORD).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except OSError as err:
        raise ValueError(type(err).__name__) from None
    if not isinstance(data, dict) or not all(
        isinstance(versions, dict) and all(isinstance(h, str) for h in versions.values())
        for versions in data.values()
    ):
        raise ValueError("not {changelog: {version: hash}}")
    return data


def release_problems(
    file: Path, text: str, accepted: dict[str, str]
) -> tuple[list[tuple[int, str]], int, list[str], list[tuple[str, str]], str | None]:
    """Compare each version section with its release tag: (problems, sections compared, versions
    that pass on their `accepted` hash, (version, tag) of each section with an `accepted` hash but
    no new line, the version of the first (newest) section when no tag holds it)."""
    out, compared, excused, stale, unguarded = [], 0, [], [], None
    for i, (version, body) in enumerate(releases(text).items()):
        baseline = tagged_section(file, version)
        if baseline is None:
            if i == 0:
                unguarded = version
            continue
        tag, lines = baseline
        new = new_lines(body, lines)
        if new and accepted.get(version) == section_hash(body):
            excused.append(version)
            continue
        compared += 1
        if not new and version in accepted:
            stale.append((version, tag))
        if new:
            count = "1 line" if len(new) == 1 else f"{len(new)} lines"
            verb = "is" if len(new) == 1 else "are"
            message = f"{count} in '## {version}' {verb} not in tag {tag}, first: {new[0][1]}"
            out.append((new[0][0], message))
            if version in accepted:
                message = f"'## {version}' changed after it was accepted in {RECORD}"
                out.append((new[0][0], message))
    return out, compared, excused, stale, unguarded


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: changelog_check.py <changelog>")
        return 2
    # The record names the changelog by its path from the project root.
    name = Path(os.path.relpath(os.path.abspath(argv[0]))).as_posix()
    # accept takes only a file under the project root, so there is no command for any other.
    inside = name.split("/")[0] != ".."
    command = f"{ACCEPT} --file {shlex.quote(name)}" if inside else None
    return report(Path.cwd(), Path(argv[0]), argv[0], name, command)


def guard(root: Path, changelog, setting=True) -> int:
    """The `check` step for [project] changelog. A file that does not exist (a new project) and
    a value gitattributes.py writes no rule for both pass, with a line saying why. `setting` is
    [check] changelog_guard: `check` leaves the step out only when it is false."""
    from . import gitattributes  # here: run as a script, this file has no package

    if setting is not True:
        print(
            f"changelog check: warning: [check] changelog_guard {setting!r} is not true or "
            "false; the guard stays on"
        )
    name = gitattributes.normalize(changelog)
    if name is None:
        print(
            f"changelog check: warning: [project] changelog {changelog!r} is not a file path "
            "inside the project; nothing checked"
        )
        return 0
    if not (root / name).is_file():
        print(f"changelog check: no file at {name}; nothing to check")
        return 0
    return report(root, root / name, name, name, ACCEPT)


def report(root: Path, file: Path, path: str, name: str, command: str | None) -> int:
    """Print the verdict on `file`, naming it `path`; root/RECORD knows it as `name`, and
    `command` accepts a correction of it."""
    try:
        text = file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as err:
        print(f"changelog check: cannot read {path} ({type(err).__name__})")
        return 1
    try:
        accepted, unusable = records(root).get(name, {}), None
    except ValueError as err:
        accepted, unusable = {}, str(err)
    headings = problems(text)
    added, compared, excused, stale, unguarded = release_problems(file.resolve(), text, accepted)
    if headings:
        stale = []  # a stray heading can cut a section short, so it only seems to match
    hidden = hidden_releases(file.resolve(), text)
    malformed = malformed_releases(file.resolve(), text)
    # As for stale entries, the headings come first.
    leftover = [] if headings else leftover_entries(text, accepted, hidden, path, name)
    for n, message in sorted(headings + added + hidden + malformed):
        print(f"changelog check: {path}:{n}: {message}")
    if headings:
        print("After fixing the headings, check that each entry is in the right section.")
    if hidden:
        print(
            "Remove the stray fence or comment marker that hides the release heading, then run "
            "check again: its lines can show as new in the section above until then."
        )
    if added:
        hint = (
            "A tagged release does not change: move each new entry under '## Unreleased', "
            "or restore the released line."
        )
        if command:
            hint += (
                f" Only for a deliberate, reviewed correction, run `{command}` and commit "
                "the record."
            )
        print(hint)
    if unusable:
        print(f"changelog check: cannot use {RECORD} ({unusable}); fix or restore it")
    for version in excused:
        print(f"changelog check: '## {version}' matches the hash accepted in {RECORD}")
    for version, tag in stale:
        print(
            f"changelog check: '## {version}' has no line that tag {tag} lacks, but {RECORD} "
            "still accepts a correction of it, which could return unnoticed; delete "
            f'"{version}" under "{name}" there and commit the file'
        )
    for message in leftover:
        print(f"changelog check: {message}")
    if unguarded:
        print(
            f"changelog check: note: no tag v{unguarded} or {unguarded} holds '## {unguarded}', "
            "so entries added to it are not detected; tag the release"
        )
    if headings or added or hidden or malformed or unusable or stale or leftover:
        return 1
    if compared:
        noun = "section" if compared == 1 else "sections"
        print(f"changelog check: no new lines in {compared} tagged release {noun}")
    print("changelog check: headings are ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
