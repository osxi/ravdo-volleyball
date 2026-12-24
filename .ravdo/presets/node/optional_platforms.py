"""Conservative evidence that a locked optional package targets another system (RV-375)."""

import json
import platform
import re
import sys

from other_lockfiles import BerryGraph, pnpm_package, split, yaml


def host() -> dict[str, str]:
    machine = platform.machine().lower()
    cpu = {
        "x86_64": "x64",
        "amd64": "x64",
        "aarch64": "arm64",
        "arm64": "arm64",
        "x64": "x64",
        "i386": "ia32",
        "i686": "ia32",
        "armv7l": "arm",
        "armv6l": "arm",
        "ppc64le": "ppc64",
        "ppc64": "ppc64",
        "s390x": "s390x",
        "riscv64": "riscv64",
        "loongarch64": "loong64",
    }.get(machine, "")
    known = {"win32", "darwin", "linux", "freebsd", "openbsd", "aix", "sunos"}
    os = sys.platform if sys.platform in known else ""
    libc = platform.libc_ver()[0] if os == "linux" else ""
    return {"os": os, "cpu": cpu, "libc": libc if libc in {"glibc", "musl"} else ""}


def excludes(value, actual: str) -> bool:
    if not actual:
        return False
    if isinstance(value, str):
        if value.startswith("[") and value.endswith("]"):
            value = [s.strip().strip("\"'") for s in value[1:-1].split(",")]
        else:
            value = [value]
    if not isinstance(value, list) or not value or not all(isinstance(s, str) for s in value):
        return False
    if f"!{actual}" in value:
        return True
    positive = [s for s in value if s and not s.startswith("!")]
    return (
        bool(positive) and actual not in positive and "any" not in positive and "*" not in positive
    )


def other_systems(manager: str, text: str) -> set[tuple[str, str]]:
    """Only explicit OS/CPU/libc constraints; Yarn 1 proves nothing here."""
    current = host()
    found = set()
    uncertain = set()
    if manager == "bun":
        plain = re.sub(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])', lambda m: m[1] or "", text)
        for entry in json.loads(plain)["packages"].values():
            metadata = entry[2] if len(entry) > 2 and isinstance(entry[2], dict) else {}
            target = (
                found
                if any(excludes(metadata.get(k), v) for k, v in current.items())
                else uncertain
            )
            target.add(split(entry[0]))
    elif manager == "pnpm":
        lock = yaml(text)
        for key, entry in lock.get("packages", {}).items():
            package = pnpm_package(key, entry, str(lock["lockfileVersion"]))
            if package is None:
                continue
            target = (
                found if any(excludes(entry.get(k), v) for k, v in current.items()) else uncertain
            )
            target.add(package)
    elif re.search(r"^__metadata:", text, re.MULTILINE):
        for entry in yaml(text).values():
            if not isinstance(entry, dict) or "resolution" not in entry:
                continue
            package = (split(entry["resolution"])[0], entry["version"])
            conditions = entry.get("conditions", "")
            if not isinstance(conditions, str):
                uncertain.add(package)
                continue
            # Yarn joins supported alternatives with | and requirements with &. Unknown syntax
            # must never turn a missing package into a passing finding.
            alternatives = [part.strip().split(" & ") for part in conditions.split(" | ")]
            if all(
                all(re.fullmatch(r"(?:os|cpu|libc)=[a-z0-9_-]+", term) for term in terms)
                for terms in alternatives
            ):
                if all(
                    any(
                        current[k] and current[k] != v
                        for k, v in (term.split("=") for term in terms)
                    )
                    for terms in alternatives
                ):
                    found.add(package)
                    continue
            uncertain.add(package)
    return found - uncertain


def not_judged(manager: str, text: str, excluded: set[tuple[str, str]]) -> set[tuple[str, str]]:
    """`excluded`, the absent optional packages for another system, and what only they need.

    Only a lockfile of Yarn 2 and newer needs the second part (RV-393). In doubt a package counts
    as needed by the project, and never as needed by an excluded package.
    """
    if not excluded or manager != "yarn" or not re.search(r"^__metadata:", text, re.MULTILINE):
        return excluded
    graph = BerryGraph(text)
    needed, stopped = set(), set()
    todo = list(graph.workspaces)
    while todo:
        key = todo.pop()
        if key in needed:
            continue
        needed.add(key)
        for name, wanted, optional in graph.needs[key]:
            if wanted is None and optional:
                continue
            by_name = graph.names.get(name, set())
            found = by_name if wanted is None else graph.resolve(name, wanted) or by_name
            if not found and wanted is not None:
                return excluded  # the lockfile is not complete, so it proves nothing more
            stop = {k for k in found if optional and graph.packages[k] in excluded}
            stopped |= stop
            todo += found - stop
    only_excluded = set()
    todo = list(stopped)
    while todo:
        key = todo.pop()
        if key in only_excluded:
            continue
        only_excluded.add(key)
        for name, wanted, _ in graph.needs[key]:
            if wanted is not None:
                todo += graph.resolve(name, wanted)
    return (excluded | {graph.packages[k] for k in only_excluded}) - {
        graph.packages[k] for k in needed
    }
