"""Backlog.md field conventions; advisory checks do not block older boards."""

import re
import sys

LABEL_PRIORITY = {"P0": "high", "P1": "high", "P2": "medium", "P3": "low"}


def priority(labels: list[str]) -> str | None:
    # If labels conflict, the most urgent one wins deterministically.
    return next((value for label, value in LABEL_PRIORITY.items() if label in labels), None)


def options(args: list[str]):
    """Read options and positionals without treating option values as flags."""
    index = 0
    booleans = {"--plain", "--draft", "--no-dod-defaults", "-h", "--help"}
    while index < len(args):
        arg = args[index]
        if arg == "--":
            for value in args[index + 1 :]:
                yield "", value
            break
        flag, equals, value = arg.partition("=")
        takes_value = (
            arg.startswith("-") and flag not in booleans and not flag.startswith("--clear-")
        )
        if not arg.startswith("-"):
            yield "", arg
        elif equals:
            yield flag, value
        elif takes_value and index + 1 < len(args):
            yield flag, args[index + 1]
        index += 2 if takes_value and not equals else 1


def values(args: list[str], *flags: str) -> list[str]:
    return [value for flag, value in options(args) if flag in flags]


def create_args(args: list[str]) -> list[str]:
    labels = [
        label.strip() for value in values(args, "-l", "--labels") for label in value.split(",")
    ]
    derived = priority(labels)
    if values(args, "--priority") or not derived:
        return args
    # Insert before a possible positional-only delimiter.
    index = args.index("--") if "--" in args else len(args)
    return [*args[:index], "--priority", derived, *args[index:]]


def warnings(meta: dict) -> list[str]:
    out = []
    expected = priority(meta["labels"])
    if expected and str(meta.get("priority", "")).lower() != expected:
        labels = ", ".join(label for label in LABEL_PRIORITY if label in meta["labels"])
        out.append(f"{meta['id']} priority disagrees with {labels} (expected {expected})")
    if not str(meta.get("type", "")).strip():
        out.append(f"{meta['id']} has no type")
    return out


def warn_done(task: dict) -> None:
    body = task["body"]
    section = re.search(r"<!-- DOD:BEGIN -->\n(.*?)(?:<!-- DOD:END -->|\Z)", body, re.S)
    if section and re.search(r"^- \[ \] ", section.group(1), re.M):
        print(
            f"board warning: {task['id']} has unchecked Definition of Done items", file=sys.stderr
        )
