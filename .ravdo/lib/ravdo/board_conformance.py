"""The board backend conformance suite (ADR-0006) and `ravdo board`.

`ravdo board conformance [name|path]` runs every verb of a backend (default: the configured one)
over the JSON protocol against a fresh scratch project, including concurrent creates, and exits
1 on any failure. The shared adapter checks (adapter_conformance) run first and last.
`ravdo board <verb> [args]` calls one verb and prints its JSON (stdin is the payload for create,
records-sync and init).
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import adapter_conformance, board_backend, config, plugins, taskshape

PAYLOAD_VERBS = ("create", "records-sync", "init")
RACERS = 4


class Suite(adapter_conformance.Suite):
    def shaped(self, task: dict) -> dict:
        bad = taskshape.problems(task)
        assert not bad, "; ".join(bad)
        return task

    def race(self, titles: list[str]) -> list[tuple[int, dict]]:
        """Run one create per title at the same time, each its own process."""
        with plugins.protocol_env(self.backend.cfg) as env:
            procs = [
                subprocess.Popen(
                    [str(self.backend.path), "create"],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    env=env,
                    cwd=self.backend.cfg.root,
                )
                for _ in titles
            ]
            outs = [
                p.communicate(json.dumps(self.payload(t)), timeout=120)[0]
                for p, t in zip(procs, titles, strict=False)
            ]
        return [
            (p.returncode, json.loads(out or "{}")) for p, out in zip(procs, outs, strict=False)
        ]

    def raw_create(self, text: str) -> tuple[int, dict]:
        """One create whose stdin is `text` verbatim (not JSON-encoded): (exit code, output)."""
        with plugins.protocol_env(self.backend.cfg) as env:
            proc = subprocess.run(
                [str(self.backend.path), "create"],
                input=text,
                capture_output=True,
                text=True,
                env=env,
                cwd=self.backend.cfg.root,
                timeout=120,
            )
        return proc.returncode, json.loads(proc.stdout or "{}")

    def payload(self, title: str, **extra) -> dict:
        base = {"title": title, "criteria": ["It works"]}
        if self.made.get("milestone"):
            base["milestone"] = self.made["milestone"]
        return {**base, **extra}


def checks(s: Suite) -> None:
    def init():
        if not s.backend.has("init"):
            return "no init verb (optional)"
        assert isinstance(
            s.call("init", payload={"name": "conformance", "prefix": "CF"})["created"], list
        )

    def empty():
        assert s.call("list")["tasks"] == [], "a fresh board must list no tasks"

    def milestones():
        found = s.call("milestones")["milestones"]
        assert all(isinstance(m.get("id"), str) and isinstance(m.get("title"), str) for m in found)
        s.made["milestone"] = found[0]["id"] if found else None
        return f"{len(found)} milestone(s)"

    def create():
        task = s.shaped(
            s.call(
                "create",
                payload=s.payload(
                    "[CF-001] First task",
                    labels=["lane-core", "size-S"],
                    priority="high",
                    body="Synthetic body text.",
                ),
            )["task"]
        )
        assert task["title"] == "[CF-001] First task" and task["status"] == "To Do", task
        assert {"lane-core", "size-S"} <= set(task["labels"]), task["labels"]
        assert (task["lane"], task["size"], task["priority"]) == ("core", "S", "high"), task
        assert task["criteria"] == [{"text": "It works", "done": False}], task["criteria"]
        assert "Synthetic body text." in task["body"], task["body"]
        assert task["milestone"] == s.made["milestone"], task["milestone"]
        s.made["first"] = task
        return task["id"]

    def malformed_stdin():
        def refuse():
            for text in ("not json", "{", "[1]"):
                rc, out = s.raw_create(text)
                assert rc == 1 and out.get("code") == "invalid-input" and out.get("error"), (
                    text,
                    rc,
                    out,
                )

        adapter_conformance.unchanged(s, refuse)

    def get():
        first = s.made["first"]
        assert s.shaped(s.call("get", first["id"])["task"])["title"] == first["title"]
        s.fails("get", "CF-9999")

    def duplicate():
        message = s.fails("create", payload=s.payload("[CF-001] Same roadmap id"))
        assert "CF-001" in message, message

    def dependency():
        first = s.made["first"]["id"]
        task = s.shaped(
            s.call("create", payload=s.payload("[CF-002] Second", dependencies=[first]))["task"]
        )
        assert [d.upper() for d in task["dependencies"]] == [first.upper()], task["dependencies"]

    def update_status():
        first = s.made["first"]["id"]
        assert s.call("update-status", first, "In Progress")["task"]["status"] == "In Progress"
        assert s.call("get", first)["task"]["status"] == "In Progress"
        s.fails("update-status", first, "Bogus")

    def listing():
        tasks = [s.shaped(t) for t in s.call("list")["tasks"]]
        titles = sorted(t["title"] for t in tasks)
        assert titles == ["[CF-001] First task", "[CF-002] Second"], titles

    def concurrent_same_id():
        results = s.race([f"[CF-010] Racer {n}" for n in range(RACERS)])
        winners = [out for rc, out in results if rc == 0]
        assert len(winners) == 1, (
            f"{len(winners)} of {RACERS} concurrent creates of CF-010 succeeded"
        )
        assert all("error" in out for rc, out in results if rc), (
            "a refused create must return an error"
        )
        owners = [
            t for t in s.call("list")["tasks"] if taskshape.roadmap_id(t["title"]) == "CF-010"
        ]
        assert len(owners) == 1, f"{len(owners)} tasks hold CF-010"

    def concurrent_distinct_ids():
        results = s.race([f"[CF-02{n}] Parallel {n}" for n in range(RACERS)])
        assert all(rc == 0 for rc, _ in results), [out.get("error") for rc, out in results if rc]
        ids = {out["task"]["id"].upper() for _, out in results}
        assert len(ids) == RACERS, f"concurrent creates got ids {sorted(ids)}"

    def validate():
        problems = s.call("validate")["problems"]
        assert problems == [], problems

    def records_sync():
        root = s.backend.cfg.root
        record = root / "docs/records/adr/0001-pick-a-thing.md"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(
            "---\nid: decision-adr-1\ntitle: 'ADR-0001: Pick a thing'\nstatus: accepted\n---\n"
        )
        wanted = {
            "records": [
                {
                    "kind": "adr",
                    "id": "decision-adr-1",
                    "number": 1,
                    "title": "ADR-0001: Pick a thing",
                    "path": "docs/records/adr/0001-pick-a-thing.md",
                }
            ]
        }
        assert isinstance(s.call("records-sync", payload=wanted)["changes"], int)
        problems = s.call("records-sync", "--check", payload=wanted)["problems"]
        assert problems == [], problems

    def snapshot():
        if not s.backend.has("snapshot"):
            return "no snapshot verb (optional)"
        got = s.call("snapshot")
        assert [t["id"] for t in got["tasks"]] == [t["id"] for t in s.call("list")["tasks"]], (
            "tasks differ from list"
        )
        assert got["milestones"] == s.call("milestones")["milestones"], "milestones differ"
        assert got["problems"] == s.call("validate")["problems"], "problems differ from validate"

    adapter_conformance.first(s)
    adapter_conformance.paths(s)
    for name, test in (
        ("init", init),
        ("empty board", empty),
        ("milestones", milestones),
        ("create", create),
        ("get", get),
        ("duplicate roadmap id refused", duplicate),
        ("malformed stdin is invalid-input", malformed_stdin),
        ("create with a dependency", dependency),
        ("update-status", update_status),
        ("list", listing),
        ("concurrent creates of one roadmap id", concurrent_same_id),
        ("concurrent creates of distinct ids", concurrent_distinct_ids),
        ("validate", validate),
        ("records-sync", records_sync),
        ("snapshot", snapshot),
    ):
        s.check(name, test)
    adapter_conformance.last(s)


def target(spec: str, cfg: config.Config | None) -> tuple[str, Path]:
    """(name, executable) for a backend name or path, resolved like [board] backend."""
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    backend = board_backend.resolve(
        config.Config(cfg.root, config.merge(cfg.data, {"board": {"backend": spec}}))
    )
    return backend.name, backend.path


def run(spec: str, cfg: config.Config | None = None) -> list[tuple[str, bool, str]]:
    """(check, passed, detail) for every check, against a fresh scratch project."""
    name, path = target(spec, cfg)
    root = Path(tempfile.mkdtemp(prefix="ravdo-conformance-")).resolve()
    try:
        # asdf and mise pick tool versions from the working directory, which is the scratch root.
        pins = (cfg.root if cfg else Path.cwd()) / ".tool-versions"
        if pins.is_file():
            shutil.copyfile(pins, root / pins.name)
        bridge = dict(
            (cfg.get("board", "cli") if cfg else None) or {}
        )  # cli-bridge: same commands, own scratch root
        if bridge:
            bridge.setdefault("base", str(cfg.root))
        data = config.merge(
            config.DEFAULTS,
            {
                "project": {"name": "conformance", "prefix": "CF"},
                "board": {"backend": str(path), "cli": bridge},
            },
        )
        suite = Suite(board_backend.Backend(config.Config(root, data), name, path))
        checks(suite)
        return suite.results
    finally:
        shutil.rmtree(root, ignore_errors=True)


def report(results: list[tuple[str, bool, str]]) -> int:
    """Print one line per check and the summary; the exit code (1 on any failure)."""
    for check_name, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'} {check_name}" + (f": {detail}" if detail else ""))
    failed = sum(not ok for _, ok, _ in results)
    print(
        f"conformance: all {len(results)} passed"
        if not failed
        else f"conformance: {failed} of {len(results)} failed"
    )
    return 1 if failed else 0


def main(cfg: config.Config, argv: list[str]) -> int:
    if not argv:
        print(
            "usage: ravdo board conformance [name|path] | ravdo board <verb> [args]",
            file=sys.stderr,
        )
        return 2
    try:
        if argv[0] == "conformance":
            spec = argv[1] if len(argv) > 1 else cfg.get("board", "backend")
            return report(run(spec, cfg))
        payload = (
            json.loads(sys.stdin.read() or "{}")
            if argv[0] in PAYLOAD_VERBS and not sys.stdin.isatty()
            else None
        )
        print(
            json.dumps(
                board_backend.resolve(cfg).call(argv[0], *argv[1:], payload=payload), indent=2
            )
        )
        return 0
    except board_backend.BackendError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
