"""The project command profile suite (ADR-0007): `ravdo command conformance`.

`test` and `format` stay the user's own shell strings (no JSON wrapper); the host supplies the
adapter semantics. This runs them through the public path (`check.passthrough_main`, the handler
behind `ravdo test` and `ravdo format`) in a fresh scratch project with synthetic probe commands,
and checks the boundary with check's internal calls and with public overrides. Exits 1 on failure.
"""

import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

from . import check, config, plugins

PROBE = (
    'sh -c \'pwd > cwd.out; printf "[%s]\\n" "$@" > args.out; '
    'echo "[$RAVDO_JOBS]" > jobs.out; echo ran-$0 > which.out; exit ${PROBE_RC:-0}\' @TAG@'
)


def tagged(tag: str) -> str:
    return PROBE.replace("@TAG@", tag)


TRICKY = ["plain", "two words", "it's", "$HOME", "a;b"]


def scratch(commands: dict[str, str], override: dict[str, str] | None = None) -> config.Config:
    root = Path(tempfile.mkdtemp(prefix="ravdo-conformance-")).resolve()
    data = {
        "project": {"name": "conformance", "prefix": "CF"},
        "commands": {**commands, "override": override or {}},
    }
    return config.Config(root, config.merge(config.DEFAULTS, data))


def call(cfg: config.Config, name: str, *args: str, env: dict[str, str] | None = None) -> int:
    """The handler behind `ravdo <name> ...`, started from a directory outside the project."""
    elsewhere = Path(tempfile.mkdtemp(prefix="ravdo-conformance-cwd-")).resolve()
    here = Path.cwd()
    saved = dict(os.environ)
    os.environ.pop("RAVDO_JOBS", None)
    os.environ.update(env or {})
    os.chdir(elsewhere)
    try:
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return check.passthrough_main(cfg, name, list(args))
    finally:
        os.chdir(here)
        os.environ.clear()
        os.environ.update(saved)
        shutil.rmtree(elsewhere, ignore_errors=True)


def read(cfg: config.Config, name: str) -> str:
    return (cfg.root / name).read_text(encoding="utf-8")


def probes(extra: dict[str, str] | None = None) -> config.Config:
    cmds = {n: tagged(n) for n in ("test", "format")}
    return scratch({**cmds, **(extra or {})})


def command_checks(name: str) -> list[tuple[str, object]]:
    def arguments():
        cfg = probes()
        assert call(cfg, name, *TRICKY) == 0
        got = read(cfg, "args.out").splitlines()
        assert got == [f"[{a}]" for a in TRICKY], f"arguments arrived as {got}"

    def working_directory():
        cfg = probes()
        assert call(cfg, name) == 0
        assert read(cfg, "cwd.out").strip() == str(cfg.root), read(cfg, "cwd.out")

    def exit_status():
        cfg = probes()
        assert call(cfg, name, env={"PROBE_RC": "7"}) == 7, "the exit status was not kept"

    def unconfigured():
        assert call(scratch({}), name) == 2, "an unset command did not exit 2"

    def job_cap():
        cfg = probes()
        assert call(cfg, name, "--jobs", "3") == 0
        assert read(cfg, "jobs.out").strip() == "[3]", read(cfg, "jobs.out")
        assert call(cfg, name) == 0
        assert read(cfg, "jobs.out").strip() == "[]", "RAVDO_JOBS leaked in without --jobs"
        assert read(cfg, "args.out").strip() == "[]", "--jobs reached the command as an argument"

    return [
        (f"{name}: extra arguments arrive intact", arguments),
        (f"{name}: runs in the project root", working_directory),
        (f"{name}: exit status passes through", exit_status),
        (f"{name}: unconfigured command exits 2", unconfigured),
        (f"{name}: --jobs N sets RAVDO_JOBS", job_cap),
    ]


def checks() -> list[tuple[str, object]]:
    def full_fallback():
        cfg = probes()
        assert call(cfg, "test", "--full") == 0
        assert read(cfg, "which.out").strip() == "ran-test", "no test_full: --full must use test"

    def full_selected():
        cfg = probes({"test_full": tagged("test_full")})
        assert call(cfg, "test", "--full") == 0
        assert read(cfg, "which.out").strip() == "ran-test_full", "--full ignored test_full"
        assert call(cfg, "test") == 0
        assert read(cfg, "which.out").strip() == "ran-test", "test_full ran without --full"
        assert read(cfg, "args.out").strip() == "[]", "--full reached the command as an argument"

    def public_override():
        script = (
            "#!/bin/sh\npwd > cwd.out\nprintf '[%s]\\n' \"$@\" > args.out\necho over > which.out\n"
        )
        cfg = scratch({"test": tagged("test")}, {"test": "tools/test"})
        (cfg.root / "tools").mkdir()
        (cfg.root / "tools/test").write_text(script)
        (cfg.root / "tools/test").chmod(0o755)
        from . import dispatch

        here = Path.cwd()
        caller = Path(tempfile.mkdtemp(prefix="ravdo-conformance-cwd-")).resolve()
        os.chdir(caller)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                rc = dispatch.dispatch("test", ["a b"], cfg)
        finally:
            os.chdir(here)
        try:
            assert rc == 0, f"override exit {rc}"
            where = lambda n: (caller / n).read_text(encoding="utf-8").strip()  # noqa: E731
            assert where("which.out") == "over", "the shell string ran, not the override"
            assert where("args.out") == "[a b]", "override arguments"
            assert where("cwd.out") == str(caller), "an override must keep the caller's cwd"
        finally:
            shutil.rmtree(caller, ignore_errors=True)

    def check_ignores_override():
        cfg = scratch(
            {"test": "echo shell > which.out", "test_full": "echo full > which.out"},
            {"test": "tools/test"},
        )
        (cfg.root / "tools").mkdir()
        (cfg.root / "tools/test").write_text("#!/bin/sh\necho over > which.out\n")
        (cfg.root / "tools/test").chmod(0o755)
        assert plugins.override("test", cfg) == "tools/test"
        for full, want in ((False, "shell"), (True, "full")):
            spec = {"name": "test", "cmd": check.command_for(cfg, "test", full), "log": "t.log"}
            with contextlib.redirect_stdout(io.StringIO()):
                (res,) = check.execute(cfg, [spec], 30, None, full)
            assert res["rc"] == 0, res
            assert read(cfg, "which.out").strip() == want, f"check job: {read(cfg, 'which.out')}"

    def check_job_cap():
        cfg = scratch({"test": "echo [$RAVDO_JOBS] > jobs.out"})
        saved = dict(os.environ)
        os.environ.pop("RAVDO_JOBS", None)
        try:
            for jobs, want in ((2, "[2]"), (None, "[]")):
                cmd = check.command_for(cfg, "test", False)
                spec = {"name": "test", "cmd": cmd, "log": "t.log"}
                with contextlib.redirect_stdout(io.StringIO()):
                    (res,) = check.execute(cfg, [spec], 30, jobs, False)
                assert res["rc"] == 0, res
                got = read(cfg, "jobs.out").strip()
                assert got == want, f"check job saw RAVDO_JOBS as {got}, wanted {want}"
        finally:
            os.environ.clear()
            os.environ.update(saved)

    return [
        *command_checks("test"),
        *command_checks("format"),
        ("test: --full falls back to test", full_fallback),
        ("test: --full selects test_full, plain test does not", full_selected),
        ("public override replaces the command, keeps caller cwd", public_override),
        ("check jobs use [commands] strings, not public overrides", check_ignores_override),
        ("check --jobs N sets RAVDO_JOBS for a job (unset without)", check_job_cap),
    ]


@contextlib.contextmanager
def contained_temp():
    """Point tempfile at one private directory for the run and remove it afterwards.

    Every scratch project and caller directory the checks create lands inside it, so a run
    (passing or failing) leaves nothing behind in the user's temp directory.
    """
    with tempfile.TemporaryDirectory(prefix="ravdo-conformance-run-") as base:
        saved = tempfile.tempdir
        tempfile.tempdir = base
        try:
            yield Path(base)
        finally:
            tempfile.tempdir = saved


def run() -> list[tuple[str, bool, str]]:
    results = []
    with contained_temp():
        for name, test in checks():
            try:
                test()
                results.append((name, True, ""))
            except (AssertionError, OSError) as err:
                results.append((name, False, f"{type(err).__name__}: {err}"))
    return results


def report(results: list[tuple[str, bool, str]]) -> int:
    for name, ok, detail in results:
        print(
            f"{'ok      ' if ok else 'FAILED  '}{name}"
            + (f": {detail}" if detail and not ok else "")
        )
    failed = sum(not ok for _, ok, _ in results)
    print(f"command conformance: {len(results) - failed} of {len(results)} passed")
    return 1 if failed else 0


def main(cfg: config.Config | None, args: list[str]) -> int:
    if args[:1] != ["conformance"] or len(args) > 1:
        print("usage: ravdo command conformance", file=sys.stderr)
        return 2
    return report(run())
