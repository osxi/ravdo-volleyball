"""Shared adapter conformance (ADR-0007): checks every structured adapter passes, whatever its seam.

A seam's suite runs `first` before its profile checks and `last` after them, against its adapter
in a fresh scratch project, through the same host path as normal use (adapter.Adapter). `run`
does that with no profile checks, for a seam that has none yet. A store's suite runs in
`two_roots`: a separate workflow root (ADR-0009), and a code root it must leave alone.
"""

import contextlib
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from . import adapter, config, recordshape

UNKNOWN = "ravdo-conformance-no-such-verb"


class Suite:
    def __init__(self, backend: adapter.Adapter):
        self.backend, self.made, self.results = backend, {}, []

    def check(self, name: str, test) -> None:
        try:
            detail = test() or ""
            self.results.append((name, True, detail))
        except (AssertionError, adapter.AdapterError, KeyError, TypeError, ValueError) as err:
            self.results.append((name, False, f"{type(err).__name__}: {err}"))

    def call(self, verb: str, *args: str, payload: dict | None = None) -> dict:
        return self.backend.call(verb, *args, payload=payload)

    def fails(self, verb: str, *args: str, payload: dict | None = None) -> str:
        try:
            self.call(verb, *args, payload=payload)
        except adapter.AdapterError as err:
            return str(err)
        raise AssertionError(f"{verb} {' '.join(args)} succeeded but must fail")


@contextlib.contextmanager
def two_roots(prefix: str):
    """An empty scratch (code root, workflow root). A link in the environment is hidden meanwhile,
    or an adapter that calls ravdo itself would write to the caller's real workflow."""
    link = os.environ.pop(config.LINK_ENV, None)
    root = Path(tempfile.mkdtemp(prefix=prefix)).resolve()
    try:
        for name in ("code", "workflow"):
            (root / name).mkdir()
        yield root / "code", root / "workflow"
    finally:
        shutil.rmtree(root, ignore_errors=True)
        if link is not None:
            os.environ[config.LINK_ENV] = link


def tree(root: Path) -> dict[str, str]:
    """Every file under `root` and a hash of its content, to prove a call changed nothing."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def unchanged(s: Suite, action) -> None:
    root = s.backend.home
    before = tree(root)
    action()
    after = tree(root)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    assert not changed, f"changed {', '.join(changed)}"


def first(s: Suite) -> None:
    def capabilities():
        return s.backend.capabilities().get("name", "")

    s.check("capabilities", capabilities)


def paths(s: Suite) -> None:
    """For a profile whose capabilities may list `paths` (board and records, CDR-0004): each
    entry is project-relative, the rule `worker finish` applies to the paths it commits."""

    def project_relative():
        caps = s.backend.capabilities(complete=False)
        if "paths" not in caps:
            return "none listed (optional)"
        bad = [p for p in caps["paths"] if not recordshape.relative_path(p)]
        assert not bad, f"not project-relative: {', '.join(map(repr, bad))}"
        return ", ".join(caps["paths"])

    s.check("advertised paths", project_relative)


def last(s: Suite) -> None:
    def read_only():
        unchanged(s, lambda: s.backend.exchange("capabilities", [], None))

    def unknown_verb():
        def refuse():
            rc, out = s.backend.exchange(UNKNOWN, [], None)
            assert rc == 1, f"exit {rc}, not 1"
            assert isinstance(out.get("error"), str) and out["error"], "no error message"
            assert out.get("code", "unsupported-verb") == "unsupported-verb", (
                f"code {out['code']!r}, not unsupported-verb"
            )

        unchanged(s, refuse)

    def code_untouched():
        found = sorted(p.name for p in s.backend.cfg.root.iterdir())
        assert not found, f"wrote {', '.join(found)} in RAVDO_CODE_ROOT; data goes in RAVDO_ROOT"

    s.check("capabilities change nothing", read_only)
    s.check("unknown verb", unknown_verb)
    if s.backend.cfg.linked:  # last: every write is done
        s.check("the code root is left alone", code_untouched)


def show(results) -> None:
    """One line per check; the detail of a failure, and why an optional part was skipped."""
    for name, ok, detail in results:
        told = f": {detail}" if not ok or detail.startswith("skipped") else ""
        print(f"{'ok      ' if ok else 'FAILED  '}{name}{told}")


def run(
    seam: str, spec: str, cfg: config.Config | None = None, required: tuple[str, ...] = ()
) -> list[tuple[str, bool, str]]:
    """(check, passed, detail) for the shared checks, against a fresh scratch project.

    `spec` is resolved against `cfg` (a missing adapter raises, nothing else is tested).
    """
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    name, path = adapter.locate(cfg, seam, spec)
    root = Path(tempfile.mkdtemp(prefix="ravdo-conformance-")).resolve()
    try:
        data = config.merge(config.DEFAULTS, {"project": {"name": "conformance", "prefix": "CF"}})
        found = adapter.Adapter(
            config.Config(root, data), seam, name, path, required=("capabilities", *required)
        )
        suite = Suite(found)
        first(suite)
        last(suite)
        return suite.results
    finally:
        shutil.rmtree(root, ignore_errors=True)
