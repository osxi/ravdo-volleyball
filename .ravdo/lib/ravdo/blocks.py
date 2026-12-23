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
    Returns True when the file changed."""
    new = block(markers, body)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(header + new, encoding="utf-8")
        return True
    old = path.read_text(encoding="utf-8")
    pattern = re.compile(re.escape(markers[0]) + r".*?" + re.escape(markers[1]) + r"\n?", re.S)
    if pattern.search(old):
        text = pattern.sub(lambda _m: new, old, count=1)
    else:
        text = old + ("" if old.endswith("\n\n") or not old else "\n") + new
    if text == old:
        return False
    path.write_text(text, encoding="utf-8")
    return True


def remove(path: Path, markers: tuple[str, str], header: str = "") -> bool:
    """Drop the block from the file; delete the file when only `header` (and blank lines) is left.
    Returns True when the file changed or went away."""
    if not path.exists():
        return False
    old = path.read_text(encoding="utf-8")
    pattern = re.compile(
        r"\n*" + re.escape(markers[0]) + r".*?" + re.escape(markers[1]) + r"\n?", re.S
    )
    text = pattern.sub("", old, count=1)
    if text == old:
        return False
    if text.strip() in ("", header.strip()):
        path.unlink()
    else:
        path.write_text(text.strip("\n") + "\n", encoding="utf-8")
    return True
