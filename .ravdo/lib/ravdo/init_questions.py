"""The questions `ravdo init` asks: stack detection, defaults, flags and prompts (RV-3).

Every question has a flag. A flag skips its question; --yes or a missing TTY accepts the default
for the rest without ever reading stdin. --changelog is a flag with no question.
"""

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import board_backend, gitattributes

# (stack, marker files that must all exist), in priority order when a directory matches several.
MARKERS = (
    ("godot", ("project.godot",)),
    ("rails", ("Gemfile", "config/application.rb")),
    ("python", ("pyproject.toml",)),
    ("node", ("package.json",)),
    ("rust", ("Cargo.toml",)),
    ("go", ("go.mod",)),
)
STACKS = ("generic", *(stack for stack, _ in MARKERS))
KINDS = ("game", "app", "cli", "library")
AGENTS = ("claude", "codex")
SPELLINGS = ("off", "en-US")
LICENSES = ("open", "closed")
ALLOWLIST = ["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC"]
YES = ("yes", "y", "true", "on")
NO = ("no", "n", "false", "off")


class BadAnswer(Exception):
    """A flag value that no question accepts."""


@dataclass
class Answers:
    name: str
    prefix: str
    stack: str
    kind: str
    agents: list[str]
    push: bool
    spelling: str
    license: str
    backend: str
    license_check: bool = False
    allowlist: list[str] = field(default_factory=lambda: list(ALLOWLIST))
    changelog: str | None = None  # None: no flag, so ravdo.toml leaves the key out
    workflow: str = ""  # the separate workflow repository's folder; "": off (ADR-0009)


def detect_stack(root: Path) -> tuple[str, list[str]]:
    """(chosen stack, every stack whose markers exist); generic and [] when none match."""
    found = [s for s, files in MARKERS if all((root / f).is_file() for f in files)]
    return (found[0] if found else "generic"), found


def valid_prefix(prefix: str) -> bool:
    return re.fullmatch(r"[A-Za-z]{2,4}", prefix) is not None


def default_prefix(name: str) -> str:
    words = re.findall(r"[A-Za-z]+", name)
    initials = "".join(w[0] for w in words)
    letters = "".join(words)
    return (initials if len(initials) >= 2 else letters[:2] if len(letters) >= 2 else "AB")[
        :4
    ].upper()


def _choice(label: str, options: tuple[str, ...]):
    def parse(value: str) -> str:
        for option in options:
            if value.lower() == option.lower():
                return option
        raise BadAnswer(f"{label} {value!r} must be one of {', '.join(options)}")

    return parse


def _prefix(value: str) -> str:
    if not valid_prefix(value):
        raise BadAnswer(f"prefix {value!r} must be 2-4 letters")
    return value.upper()


def _agents(value: str) -> list[str]:
    names = [n.strip().lower() for n in value.split(",") if n.strip()]
    bad = [n for n in names if n not in AGENTS]
    if bad or not names:
        raise BadAnswer(f"agents {value!r} must be a comma list from {', '.join(AGENTS)}")
    return list(dict.fromkeys(names))


def _push(value: str) -> bool:
    if value.lower() in YES:
        return True
    if value.lower() in NO:
        return False
    raise BadAnswer(f"push {value!r} must be yes or no")


def _yes_no(label: str):
    def parse(value: str) -> bool:
        if value.lower() in YES:
            return True
        if value.lower() in NO:
            return False
        raise BadAnswer(f"{label} {value!r} must be yes or no")

    return parse


def _allowlist(value: str) -> list[str]:
    known = {name.lower(): name for name in ALLOWLIST}
    names = [known.get(n.strip().lower(), n.strip()) for n in value.split(",") if n.strip()]
    if not names:
        raise BadAnswer(f"allowlist {value!r} must be a comma list of license names")
    return list(dict.fromkeys(names))


def _changelog(value: str) -> str:
    path = "" if value == "" else gitattributes.normalize(value)
    # surrogates: bytes of an argument that is not UTF-8, which no file ravdo writes can hold
    if path is None or any("\ud800" <= c <= "\udfff" for c in path):
        raise BadAnswer(
            f'changelog {value!r} must be a file path inside the project, or "" for none'
        )
    return path


def collect(target: Path, args, backends: list[str], exists=lambda name: False) -> Answers:
    """Resolve every answer from flags, then prompts (TTY, no --yes), then defaults.

    `backends` are the discovered board backends; `exists(name)` accepts one found elsewhere."""
    interactive = sys.stdin.isatty() and not args.yes

    def answer(flag, label, default, parse, hint=""):
        if flag is not None:
            return parse(flag)
        if not interactive:
            return default
        text = ",".join(default) if isinstance(default, list) else str(default)
        text = {"True": "yes", "False": "no"}.get(text, text)
        while True:
            typed = input(f"{label}{hint} [{text}]: ").strip()
            try:
                return parse(typed) if typed else default
            except BadAnswer as err:
                print(f"  {err}")

    def backend(value: str) -> str:
        if value not in backends and not exists(value):
            raise BadAnswer(f"unknown board backend {value!r}; discovered: {', '.join(backends)}")
        return value

    name = answer(args.name, "Project name", target.name, str)
    stack_default, found = detect_stack(target)
    if len(found) > 1 and args.stack is None:
        print(f"ravdo: found markers for {', '.join(found)}; defaulting to {stack_default}")
    stack = answer(
        args.stack, "Stack", stack_default, _choice("stack", STACKS), f" ({'/'.join(STACKS)})"
    )
    return Answers(
        name=name,
        prefix=answer(
            args.prefix, "Task id prefix", default_prefix(name), _prefix, " (2-4 letters)"
        ),
        stack=stack,
        kind=answer(
            args.kind,
            "Kind",
            "game" if stack == "godot" else "app",
            _choice("kind", KINDS),
            f" ({'/'.join(KINDS)})",
        ),  # fmt: skip
        agents=answer(args.agents, "Agents", list(AGENTS), _agents, " (comma list)"),
        push=answer(args.push, "Push to the remote after integrating", False, _push, " (yes/no)"),
        spelling=answer(
            args.spelling, "Spelling lint", "off", _choice("spelling", SPELLINGS), " (off/en-US)"
        ),
        license=answer(
            args.license, "Licensing mode", "open", _choice("license", LICENSES), " (open/closed)"
        ),
        license_check=answer(
            args.license_check,
            "Licensing check in `ravdo check`",
            False,
            _yes_no("license-check"),
            " (yes/no)",
        ),  # fmt: skip
        allowlist=answer(
            args.allowlist, "License allowlist", list(ALLOWLIST), _allowlist, " (comma list)"
        ),
        backend=answer(args.board_backend, "Board backend", board_backend.DEFAULT, backend),
        changelog=None if args.changelog is None else _changelog(args.changelog),
        workflow=answer(
            args.workflow,
            "Separate private repository for the workflow",
            "",
            str,
            " (folder path; empty: off)",
        ),
    )
