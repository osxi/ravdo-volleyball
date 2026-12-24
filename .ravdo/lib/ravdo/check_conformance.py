"""The check runner conformance suite (ADR-0007): `ravdo check conformance [name|path]`.

Runs the `run` verb of a runner (default: [check] runner) against a fresh scratch project with
synthetic shell jobs, between the shared adapter checks (adapter_conformance). The bundled runner
is checked through its executable, the same way a BYO one is. Exits 1 on any failure.
"""

import shutil
import sys
import tempfile
import time
from pathlib import Path

from . import adapter, adapter_conformance, check_runner, config

BARRIER = (
    "touch started-$$; for i in $(seq 100); "
    "do [ $(ls started-* | wc -l) -ge 3 ] && exit 0; sleep 0.1; done; exit 1"
)
LOCK = "mkdir lock-dir && sleep 0.3 && rmdir lock-dir"


def spec(name: str, cmd: str) -> dict:
    return {"name": name, "cmd": cmd, "log": f"reports/check/{name}.log"}


class Suite(adapter_conformance.Suite):
    def run_jobs(self, specs: list[dict], timeout: int = 30, jobs: int | None = None) -> dict:
        out = self.call("run", payload={"specs": specs, "timeout": timeout, "jobs": jobs})
        names = [j.get("name") for j in out["jobs"]]
        assert names == [s["name"] for s in specs], f"results {names}, not the spec order"
        return out

    def log(self, name: str) -> str:
        return (self.backend.cfg.root / f"reports/check/{name}.log").read_text(encoding="utf-8")


def checks(s: Suite) -> None:
    def passing():
        out = s.run_jobs([spec("one", "echo hello-one"), spec("two", "echo hello-two >&2")])
        assert out["success"] is True and [j["rc"] for j in out["jobs"]] == [0, 0], out
        assert "hello-one" in s.log("one"), "stdout is not in the log"
        last = s.log("one").strip().splitlines()[-1]  # where `check` looks for a skip line
        assert last == "hello-one", f"the log ends with {last!r}, not the job's last line"
        assert "hello-two" in s.log("two"), "stderr is not in the log"

    def failing():
        out = s.run_jobs([spec("bad", "echo boom; exit 3"), spec("good", "echo fine")])
        assert out["success"] is False, "success despite a failed job"
        assert [j["rc"] for j in out["jobs"]] == [3, 0], "the exit codes were not kept"
        assert "boom" in s.log("bad") and "fine" in s.log("good"), "a job did not finish or log"

    def root_cwd():
        s.run_jobs([spec("where", "pwd")])
        assert s.log("where").strip() == str(s.backend.cfg.root), s.log("where")

    def cap():
        jobs = [spec(n, LOCK) for n in ("a", "b", "c")]  # a second concurrent job fails on mkdir
        assert s.run_jobs(jobs, jobs=1)["success"], "more than one job ran at once"

    def uncapped():
        jobs = [spec(n, BARRIER) for n in ("a", "b", "c")]  # passes only when all three overlap
        assert s.run_jobs(jobs)["success"], "jobs did not all run at once"

    def timeout():
        pid = s.backend.cfg.root / "child.pid"
        out = s.run_jobs([spec("slow", "sleep 600 & echo $! > child.pid; wait")], timeout=1)
        job = out["jobs"][0]
        assert out["success"] is False and job["rc"] != 0, "a job past its timeout passed"
        assert "timed out" in s.log("slow"), "the log does not say the job timed out"
        child = int(pid.read_text())
        deadline = time.monotonic() + 5
        while alive(child) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not alive(child), "the job's child outlived its timeout (or no /proc or ps to tell)"

    def timeout_from_start():
        jobs = [spec("a", "sleep 0.7"), spec("b", "sleep 0.7")]
        assert s.run_jobs(jobs, timeout=1, jobs=1)["success"], "the timeout counted queue time"

    s.check("jobs pass and log", passing)
    s.check("failed job", failing)
    s.check("jobs run in the project root", root_cwd)
    s.check("job cap", cap)
    s.check("no cap runs every job at once", uncapped)
    s.check("timeout kills the job's children", timeout)
    s.check("timeout counts from job start", timeout_from_start)


def alive(pid: int) -> bool:
    """Whether `pid` still runs: a zombie does not. True when no process list can tell, so that a
    runner never passes on that."""
    table = check_runner.processes()
    return not table or (pid in table and not table[pid].state.startswith(("Z", "X")))


def run(spec_value: str, cfg: config.Config | None = None) -> list[tuple[str, bool, str]]:
    cfg = cfg or config.Config(Path.cwd(), config.DEFAULTS)
    if spec_value == check_runner.BUNDLED:
        spec_value = str(
            check_runner.EXECUTABLE
        )  # the in-process runner is checked as an executable
    name, path = adapter.locate(cfg, "check", spec_value)
    root = Path(tempfile.mkdtemp(prefix="ravdo-conformance-")).resolve()
    try:
        data = config.merge(config.DEFAULTS, {"project": {"name": "conformance", "prefix": "CF"}})
        found = adapter.Adapter(
            config.Config(root, data), "check", name, path, required=("capabilities", "run")
        )
        suite = Suite(found)
        adapter_conformance.first(suite)
        checks(suite)
        adapter_conformance.last(suite)
        return suite.results
    finally:
        shutil.rmtree(root, ignore_errors=True)


def report(results: list[tuple[str, bool, str]]) -> int:
    for name, ok, detail in results:
        print(
            f"{'ok      ' if ok else 'FAILED  '}{name}"
            + (f": {detail}" if detail and not ok else "")
        )
    failed = sum(not ok for _, ok, _ in results)
    print(f"check runner conformance: {len(results) - failed} of {len(results)} passed")
    return 1 if failed else 0


def main(cfg: config.Config, args: list[str]) -> int:
    value = args[0] if args else cfg.get("check", "runner") or check_runner.BUNDLED
    try:
        return report(run(value, cfg))
    except adapter.AdapterError as err:
        print(f"ravdo: {err}", file=sys.stderr)
        return 1
