"""python-tool setup without uv sync: dev dependencies and src layout.

    python dev_deps.py <interpreter name> [pip install args]

Installs [project].dependencies, the `dev` extra, the `dev` dependency group and
[tool.uv].dev-dependencies into the active virtual environment. The project itself is not built
or installed. pip gets plain requirements,
so this also works with a pip that has no --group. In a virtual environment without pip (as
`uv venv` creates it), `uv pip install` takes the same requirements and args.

A src-layout project (Python files in src/ or one folder below) gets src/ on the virtual
environment's import path through a .pth file, and its runtime dependencies even when nothing
dev is declared. In a linked git worktree, a .pth file that names another existing checkout stays
as it is. Exit 100 when there is nothing to install or link.

    python dev_deps.py --declares-pytest

prints "declared" when the project lists pytest itself in requirements-dev.txt, the `dev` extra,
the `dev` dependency group or [tool.uv].dev-dependencies, else "not-declared"; python-tool `test`
asks this.

With a requirements-dev.txt, that file alone is installed (with pip, or uv as above); a
src-layout project still gets the .pth file. A pyproject.toml that cannot be read only skips it.
"""

import glob
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import sysconfig

NOTHING_DECLARED = 100


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def fail(message):
    print(f"python-tool: {message}", file=sys.stderr)
    sys.exit(2)


def source_folder(data):
    """The src/ folder of a src-layout project, or None."""
    src = os.path.abspath("src")
    found = glob.glob("src/*.py") or glob.glob("src/*/*.py")
    return src if "project" in data and found else None


def linked_worktree():
    """Whether this folder is in a linked git worktree; False when git cannot tell."""
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--git-dir", "--git-common-dir"], capture_output=True, text=True
        )
    except OSError:
        return False
    folders = {os.path.realpath(line) for line in done.stdout.splitlines()}
    return done.returncode == 0 and len(folders) == 2


def other_checkout(path, src):
    """The existing src/ folder of another checkout that the .pth file names, or None."""
    try:
        with open(path, encoding="utf-8") as handle:
            named = handle.read().strip()
    except (OSError, ValueError):
        return None
    if not os.path.isdir(named) or os.path.realpath(named) == os.path.realpath(src):
        return None
    return named


def link_source(data, src):
    """Put src/ on the virtual environment's import path, without building the project.

    A linked worktree may share the environment with the main checkout and is removed sooner, so
    it leaves the other checkout's link alone; python-tool puts its own src/ first (CDR-0029).
    """
    name = re.sub(r"[^a-z0-9]+", "_", normal(data["project"].get("name", "")))
    path = os.path.join(sysconfig.get_path("purelib"), f"_ravdo_src_{name}.pth")
    other = other_checkout(path, src)
    if other and linked_worktree():
        print(
            f"python-tool: the virtual environment's src/ link belongs to another checkout "
            f"({other}) and stays; test, run and shot use this worktree's src/",
            file=sys.stderr,
        )
        return
    if os.environ.get("PYTHON_TOOL_DRY"):
        print(f"python-tool: would add {src} to {path}", file=sys.stderr)
        return
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(f"{src}\n")
    except OSError as err:
        fail(f"src/ cannot be added to the virtual environment: {err}")
    print("python-tool: src/ added to the virtual environment's import path", file=sys.stderr)


def venv_source(data):
    """source_folder(), but None with a note outside a virtual environment (CDR-0007)."""
    src = source_folder(data)
    if src and sys.prefix == sys.base_prefix:
        print(
            "python-tool: src/ is not importable; activate a virtual environment and run setup",
            file=sys.stderr,
        )
        return None
    return src


def run(command):
    if os.environ.get("PYTHON_TOOL_DRY"):
        print(" ".join(command))
        return
    os.execvp(command[0], command)


def install_file(interpreter, args):
    """Install requirements-dev.txt, then nothing from pyproject.toml but the src/ link."""
    command = [*installer(interpreter), "-r", "requirements-dev.txt", *args]
    if os.path.isfile("pyproject.toml"):
        try:
            import tomllib

            with open("pyproject.toml", "rb") as handle:
                data = tomllib.load(handle)
        except (ImportError, OSError, ValueError) as err:
            print(f"python-tool: src/ is not importable: {err}", file=sys.stderr)
        else:
            src = venv_source(data)
            if src:
                link_source(data, src)
    run(command)


def requirements(data, runtime_alone=False):
    """The requirement strings to install; without dev requirements, empty unless runtime_alone."""
    project = data.get("project", {})
    own = normal(project.get("name", ""))
    extras = {normal(k): v for k, v in project.get("optional-dependencies", {}).items()}
    groups = {normal(k): v for k, v in data.get("dependency-groups", {}).items()}
    found, seen = [], set()

    def add(requirement):
        # "demo[docs]" inside demo means its own extras; pip would fetch "demo" from the index.
        match = re.match(r"\s*([A-Za-z0-9._-]+)\s*(?:\[([^\]]*)\])?", requirement)
        if not match or normal(match[1]) != own:
            found.append(requirement)
            return
        for name in filter(None, (part.strip() for part in (match[2] or "").split(","))):
            extra(normal(name))

    def extra(name):
        if ("extra", name) not in seen:
            seen.add(("extra", name))
            for requirement in extras.get(name, []):
                add(requirement)

    def group(name, path=()):
        if name in path:
            fail(f"dependency group '{name}' includes itself")
        if name not in groups:
            fail(f"pyproject.toml includes a dependency group it does not declare: '{name}'")
        for item in groups[name]:
            if isinstance(item, str):
                add(item)
            else:
                group(normal(item["include-group"]), (*path, name))

    extra("dev")
    if "dev" in groups:
        group("dev")
    for requirement in data.get("tool", {}).get("uv", {}).get("dev-dependencies", []):
        add(requirement)
    if not found and not runtime_alone:
        return []
    for requirement in project.get("dependencies", []):
        add(requirement)
    # The runtime dependencies go first; repeats are dropped.
    runtime = set(project.get("dependencies", []))
    return list(dict.fromkeys(sorted(found, key=lambda r: r not in runtime)))


def names_pytest(requirement):
    match = re.match(r"\s*([A-Za-z0-9._-]+)", requirement)
    return bool(match) and normal(match[1]) == "pytest"


def file_names_pytest(path, seen):
    """Whether a requirements file, or a file it includes with -r, lists pytest."""
    path = os.path.abspath(path)
    if path in seen or not os.path.isfile(path):
        return False
    seen.add(path)
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        for line in handle:
            include = re.match(r"\s*(?:-r|--requirement)[\s=]*([^\s#]+)", line)
            if not include:
                if names_pytest(line):
                    return True
            elif file_names_pytest(os.path.join(os.path.dirname(path), include[1]), seen):
                return True
    return False


def pyproject_names_pytest():
    """Whether pyproject.toml declares pytest for development; runtime dependencies do not count."""
    if not os.path.isfile("pyproject.toml"):
        return False
    with open("pyproject.toml", encoding="utf-8", errors="replace") as handle:
        text = handle.read()
    try:
        import tomllib

        data = tomllib.loads(text)
    except (ImportError, ValueError):
        # Unread (Python < 3.11, or not TOML): a quoted requirement counts, so unittest does
        # not pass in pytest's place.
        return bool(re.search(r"""["']pytest(?![\w.-])""", text, re.IGNORECASE))
    project = {k: v for k, v in data.get("project", {}).items() if k != "dependencies"}
    return any(map(names_pytest, requirements({**data, "project": project})))


def installer(interpreter):
    """The install command: pip, or uv for a virtual environment that has no pip."""
    # Outside a virtual environment pip stays, so nothing is installed there (CDR-0007).
    if importlib.util.find_spec("pip") or sys.prefix == sys.base_prefix:
        return [interpreter, "-m", "pip", "--require-virtualenv", "install"]
    if not shutil.which("uv"):
        fail("this virtual environment has no pip and uv is not on PATH; install one of them")
    return ["uv", "pip", "install", "--python", sys.executable]


def main(interpreter, args):
    if os.path.isfile("requirements-dev.txt"):
        install_file(interpreter, args)
        return
    try:
        import tomllib
    except ImportError:
        fail("reading dev dependencies from pyproject.toml needs Python 3.11 or newer")
    try:
        with open("pyproject.toml", "rb") as handle:
            data = tomllib.load(handle)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as err:
        fail(f"pyproject.toml cannot be read: {err}")
    # Nothing is written or installed for src/ alone outside a virtual environment (CDR-0007).
    src = venv_source(data)
    wanted = requirements(data, runtime_alone=src is not None)
    if not wanted and not src:
        sys.exit(NOTHING_DECLARED)
    # pip ignores [tool.uv.sources], so it would take a same-named package from the index.
    sources = {normal(k): k for k in data.get("tool", {}).get("uv", {}).get("sources", {})}
    for requirement in wanted:
        name = re.match(r"\s*([A-Za-z0-9._-]*)", requirement)[1]
        if normal(name) in sources:
            fail(
                f"'{sources[normal(name)]}' has a [tool.uv.sources] entry that pip cannot "
                "follow; install uv, run `uv lock` and commit uv.lock"
            )
    command = [*installer(interpreter), *wanted, *args] if wanted else []
    if src:
        link_source(data, src)
    if command:
        run(command)


if __name__ == "__main__":
    if sys.argv[1] == "--declares-pytest":
        found = file_names_pytest("requirements-dev.txt", set()) or pyproject_names_pytest()
        print("declared" if found else "not-declared")
        sys.exit()
    main(sys.argv[1], sys.argv[2:])
