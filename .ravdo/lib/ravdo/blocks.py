"""Managed blocks: text between begin/end markers that ravdo owns inside a file the project owns."""

import re
from pathlib import Path

MD = ("<!-- ravdo:begin -->", "<!-- ravdo:end -->")
HASH = ("# ravdo:begin", "# ravdo:end")


def render(text: str, **values: str) -> str:
    """Replace {{key}} placeholders; unknown placeholders are left alone."""
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def block(markers: tuple[str, str], body: str) -> str:
    return f"{markers[0]}\n{body.strip()}\n{markers[1]}\n"


def upsert(path: Path, markers: tuple[str, str], body: str, header: str = "") -> bool:
    """Create the file (with `header` first), append the block, or replace the one in it.
    Bytes outside a replaced block stay as they are. A replaced block takes the line ending of its
    begin line; an appended one is CRLF when the file has any CRLF. Returns True when the file
    changed."""
    new = block(markers, body)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(header + new, encoding="utf-8")
        return True
    old = path.read_bytes().decode("utf-8")  # no newline translation
    pattern = re.compile(
        re.escape(markers[0]) + r".*?" + re.escape(markers[1]) + r"(?:\r?\n)?", re.S
    )
    found = pattern.search(old)
    if found:
        nl = "\r\n" if found[0].partition("\n")[0].endswith("\r") else "\n"
        text = old[: found.start()] + new.replace("\n", nl) + old[found.end() :]
    else:
        nl = "\r\n" if "\r\n" in old else "\n"
        gap = "" if not old or old.endswith(("\n\n", "\n\r\n")) else nl
        text = old + gap + new.replace("\n", nl)
    if text == old:
        return False
    path.write_bytes(text.encode("utf-8"))
    return True


def mentions(data: bytes, markers: tuple[str, str]) -> bool:
    """Whether the bytes hold the begin marker, whatever the file's encoding. NUL bytes are
    skipped, so the marker is also found in UTF-16 and UTF-32 text."""
    return markers[0].encode("ascii") in data.replace(b"\0", b"")


def remove(path: Path, markers: tuple[str, str], header: str = "") -> bool:
    """Drop the block from the file; delete the file when only `header` (and blank lines) is left.
    Bytes outside the removed block stay as they are. A file without the begin marker is not
    decoded, so it need not be UTF-8.
    Returns True when the file changed or went away."""
    if not path.exists():
        return False
    data = path.read_bytes()
    if not mentions(data, markers):
        return False
    old = data.decode("utf-8")  # no newline translation
    pattern = re.compile(
        re.escape(markers[0]) + r".*?" + re.escape(markers[1]) + r"(?:\r?\n)?", re.S
    )
    text = pattern.sub("", old, count=1)
    if text == old:
        return False
    if text.strip() in ("", header.strip()):
        path.unlink()
    else:
        path.write_bytes(text.encode("utf-8"))
    return True
