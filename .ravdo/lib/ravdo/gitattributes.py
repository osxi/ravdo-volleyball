"""The managed `.gitattributes` block: `merge=union` for the project's changelog (RV-187) and
`linguist-vendored` for `.ravdo/`, which keeps the framework out of the language statistics.

Vendored, never `linguist-generated`: that would also fold the diffs of an edited framework file.
The block is first added at the top of the file: in `.gitattributes` a later line wins, so the
rules already there, for the changelog too, still decide. A later refresh replaces the block where
it is. The rest of the file is handled as bytes, so its encoding and line endings stay.
"""

import re
import sys
from pathlib import Path, PurePosixPath

from . import blocks

FILE = ".gitattributes"
DEFAULT = "CHANGELOG.md"  # [project] changelog when ravdo.toml leaves it out; "" opts out
NOTE = "# Keep both sides when branches edit the changelog."
VENDORED = "# Leave ravdo's own files out of the language statistics.\n/.ravdo/** linguist-vendored"
BOM = b"\xef\xbb\xbf"
BEGIN, END = (re.escape(marker.encode()) for marker in blocks.HASH)
BLOCK = re.compile(rb"^" + BEGIN + rb"\r?$.*?^" + END + rb"\r?(?:\n|\Z)", re.M | re.S)


def normalize(value) -> str | None:
    """`value` as a file path relative to the project root, or None when it cannot be one."""
    if not isinstance(value, str) or value.startswith("/") or value.endswith("/"):
        return None
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return None
    parts = PurePosixPath(value).parts
    return "/".join(parts) if parts and ".." not in parts else None


def pattern(path: str) -> str:
    """A pattern matching exactly `path` from the root (not the same name deeper down)."""
    out = "/" + re.sub(r"([\\*?\[])", r"\\\1", path)
    if " " in out:  # a space ends an unquoted pattern; quoted ones are C strings
        out = '"' + out.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return out


def warn(message: str) -> bool:
    print(f"ravdo: warning: {message}", file=sys.stderr)
    return False


def apply(root: Path, changelog, vendored: bool) -> bool:
    """Write, refresh or drop the block in root/.gitattributes: the changelog rule unless
    changelog is "", the `.ravdo/` line when `vendored`; with neither, no block.
    Returns True when the file changed or went away."""
    wanted = "" if changelog == "" else normalize(changelog)
    if wanted is None:
        return warn(
            f"[project] changelog {changelog!r} is not a file path inside the project; "
            f"{FILE} left as it is"
        )
    path = root / FILE
    if path.is_symlink() or (path.exists() and not path.is_file()):
        return warn(f"{FILE} is not a regular file; ravdo's rules are not written to it")
    old = path.read_bytes() if path.exists() else b""
    bom = BOM if old.startswith(BOM) else b""
    body = old[len(bom) :]
    nl = b"\r\n" if b"\r\n" in body else b"\n"
    found = BLOCK.search(body)
    rules = [f"{NOTE}\n{pattern(wanted)} merge=union"] if wanted else []
    if vendored:
        rules.append(VENDORED)
    if not rules:
        if not found:
            return False
        rest = body[found.end() :].removeprefix(nl)  # and the blank line added with the block
        body = body[: found.start()] + rest
        if not body:
            path.unlink()
            return True
    else:
        text = blocks.block(blocks.HASH, "\n".join(rules))
        new = text.encode("utf-8").replace(b"\n", nl)
        if found:
            body = body[: found.start()] + new + body[found.end() :]
        else:
            body = new + (nl + body if body else b"")
    if bom + body == old:
        return False
    path.write_bytes(bom + body)
    return True
