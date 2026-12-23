"""Reusable records profile suite, on the shared adapter harness, in a fresh project."""

import json
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import adapter_conformance, config, records, records_store, recordshape


def checks(s):
    root = s.backend.cfg.root

    def empty():
        adapter_conformance.unchanged(s, lambda: s.call("list"))
        assert s.call("list")["records"] == []

    def create():
        rec = s.call(
            "create",
            payload={
                "kind": "adr",
                "title": "Synthetic choice",
                "date": "2026-01-02",
                "body": "Synthetic body.",
            },
        )["record"]
        assert (rec["number"], rec["status"], rec["date"]) == (1, "proposed", "2026-01-02"), rec
        assert "Synthetic choice" in rec["title"] and rec["body"] == "Synthetic body.", rec
        s.made["first"] = rec

    def get():
        first = s.made["first"]
        adapter_conformance.unchanged(s, lambda: s.call("get", first["id"]))
        assert s.call("get", first["id"])["record"] == first
        s.fails("get", "decision-adr-9999")

    def numbering():
        second = s.call("create", payload={"kind": "adr", "title": "Second choice"})["record"]
        assert second["number"] == 2
        for kind in ("cdr", "cir"):
            rec = s.call("create", payload={"kind": kind, "title": "Independent kind"})["record"]
            assert rec["number"] == 1
            assert rec["status"] == ("" if kind == "cir" else "proposed")

    def listing():
        all_rows = s.call("list")["records"]
        assert len(all_rows) == 4, all_rows
        for kind, count in (("adr", 2), ("cdr", 1), ("cir", 1)):
            rows = s.call("list", kind)["records"]
            assert len(rows) == count and all(r["kind"] == kind for r in rows), rows

    def statuses():
        for status in sorted(recordshape.STATUSES - {"proposed"}):
            rec = s.call(
                "create", payload={"kind": "cdr", "title": f"Status {status}", "status": status}
            )["record"]
            assert rec["status"] == status

    def invalid():
        def refuse():
            for payload in (
                {"kind": "bogus", "title": "No"},
                {"kind": "adr", "title": ""},
                {"kind": "adr", "title": "No", "status": "bogus"},
                {"kind": "adr", "title": "No", "body": 1},
            ):
                s.fails("create", payload=payload)

        adapter_conformance.unchanged(s, refuse)

    def race():
        def create_one(n):
            return records_store.Store(s.backend.cfg, s.backend.name, s.backend.path).call(
                "create", payload={"kind": "adr", "title": f"Concurrent choice {n}"}
            )["record"]

        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(create_one, range(4)))
        assert sorted(r["number"] for r in rows) == [3, 4, 5, 6], rows
        assert len(s.call("list", "adr")["records"]) == 6

    def sync():
        assert records.sync(root) > 0
        assert records.sync(root) == 0, "sync must be idempotent"

    def validate():
        adapter_conformance.unchanged(s, lambda: s.call("validate"))
        assert s.call("validate")["problems"] == []
        assert records.validate(root) == []

    def board_view():
        waiting = records.proposed(root)
        assert "ADR-0001" in [r["id"] for r in waiting]
        assert "CDR-0001" in [r["id"] for r in waiting]
        assert len(waiting) == 7, waiting  # six ADRs and one proposed CDR
        # The default board's records-sync creates real readable tracker entries for both stores.
        links = list((root / "backlog/decisions").glob("*.md"))
        assert len(links) == 11 and all(p.is_file() for p in links), links
        assert any("Synthetic body." in p.read_text() for p in links)
        from . import records_views

        assert records_views.project(s.backend, check=True)["problems"] == []

    def cir_draft():
        draft = "Status: done 2026-01-02\n\n**Scope / outcome.** Synthetic slice."
        rec = s.call(
            "create",
            payload={
                "kind": "cir",
                "title": "Seeded slice",
                "cir_draft": draft,
            },
        )["record"]
        expected = (
            f"# {recordshape.label(rec)}: Seeded slice\n\n{draft}\n\n"
            "## Implementation notes (worker)\n\n## Integration notes (coordinator)\n"
        )
        assert rec["body"].lstrip() == expected, rec
        assert s.call("get", rec["id"])["record"] == rec
        body = "Synthetic CIR body.\n"
        raw = s.call("create", payload={"kind": "cir", "title": "Raw", "body": body})["record"]
        assert raw["body"] == body, raw
        for extra in ({"cir_draft": 1}, {"cir_draft": draft, "body": body}):
            s.fails("create", payload={"kind": "cir", "title": "Invalid", **extra})
        s.fails("create", payload={"kind": "adr", "title": "Invalid", "cir_draft": draft})

    adapter_conformance.first(s)
    adapter_conformance.paths(s)
    for name, test in (
        ("empty store and read-only list", empty),
        ("create metadata and body", create),
        ("get and not-found", get),
        ("per-kind numbering", numbering),
        ("list and kind filter", listing),
        ("decision statuses", statuses),
        ("invalid creates change nothing", invalid),
        ("concurrent numbering", race),
        ("sync and idempotence", sync),
        ("validate without mutation", validate),
        ("proposed decisions and board views", board_view),
        ("seeded CIR framing and explicit body round-trip", cir_draft),
    ):
        s.check(name, test)
    adapter_conformance.last(s)


def run(spec: str, cfg: config.Config | None = None) -> list[tuple[str, bool, str]]:
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    target = records_store.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"records": {"store": spec}}))
    )
    root = Path(tempfile.mkdtemp(prefix="ravdo-records-conformance-")).resolve()
    try:
        # Internal callers reload the scratch configuration, so they exercise this same executable.
        (root / "ravdo.toml").write_text(
            '[project]\nname = "conformance"\nprefix = "CF"\n[records]\n'
            f"store = {json.dumps(target.path.as_posix())}\n",
            encoding="utf-8",
        )
        backend = records_store.Store(config.load(root), target.name, target.path)
        suite = adapter_conformance.Suite(backend)
        checks(suite)
        return suite.results
    finally:
        shutil.rmtree(root, ignore_errors=True)
