"""Licensing check: third-party files must be registered, allowed, hashed and credited.

Driven by [licensing] in ravdo.toml (policy in docs/process/licensing.md). Heuristic on purpose:
it proves the paperwork is consistent, not that a license is correctly identified. A preset's
[commands].licenses command adds the licenses the project's dependencies declare (RV-56).
"""

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import tomllib
from pathlib import Path

MODES = ("open", "closed")
FIELDS = ("path", "source", "author", "license", "date", "modification", "hash")


def tracked(root: Path) -> list[str]:
    """Tracked and untracked-unignored files, the same view the privacy scan takes."""
    try:
        out = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return out.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]


def load_registry(path: Path) -> tuple[list[dict], list[str]]:
    if not path.is_file():
        return [], []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError) as exc:
        return [], [f"{path.name}: cannot read registry: {exc}"]
    return [e for e in data.get("file", []) if isinstance(e, dict)], []


def problems(root: Path, lic: dict) -> list[str]:
    errs: list[str] = []
    if lic.get("mode") not in MODES:
        errs.append(f"[licensing] mode must be one of {', '.join(MODES)}, not {lic.get('mode')!r}")
    allowed = {x.lower() for x in lic.get("allowlist", [])}
    entries, load_errs = load_registry(root / lic["registry"])
    errs += load_errs
    credits = root / lic["credits"]
    credited = credits.read_text(encoding="utf-8", errors="replace") if credits.is_file() else None
    registered = set()
    for e in entries:
        rel = str(e.get("path", "")).strip()
        registered.add(rel)
        label = rel or "(entry without a path)"
        errs += [
            f"{label}: registry field '{f}' is missing or empty"
            for f in FIELDS
            if not str(e.get(f, "")).strip()
        ]
        name = str(e.get("license", "")).strip()
        if name and name.lower() not in allowed:
            errs.append(
                f"{label}: license {name} is not on the allowlist ({', '.join(lic['allowlist'])})"
            )
        target = root / rel
        if rel and not target.is_file():
            errs.append(f"{label}: registered file is missing")
        elif (
            rel
            and e.get("hash")
            and hashlib.sha256(target.read_bytes()).hexdigest() != str(e["hash"]).lower()
        ):
            errs.append(f"{label}: sha256 hash does not match the file")
        if rel and (credited is None or rel not in credited):
            errs.append(f"{label}: not credited in {lic['credits']}")
    prefixes = tuple(lic.get("third_party", []))
    for rel in tracked(root):
        if prefixes and rel.startswith(prefixes) and rel not in registered:
            errs.append(f"{rel}: third-party file is not registered in {lic['registry']}")
    return errs


def _run(root: Path, command: str, timeout: int) -> tuple[int | None, bytes, str]:
    """(exit status, or None after a timeout, stdout, stderr) of a shell command run in `root`."""
    # Files, not pipes: a child that outlives the shell cannot hold the call open.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=root,
            stdout=out,
            stderr=err,
            start_new_session=os.name == "posix",  # so a timeout can kill the children too
        )
        try:
            rc = proc.wait(timeout)
        except subprocess.TimeoutExpired:
            rc = None
        finally:
            if proc.returncode is None:  # timed out, or interrupted
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
                proc.wait()
        out.seek(0)
        err.seek(0)
        return rc, out.read(), err.read().decode("utf-8", errors="replace").strip()


def _findings(output: bytes) -> list[dict]:
    """The dependencies a [commands].licenses command printed; ValueError says what is wrong."""
    data = json.loads(output.decode("utf-8"))
    found = data.get("dependencies") if isinstance(data, dict) else None
    if not isinstance(found, list):
        raise ValueError('expected an object with a "dependencies" list')
    for dep in found:
        if not (
            isinstance(dep, dict)
            and isinstance(dep.get("name"), str)
            and dep["name"]
            and isinstance(dep.get("version"), str)
            and "license" in dep
            and isinstance(dep["license"], str | None)
        ):
            raise ValueError(f"each dependency needs name, version and license, not {dep!r}")
        if "not_judged" in dep and (
            dep["not_judged"] != "optional dependency for another system"
            or dep["license"] is not None
        ):
            raise ValueError(f"invalid not_judged dependency: {dep!r}")
    return found


def dependency_problems(root: Path, lic: dict, command: str, timeout: int) -> list[str]:
    """What is wrong with the dependencies `command` reports; a command that cannot say fails."""
    label = "[commands].licenses"
    rc, output, stderr = _run(root, command, timeout)
    said = f"\n{stderr}" if stderr else ""
    if rc is None:
        return [f"{label} timed out after {timeout}s: {command}{said}"]
    if rc != 0:
        return [f"{label} failed (exit {rc}): {command}{said}"]
    try:
        found = _findings(output)
    except ValueError as exc:
        return [f"{label} printed unreadable output: {exc}{said}"]
    allowed = {x.lower() for x in lic.get("allowlist", [])}
    errs = []
    for dep in found:
        who = f"dependency {dep['name']}@{dep['version']}"
        if "not_judged" in dep:
            print(f"{who}: not judged: {dep['not_judged']}")
            continue
        name = (dep["license"] or "").strip()
        if not name:
            errs.append(f"{who}: license unknown")
        elif name.lower() not in allowed:
            errs.append(
                f"{who}: license {name} is not on the allowlist ({', '.join(lic['allowlist'])})"
            )
    return errs


def main(root: Path, lic: dict, command: str = "", timeout: int = 900) -> int:
    errs = problems(root, lic)
    if command:
        errs += dependency_problems(root, lic, command, timeout)
    for line in errs:
        print(line)
    return 1 if errs else 0
