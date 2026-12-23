"""Reusable telemetry load/append suite, through the normal selected host path."""

import json
import os
import tempfile
from pathlib import Path
from unittest import mock

from .. import adapter_conformance, config
from . import store


def checks(s):
    def empty():
        def read():
            for collection in store.COLLECTIONS:
                assert s.backend.load(collection) == {}

        adapter_conformance.unchanged(s, read)

    def append():
        for collection in store.COLLECTIONS:
            assert s.backend.append(collection, {"id": "synthetic", "count": 1}) is True
            assert s.backend.load(collection) == {"synthetic": {"id": "synthetic", "count": 1}}

    def duplicate():
        def repeat():
            for collection in store.COLLECTIONS:
                assert s.backend.append(collection, {"id": "synthetic", "count": 1}) is False

        adapter_conformance.unchanged(s, repeat)

    def latest():
        assert s.backend.append(store.ATTEMPTS, {"id": "synthetic", "count": 2}) is True
        assert s.backend.append(store.ATTEMPTS, {"id": "second", "count": 3}) is True
        assert s.backend.load(store.ATTEMPTS) == {
            "synthetic": {"id": "synthetic", "count": 2},
            "second": {"id": "second", "count": 3},
        }
        for collection in (store.OUTCOMES, store.TIMINGS):
            assert s.backend.load(collection) == {"synthetic": {"id": "synthetic", "count": 1}}

    def read_only():
        adapter_conformance.unchanged(s, lambda: s.backend.load(store.ATTEMPTS))

    def invalid():
        def refuse():
            # Raw exchange proves the executable itself rejects input, beyond host validation.
            for verb, payload in (
                ("load", {"collection": "../escape"}),
                ("append", {"collection": "attempts", "record": {}}),
                ("append", {"collection": "attempts", "record": {"id": 1}}),
                ("append", {"collection": "attempts", "record": {"id": ""}}),
            ):
                rc, out = s.backend.exchange(verb, [], payload)
                assert rc == 1 and isinstance(out.get("error"), str), out

        adapter_conformance.unchanged(s, refuse)

    adapter_conformance.first(s)
    for name, test in (
        ("empty reads change nothing", empty),
        ("append in each collection", append),
        ("duplicate append changes nothing", duplicate),
        ("latest id wins and collections stay separate", latest),
        ("populated reads change nothing", read_only),
        ("invalid writes change nothing", invalid),
    ):
        s.check(name, test)
    adapter_conformance.last(s)


def run(spec: str, cfg: config.Config | None = None) -> list[tuple[str, bool, str]]:
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    selected = store.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"telemetry": {"store": spec}}))
    )
    with (
        tempfile.TemporaryDirectory(prefix="ravdo-telemetry-conformance-") as tmp,
        mock.patch.dict(os.environ),
    ):
        os.environ.pop(store.OVERRIDE, None)  # the suite stays in its scratch project
        root = Path(tmp).resolve()
        # Explicit executable selection exercises the wire path, even for bundled JSONL.
        (root / "ravdo.toml").write_text(
            '[project]\nname = "conformance"\nprefix = "CF"\n[telemetry]\n'
            f"store = {json.dumps(selected.path.as_posix())}\n",
            encoding="utf-8",
        )
        suite = adapter_conformance.Suite(store.resolve(config.load(root)))
        checks(suite)
        return suite.results
