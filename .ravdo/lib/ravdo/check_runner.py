"""The bundled check runner (ADR-0007 profile): shell jobs, bounded parallelism, logs, timeouts.

The host (check.py) runs the quick gates, picks each job's command and log path, then hands the
specs to a runner: this code in process, or any `ravdo-check-<name>` executable speaking the
`run` verb. A spec is {"name", "cmd", "log"}; `cmd` is a shell string run in the project root and
`log` a root-relative path the runner must write the job's combined output to.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import plugins


class Job:
    """A shell command run in the background with its output kept in a log file."""

    def __init__(self, root: Path, name: str, cmd: str, log: str):
        self.root, self.name, self.cmd, self.log = root, name, cmd, root / log
        self.proc = None
        self.started = 0.0
        self.rc = None
        self.secs = 0.0

    def start(self) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        self._out = open(self.log, "w", encoding="utf-8")  # noqa: SIM115
        self.started = time.monotonic()
        self.proc = subprocess.Popen(
            self.cmd,
            shell=True,
            cwd=self.root,
            stdout=self._out,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",  # so a timeout can kill the children too
        )

    def kill(self) -> None:
        try:
            if os.name == "posix":
                os.killpg(self.proc.pid, 9)
            else:
                self.proc.kill()
        except OSError:
            pass
        self.proc.wait()

    def close(self) -> None:
        self._out.close()


def wait_jobs(jobs: list[Job], timeout: int, limit: int | None = None, done=None) -> list[Job]:
    """Run the jobs, at most `limit` at once (all when None); `done(job)` fires as each ends.

    Returns the jobs that failed. The timeout counts from when a job starts, not from the queue.
    """
    failed: list[Job] = []
    queue = list(jobs)
    pending: list[Job] = []
    try:
        while pending or queue:
            while queue and (limit is None or len(pending) < limit):
                job = queue.pop(0)
                job.start()
                pending.append(job)
            for job in list(pending):
                rc = job.proc.poll()
                secs = time.monotonic() - job.started
                if rc is None and secs > timeout:
                    job.kill()
                    rc = -1
                    with open(job.log, "a", encoding="utf-8") as fh:
                        fh.write(f"\ntimed out after {timeout}s\n")
                if rc is None:
                    continue
                job.close()
                job.rc, job.secs = rc, secs
                pending.remove(job)
                if rc:
                    failed.append(job)
                if done:
                    done(job)
            time.sleep(0.1)
    except KeyboardInterrupt:  # jobs run in their own sessions: Ctrl-C does not reach them
        for job in pending:
            job.kill()
        raise
    return failed


def result(job: Job) -> dict:
    return {
        "name": job.name,
        "rc": job.rc,
        "secs": round(job.secs, 3),
        "log": str(job.log.relative_to(job.root)),
    }


def run(root: Path, payload: dict, done=None) -> dict:
    """The `run` verb: {"specs", "timeout", "jobs"?} -> {"success", "jobs": [result, ...]}.

    Result order follows the spec order; `rc` is the exit code, -1 for a timeout.
    """
    jobs = [Job(root, s["name"], s["cmd"], s["log"]) for s in payload["specs"]]
    failed = wait_jobs(jobs, payload["timeout"], payload.get("jobs"), done)
    return {"success": not failed, "jobs": [result(j) for j in jobs]}


def serve(argv: list[str] | None = None) -> None:
    """The entry point of the bundled `ravdo-check-shell`: one verb per call. Exits."""
    argv = sys.argv[1:] if argv is None else argv
    verb = argv[0] if argv else ""
    root = Path(os.environ["RAVDO_ROOT"])
    if verb == "capabilities":
        out, rc = {"protocol": 1, "name": "shell", "verbs": ["capabilities", "run"]}, 0
    elif verb == "run":
        out, rc = run(root, json.loads(sys.stdin.read() or "{}")), 0
    else:
        out, rc = {"error": f"unknown verb {verb!r}", "code": "unsupported-verb"}, 1
    print(json.dumps(out))
    sys.exit(rc)


BUNDLED = "shell"
EXECUTABLE = plugins.BUNDLED / f"ravdo-check-{BUNDLED}"
