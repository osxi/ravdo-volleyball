"""`ravdo licensing add`: register one third-party file and credit it (RV-55).

The user states the license, source and author; nothing here guesses them. Both new texts are
built and validated before either file is written, so a refusal changes nothing.
"""

import argparse
import datetime
import hashlib
import os
import re
import sys
import tomllib
from pathlib import Path

from . import licensing, tomlwrite
from .config import Config

USAGE = """usage: ravdo licensing add <file> --license NAME --source URL-OR-TEXT --author NAME
       [--modification TEXT] [--date YYYY-MM-DD] [--update]"""
HEADER = re.compile(r"(?m)^[ \t]*\[\[[ \t]*file[ \t]*\]\][^\n]*\n?")


class Refused(Exception):
    pass


def main(cfg: Config, args: list[str]) -> int:
    if "--help" in args or "-h" in args:
        print(USAGE)
        print("\nAdd a file's sha256 to the licensing registry and its line to the credits file.")
        print("--update replaces the entry of a file that is already registered differently.")
        return 0
    if args[:1] != ["add"]:
        print(USAGE, file=sys.stderr)
        return 2
    parser = argparse.ArgumentParser(usage=USAGE[7:], add_help=False, allow_abbrev=False)
    parser.add_argument("file")
    for name in ("license", "source", "author", "modification", "date"):
        parser.add_argument(f"--{name}")
    parser.add_argument("--update", action="store_true")
    try:
        opts = parser.parse_args(args[1:])
    except SystemExit as stop:
        return int(stop.code or 0)
    try:
        add(cfg.root, cfg.get("licensing"), opts)
    except Refused as err:
        print(f"licensing add: {err}; nothing written", file=sys.stderr)
        return 1
    return 0


def stated(opts: argparse.Namespace) -> dict[str, str]:
    """The fields the user gave, checked: the three required ones and any optional ones."""
    missing = [f"--{n}" for n in ("license", "source", "author") if not getattr(opts, n)]
    fields = {}
    for name in ("license", "source", "author", "modification", "date"):
        value = getattr(opts, name)
        if value is None:
            continue
        value = value.strip()
        if not value:
            missing.append(f"--{name}")
        elif not value.isprintable():
            raise Refused(f"--{name} must be one line of printable text")
        fields[name] = value
    if missing:
        names = ", ".join(dict.fromkeys(missing))
        raise Refused(f"state {names}; ravdo never guesses a license, source or author")
    if "date" in fields:
        try:
            datetime.date.fromisoformat(fields["date"])
        except ValueError:
            raise Refused("--date must be YYYY-MM-DD") from None
    return fields


def project_file(root: Path, value: str) -> tuple[str, Path]:
    """(root-relative name, path) of a regular file inside the project. `value` is read from the
    current folder. Folder links are followed; a file link keeps its name, as git lists it."""
    given = Path.cwd() / value
    path = given.parent.resolve() / given.name
    real = path.resolve()
    if not path.is_relative_to(root) or not real.is_relative_to(root):
        raise Refused(f"{value} is outside the project")
    if not real.is_file():
        raise Refused(f"{value} is not a file")
    rel = path.relative_to(root).as_posix()
    if not rel.isprintable():
        raise Refused("the file name must be printable text")
    return rel, real


def read(path: Path) -> str | None:
    if not path.exists():
        return None
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as err:
        raise Refused(f"cannot read {path.name} ({type(err).__name__})") from None


def add(root: Path, lic: dict, opts: argparse.Namespace) -> None:
    given = stated(opts)
    allowed = {name.lower(): name for name in lic["allowlist"]}
    if given["license"].lower() not in allowed:
        names = ", ".join(lic["allowlist"])
        raise Refused(f"license {given['license']} is not on the allowlist ({names})")
    given["license"] = allowed[given["license"].lower()]
    rel, target = project_file(root, opts.file)
    registry, credits = root / lic["registry"], root / lic["credits"]
    if target in (registry.resolve(), credits.resolve()):
        raise Refused(f"{rel} is the registry or the credits file")
    old_registry, old_credits = read(registry), read(credits)
    errs = licensing.load_registry(registry)[1]
    if errs:
        raise Refused(errs[0])
    try:
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
    except OSError as err:
        raise Refused(f"cannot read {rel} ({type(err).__name__})") from None
    new_registry, entry, previous = registered(old_registry or "", rel, digest, given, opts.update)
    changed = previous is not None and any(
        previous.get(f) != entry[f] for f in ("author", "license")
    )
    new_credits = credited(old_credits, rel, f"- {rel}: {entry['author']}, {entry['license']}",
                           changed)  # fmt: skip
    writes = [
        (path, old, new)
        for path, old, new in (
            (registry, old_registry, new_registry),
            (credits, old_credits, new_credits),
        )
        if new != old and (old is not None or new)
    ]
    write_all(writes)
    if not writes:
        print(f"licensing add: {rel} is already registered and credited")
    else:
        names = ", ".join(path.relative_to(root).as_posix() for path, _, _ in writes)
        print(f"licensing add: {rel} ({entry['license']}): wrote {names}")


def registered(
    text: str, rel: str, digest: str, given: dict[str, str], update: bool
) -> tuple[str, dict, dict | None]:
    """(new registry text, the file's entry, its entry before or None)."""
    data = tomllib.loads(text)
    entries = data.get("file", [])
    if not isinstance(entries, list):
        raise Refused("the registry's `file` is not a list of [[file]] tables")
    found = [
        i
        for i, e in enumerate(entries)
        if isinstance(e, dict) and str(e.get("path", "")).strip() == rel
    ]
    if len(found) > 1:
        raise Refused(f"the registry lists {rel} more than once; remove the extra entries")
    previous = entries[found[0]] if found else None
    defaults = {"date": datetime.date.today().isoformat(), "modification": "none"}
    kept = {k: v for k, v in (previous or {}).items() if str(v).strip()}
    entry = {**defaults, **kept, **given, "path": rel, "hash": digest}
    if previous is not None:
        same = str(previous.get("hash", "")).lower() == digest and all(
            str(previous.get(k, "")).lower() == v.lower()
            if k == "license"
            else str(previous.get(k, "")) == v
            for k, v in given.items()
        )
        # A matching entry that lacks a field is filled in, or the check would still fail.
        if same and all(str(previous.get(f, "")).strip() for f in licensing.FIELDS):
            return text, previous, previous
        if not same and not update:
            raise Refused(
                f"{rel} is already registered with another hash or statement; "
                "pass --update to replace its entry"
            )
    expected = list(entries)
    if previous is None:
        expected.append({f: entry[f] for f in licensing.FIELDS})
        entry = expected[-1]
        gap = "" if not text else "\n" if text.endswith("\n") else "\n\n"
        lines = "".join(f"{f} = {tomlwrite.string(entry[f])}\n" for f in licensing.FIELDS)
        new = f"{text}{gap}[[file]]\n{lines}"
    else:
        expected[found[0]] = entry
        new = replaced(text, found[0], previous, entry)
    try:
        written = tomllib.loads(new)
    except tomllib.TOMLDecodeError:
        written = None
    if written != {**data, "file": expected}:
        raise Refused("cannot edit the registry safely; write it as [[file]] tables")
    return new, entry, previous


def replaced(text: str, index: int, previous: dict, entry: dict) -> str:
    """`text` with the changed fields of its `index`th [[file]] table; all else stays."""
    heads = list(HEADER.finditer(text))
    if index >= len(heads):
        return text  # not [[file]] tables: the comparison with the expected data refuses it
    start = heads[index].start()
    end = heads[index + 1].start() if index + 1 < len(heads) else len(text)
    block = text[start:end]
    for field in licensing.FIELDS:
        if field in previous and previous[field] == entry[field]:
            continue
        line = f"{field} = {tomlwrite.string(str(entry[field]))}"
        block, count = re.subn(
            rf"(?m)^[ \t]*{field}[ \t]*=[^\r\n]*", lambda _, line=line: line, block, count=1
        )
        if not count:
            head = HEADER.match(block).group()
            block = f"{head.rstrip()}\n{line}\n{block[len(head) :]}"
    return text[:start] + block + text[end:]


def credited(text: str | None, rel: str, line: str, changed: bool) -> str:
    """The credits text holding `rel`'s line. An existing line is replaced only when `changed`."""
    body = "# Credits\n\n" if text is None else text
    mine = re.compile(rf"(?m)^- {re.escape(rel)}:[^\r\n]*")
    if mine.search(body):
        return mine.sub(lambda _: line, body) if changed else body
    end = "" if body.endswith("\n") else "\n"
    return f"{body}{end}{line}\n"


def write_all(writes: list[tuple[Path, str | None, str]]) -> None:
    """Write each (path, old text, new text); on a failure put the earlier ones back."""
    done: list[tuple[Path, str | None]] = []
    made: list[Path] = []
    try:
        for path, old, new in writes:
            if not path.parent.exists():
                path.parent.mkdir(parents=True)
                made.append(path.parent)
            replace_file(path.resolve(), new)
            done.append((path, old))
    except OSError as err:
        for written, old in done:
            if old is None:
                written.unlink()
            else:
                replace_file(written.resolve(), old)
        for folder in made:
            if not any(folder.iterdir()):
                folder.rmdir()
        raise Refused(f"cannot write {path.name} ({type(err).__name__})") from None


def replace_file(path: Path, text: str) -> None:
    """Swap the whole file in one step, keeping its permissions."""
    temp = path.with_name(f".{path.name}.ravdo-tmp")
    try:
        temp.write_bytes(text.encode("utf-8"))  # no newline translation
        if path.is_file():
            temp.chmod(path.stat().st_mode)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
