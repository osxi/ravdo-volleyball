"""Doctor names the real tool behind a bundled preset's command and says whether it runs (INS-039).

The preset's wrapper picks the tool: `sh .ravdo/presets/<name>/<name>-tool resolve <command>` prints
the command line it would run, one argument per line, and runs nothing. Only harmless calls follow
(`--version` and the like), with a timeout and with downloads turned off.

A finding is a problem only when `check` would fail too. What a run may download, install or repair
by itself is information, and so is anything that cannot be asked without such a side effect.
"""

import contextlib
import json
import os
import re
import select
import shlex
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import NamedTuple

from . import config, presets

JOBS = ("lint", "format", "format_check", "test", "test_full")
TIMEOUT = 20  # seconds for one probe
# Every probe gets these: no version manager fetches a version, nothing is cached in the project.
GUARDS = {
    "COREPACK_ENABLE_NETWORK": "0",
    "COREPACK_ENABLE_AUTO_PIN": "0",  # else the first use writes packageManager to package.json
    "COREPACK_ENABLE_DOWNLOAD_PROMPT": "0",
    # pnpm switching to the pnpm that package.json names (10 and older, then 11)
    "npm_config_manage_package_manager_versions": "false",
    "pnpm_config_manage_package_manager_versions": "false",
    "pnpm_config_pm_on_fail": "ignore",
    "npm_config_offline": "true",
    "npm_config_update_notifier": "false",
    "YARN_ENABLE_NETWORK": "0",
    "YARN_ENABLE_TELEMETRY": "0",
    "NODE_DISABLE_COMPILE_CACHE": "1",
    "DISABLE_V8_COMPILE_CACHE": "1",
    "RUSTUP_AUTO_INSTALL": "0",
    "CARGO_NET_OFFLINE": "true",
    "GOTOOLCHAIN": "local",
    "GOPROXY": "off",
    "UV_OFFLINE": "1",
    "UV_NO_CACHE": "1",
    "UV_PYTHON_DOWNLOADS": "never",
    "MISE_EXEC_AUTO_INSTALL": "0",
    "MISE_NOT_FOUND_AUTO_INSTALL": "0",
    "PROTO_AUTO_INSTALL": "false",
    "BUNDLE_FROZEN": "true",  # `bundle exec` may otherwise rewrite Gemfile.lock
    "BUNDLE_AUTO_INSTALL": "false",
    "PYTHONDONTWRITEBYTECODE": "1",
}
PROXIES = ("http_proxy", "https_proxy", "all_proxy")
# How a tool says that only a guard above kept it from fetching the version it needs.
WOULD_FETCH = re.compile(
    r"network access disabled|toolchain '[^']+' is not installed|"
    r"not installed for shim|version has not been installed|configured to use v\d",
    re.IGNORECASE,
)
WRAPPER = re.compile(r"\.ravdo/presets/([a-z]+)/\1-tool")
DIRECT = {"go": ("go", "gofmt"), "rust": ("cargo",)}  # preset commands without a wrapper
OPERATORS = set("();<>|&")
SKIP = "ravdo-skip: "
SETUP = "run .ravdo/ravdo setup"
NODE_TOOLS = ("eslint", "prettier", "vitest", "jest")  # `--version` is known to be harmless
GEMS = {"rspec": "rspec-core", "rails": "railties", "rubocop": "rubocop"}
FIND_GEM = "begin; Gem.bin_path(*ARGV); rescue LoadError, StandardError => e; abort e.message; end"
FIND_PYTEST = "import importlib.util as u, sys; sys.exit(0 if u.find_spec('pytest') else 100)"
IN_VENV = "import sys; sys.exit(sys.prefix == sys.base_prefix)"

OK, BAD, INFO = "ok", "bad", "info"


class Done(NamedTuple):
    code: int
    out: str
    err: str
    stopped: str = ""  # why doctor ended it: "timeout" or "network"

    @property
    def first(self) -> str:
        """The first line that says what went wrong."""
        for text in (self.err, self.out):
            for row in text.splitlines():
                if row.strip():
                    return row.strip()
        return f"exit {self.code}"


class Found(NamedTuple):
    state: str
    text: str


def simple(command: str) -> tuple[dict[str, str], list[str]] | None:
    """The assignments and words of the first command, or None when its failure may not count
    (`||`, `;`, a pipe) or the shell would expand what matters here."""
    if "\n" in command.strip():
        return None
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split, lexer.commenters = True, ""
    try:
        words = list(lexer)
    except ValueError:
        return None
    operators = [w for w in words if w and set(w) <= OPERATORS]
    if any(op != "&&" for op in operators):
        return None
    if operators:
        words = words[: words.index("&&")]
    if words[:1] == ["env"]:
        words = words[1:]
    env = {}
    while words and (match := re.match(r"([A-Za-z_]\w*)=(.*)", words[0], re.DOTALL)):
        env[match[1]] = match[2]
        words = words[1:]
    if not words or words[0].startswith("-") or re.search(r"[$`~*?\[]", "".join(env.values())):
        return None
    return None if re.search(r"[$`~*?\[]", words[0]) else (env, words)


class Probe:
    """One doctor run's probes; a tool that several commands use is asked once."""

    def __init__(self, cfg: config.Config):
        self.root = cfg.root
        self.preset = presets.selected(cfg)
        self.env: dict[str, str] = {}  # the assignments in front of the current command
        self.seen: dict[tuple, Done] = {}

    def report(self, name: str, command: str, line) -> bool:
        """Print what [commands].<name> runs; False when it is not a preset command to judge."""
        if name not in (*JOBS, "setup"):
            return False
        parts = simple(command)
        if not parts:
            return False
        self.env, argv = parts
        wrapper = WRAPPER.fullmatch(argv[1]) if argv[0] == "sh" and len(argv) > 2 else None
        if wrapper and (self.root / argv[1]).is_file():
            if name == "setup":
                return wrapper[1] == "python" and self.setup(argv, line)
            found = self.resolve(wrapper[1], argv)
        elif name != "setup" and argv[0] in DIRECT.get(self.preset or "", ()):
            found = getattr(self, self.preset)(argv)
        else:
            return False
        if found.state == INFO:
            print(f"info    commands.{name}: {found.text}")
        else:
            line(found.state == OK, f"commands.{name}: {found.text}")
        return True

    def resolve(self, kind: str, argv: list[str]) -> Found:
        done = self.run(["sh", argv[1], "resolve", *argv[2:]])
        if done.stopped:
            return self.stopped(f"{kind}-tool", done)
        notes = done.err.strip().splitlines()
        if done.code == 0 and not done.out and notes and notes[-1].startswith(SKIP):
            return Found(INFO, notes[-1].removeprefix(SKIP))
        if done.code or not done.out:
            return Found(BAD, done.first.removeprefix(f"{kind}-tool: "))
        return getattr(self, kind)(done.out.splitlines())

    # --- running a probe

    def run(self, argv: list[str]) -> Done:
        """Run argv in the project as the shell would, once. It ends at the timeout, or as soon as
        it reaches for the network: the proxy variables name a port that only doctor listens to."""
        key = (*argv, *sorted(self.env.items()))
        if key not in self.seen:
            try:
                with socket.create_server(("127.0.0.1", 0)) as trap:
                    self.seen[key] = self.start(argv, trap)
            except OSError:  # no loopback here: a closed port still keeps the tool offline
                self.seen[key] = self.start(argv, None)
        return self.seen[key]

    def start(self, argv: list[str], trap: socket.socket | None) -> Done:
        env = {**os.environ, **self.env, **GUARDS, "NO_PROXY": "", "no_proxy": ""}
        for name in [n for n in env if n.endswith("_TOOL_DRY")]:
            del env[name]
        proxy = f"http://127.0.0.1:{trap.getsockname()[1] if trap else 9}"
        env.update({n: proxy for name in PROXIES for n in (name, name.upper())})
        proc = subprocess.Popen(
            ["sh", "-c", 'exec "$@"', "sh", *argv],
            cwd=self.root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            start_new_session=True,  # a shim's children end with it
        )
        end, stopped = time.monotonic() + TIMEOUT, ""
        try:
            while not stopped:
                try:
                    out, err = proc.communicate(timeout=0.1)
                    break
                except subprocess.TimeoutExpired:
                    if trap and select.select([trap], [], [], 0)[0]:
                        stopped = "network"
                    elif time.monotonic() > end:
                        stopped = "timeout"
        finally:  # also on Ctrl-C, which does not reach another session
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            # Closed, not read to the end: a child that left the session may still hold them.
            proc.stdout.close()
            proc.stderr.close()
        if stopped:
            return Done(1, "", "", stopped)
        if proc.returncode and trap and select.select([trap], [], [], 0)[0]:
            stopped = "network"
        return Done(proc.returncode, out, err, stopped)

    def find(self, tool: str) -> str:
        """Where the shell finds the tool ("" when it does not; a builtin's own name)."""
        done = self.run(["sh", "-c", 'command -v "$1"', "sh", tool])
        if done.stopped:
            return tool  # no answer does not mean it is missing
        return done.out.strip() if done.code == 0 else ""

    def stopped(self, label: str, done: Done) -> Found:
        if done.stopped == "timeout":
            return Found(INFO, f"{label} was not checked: no answer in {TIMEOUT} seconds")
        why = "" if done.stopped else f": {done.first}"
        return Found(INFO, f"{label} was not checked: it would download something first{why}")

    def runs(self, argv: list[str], label: str = "", where: str = "is on PATH but ") -> Found:
        """Whether argv exits 0 (Godot: or prints its version). `label` names a found tool."""
        tool = argv[0]
        if not label:
            label, path = tool, self.find(tool)
            if not path:
                return Found(BAD, f"{tool} is not on PATH")
            if Path(os.path.realpath(self.root / path)).name == "volta-shim":
                return Found(INFO, f"{tool} was not checked: Volta may download it first")
        done = self.run(argv)
        if done.stopped or (done.code and WOULD_FETCH.search(done.err + done.out)):
            return self.stopped(label, done)
        if done.code and not (argv[1:] == ["--version"] and re.match(r"\d+\.\d+\.", done.out)):
            return Found(BAD, f"{label} {where}does not run: {done.first}")
        return Found(OK, label)

    # --- one method per preset: the finding for the command line its wrapper picked

    def python(self, argv: list[str]) -> Found:
        if argv[0] == "uv":
            return self.uv([a for a in argv[2:] if a != "--locked"])
        if "unittest" not in argv and "pytest" not in argv and len(argv) > 1:
            return self.runs([argv[0], "--version"])  # ruff
        found = self.runs([argv[0], "-c", ""])
        if found.state != OK:
            return found
        if "pytest" not in argv:
            return Found(OK, f"{argv[0]} (unittest)")
        done = self.run([argv[0], "-c", FIND_PYTEST])
        if done.code == 100:
            how = f"declare it for development and {SETUP}"
            return Found(BAD, f"pytest is not installed for {argv[0]}; {how}")
        return Found(OK, f"pytest ({argv[0]} -m pytest)")

    def uv(self, argv: list[str]) -> Found:
        """`uv run` may create or update the environment, so it is never started."""
        found = self.runs(["uv", "--version"])
        if found.state != OK:
            return found
        tool = "pytest" if "pytest" in argv else argv[0]
        locks = [
            d / "uv.lock" for d in (self.root, *self.root.parents) if (d / "uv.lock").is_file()
        ]
        place = self.env.get("UV_PROJECT_ENVIRONMENT") or os.environ.get("UV_PROJECT_ENVIRONMENT")
        if locks and tool != "python":
            text = locks[0].read_text(encoding="utf-8", errors="replace")
            local = locks[0].parent / (place or ".venv") / "bin" / tool
            if f'name = "{tool}"\n' not in text and not local.exists():
                if tool != "pytest" and self.find(tool):  # uv run falls back to PATH
                    return self.runs([tool, "--version"])
                return Found(BAD, f"{tool} is not in uv.lock; add it to the dev dependency group")
        why = "uv runs; the tool was not run, because uv may install it first"
        return Found(OK, f"{tool} through uv run ({why})")

    def setup(self, argv: list[str], line) -> bool:
        """Say when `ravdo setup` will refuse. Never a problem by itself: `check` may work with
        tools from elsewhere, and a tool that is missing has its own line."""
        done = self.run(["sh", argv[1], "resolve", *argv[2:]])
        if done.stopped:
            return False
        fix = ""
        if done.code:
            why = done.first.removeprefix("python-tool: ")
        elif (
            "--require-virtualenv" in done.out
            and self.run([done.out.split()[0], "-c", IN_VENV]).code == 1
        ):
            why = "no virtual environment is active"
            make = (
                "" if (self.root / ".venv/bin/activate").is_file() else "python3 -m venv .venv && "
            )
            fix = f"fix:    {make}. .venv/bin/activate && .ravdo/ravdo setup"
        else:
            return False
        line(False, f"commands.setup: setup will refuse: {why}", required=False)
        if fix:
            print(fix)
        return True

    def node(self, argv: list[str]) -> Found:
        manager, rest = argv[0], argv[1:]
        found = self.runs([manager, "--version"])
        if found.state != OK:
            return found
        version = self.run([manager, "--version"]).out.strip()
        scripts = {}
        if rest[0] == "run":
            via, name = f"{manager} run {rest[1]}", rest[1]
            data = json.loads((self.root / "package.json").read_text(encoding="utf-8"))
            scripts = data["scripts"]
            parts = simple(str(scripts[name]))
            tool = parts[1][0] if parts else ""
        else:
            name, via = "", f"{manager} {rest[0]}" if rest[0] in ("exec", "x") else manager
            tool = next(a for a in rest if a not in ("exec", "x", "--no", "--"))
        folders = (self.root, *self.root.parents)
        local = next((p for d in folders if (p := d / "node_modules/.bin" / tool).is_file()), None)
        if tool and local and tool in NODE_TOOLS:
            found = self.runs([str(local), "--version"], tool, "is installed but ")
            return Found(OK, f"{tool} ({via})") if found.state == OK else found
        path = str(local) if tool and local else self.find(tool) if tool else ""
        if name and (not tool or path):
            if "/" not in path:  # a shell builtin, or a script that is not one plain command
                return Found(OK, f"{manager} (the {name} script)")
            return Found(OK, f"{tool} ({via}; {tool} was found, not run)")
        text = f"{tool} is not installed ({via})"
        if (
            path  # a global tool: whether the manager takes it depends on its settings
            or f"pre{name}" in scripts  # may install it
            or (manager == "bun" and not name)
            or (manager == "npm" and not name and self.npm_exec_works(rest, tool))
            or (
                manager == "pnpm" and re.match(r"1[1-9]\.|[2-9]\d", version)
            )  # installs before a run
            or (manager == "yarn" and not version.startswith("1.") and self.yarn_installed(folders))
        ):
            return Found(INFO, f"{text}; the command may install or find it when it runs")
        return Found(BAD, f"{text}; {SETUP}")

    def npm_exec_works(self, rest: list[str], tool: str) -> bool:
        """npm exec fetches a missing tool; with --no it takes only one it fetched before."""
        if "--no" not in rest:
            return True
        cache = os.environ.get("npm_config_cache") or Path.home() / ".npm"
        return any(Path(cache).glob(f"_npx/*/node_modules/.bin/{tool}"))

    def yarn_installed(self, folders) -> bool:
        """Yarn 2 and newer may keep tools outside node_modules/.bin (Plug'n'Play)."""
        return any(
            (d / n).exists() for d in folders for n in (".pnp.cjs", ".pnp.js", "node_modules")
        )

    def rails(self, argv: list[str]) -> Found:
        """Ask Bundler for the gem. The tool is not started: an app's stub may start Spring or
        write a boot cache."""
        stub = argv[0] if argv[0].startswith("bin/") else ""
        tool = stub.removeprefix("bin/") or argv[2]
        if stub:
            if not os.access(self.root / stub, os.X_OK):
                return Found(BAD, f"{stub} is not executable")
            text = (self.root / stub).read_text(encoding="utf-8", errors="replace")
            if "ruby" not in text.partition("\n")[0]:
                return Found(OK, f"{stub} (found, not run)")
            found, via = self.runs(["ruby", "--version"]), stub
            if found.state == OK and "bundler" not in text and tool != "rails":
                return Found(OK, f"{tool} ({stub}; {tool} was not run)")
            ask = ["ruby", "-rbundler/setup"]
        else:
            found, via = self.runs(["bundle", "--version"]), "bundle exec"
            ask = ["bundle", "exec", "ruby"]
        if found.state != OK:
            return found
        why = self.bundler_writes()
        if why:
            return Found(OK, f"{tool} ({via}; {tool} was not run: {why})")
        done = self.run([*ask, "-e", FIND_GEM, GEMS[tool], tool])
        if done.stopped:
            return self.stopped(tool, done)
        frozen = r"frozen mode|deployment mode|bundle only supports platforms"
        if done.code and re.search(frozen, done.err + done.out):
            return Found(
                INFO, f"{tool} was not checked: Bundler would update Gemfile.lock: {done.first}"
            )
        if done.code:
            return Found(BAD, f"{tool} does not run through Bundler: {done.first}")
        return Found(OK, f"{tool} ({via})")

    def bundler_writes(self) -> str:
        """Why even a frozen Bundler could write or install here, or ""."""
        if not (self.root / "Gemfile.lock").is_file():
            return "without a Gemfile.lock Bundler writes one"
        given = {**os.environ, **self.env}
        if given.get("BUNDLE_AUTO_INSTALL", "false") not in ("false", "0", ""):
            return "BUNDLE_AUTO_INSTALL is set"
        for path in (self.root / ".bundle/config", Path.home() / ".bundle/config"):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if re.search(r'BUNDLE_AUTO_INSTALL: "?(true|1)|BUNDLE_FROZEN: "?(false|0)', text):
                return "the Bundler settings let it install gems or change Gemfile.lock"
        return ""

    def rust(self, argv: list[str]) -> Found:
        chain = [a for a in argv[1:2] if a.startswith("+")]  # cargo +nightly fmt
        sub = argv[1 + len(chain) :][:1]
        found = self.runs(["cargo", *chain, "--version"])
        if found.state != OK or sub not in (["clippy"], ["fmt"]):
            return found
        return self.runs(["cargo", *chain, *sub, "--version"], f"cargo {sub[0]}", "")

    def go(self, argv: list[str]) -> Found:
        # gofmt has no version flag; without arguments it formats its (empty) input.
        return self.runs(["gofmt"] if argv[0] == "gofmt" else ["go", "version"])

    def godot(self, argv: list[str]) -> Found:
        if argv[0] != "uvx":
            return self.runs([argv[0], "--version"])
        found = self.runs(["uvx", "--version"])
        if found.state != OK:
            return found
        return Found(OK, f"{argv[3]} through uvx (uvx runs; it may download {argv[3]} first)")
