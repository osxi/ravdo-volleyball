"""A small TOML writer for ravdo.toml: strings, booleans, numbers, lists of scalars, nested tables.

Empty tables are left out (every default table is empty-safe). Values use JSON syntax, which is
valid TOML for these types except for characters above U+FFFF: TOML rejects the surrogate pair JSON
writes for them, so strings and quoted keys write those as TOML's eight-digit escape.
"""

import json
import re

BARE = re.compile(r"[A-Za-z0-9_-]+")


def key(name: str) -> str:
    return name if BARE.fullmatch(name) else string(name)


def string(text: str) -> str:
    escaped = (json.dumps(c)[1:-1] if ord(c) <= 0xFFFF else f"\\U{ord(c):08X}" for c in text)
    return f'"{"".join(escaped)}"'


def value(item) -> str:
    if isinstance(item, str):
        return string(item)
    if isinstance(item, list):
        return f"[{', '.join(value(v) for v in item)}]"
    if isinstance(item, (bool, int, float)):
        return json.dumps(item)
    raise TypeError(f"cannot write {type(item).__name__} as TOML")


def tables(data: dict, path: tuple[str, ...] = ()):
    """(dotted path, scalar items) for every table that holds scalars, in insertion order."""
    scalars = {k: v for k, v in data.items() if not isinstance(v, dict)}
    if scalars:
        yield path, scalars
    for name, sub in data.items():
        if isinstance(sub, dict):
            yield from tables(sub, (*path, name))


def dumps(data: dict, header: str = "", comments: dict[str, str] | None = None) -> str:
    """`data` as TOML text; `comments` maps a table's dotted path to a comment put above it."""
    out = [header] if header else []
    for path, scalars in tables(data):
        dotted = ".".join(key(p) for p in path)
        block = []
        if comments and ".".join(path) in comments:
            block.append("".join(f"# {line}\n" for line in comments[".".join(path)].splitlines()))
        block.append(f"[{dotted}]\n")
        block += [f"{key(k)} = {value(v)}\n" for k, v in scalars.items()]
        out.append("".join(block))
    return "\n".join(out)
