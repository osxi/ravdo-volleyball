"""Concurrent `ravdo check` runs split the machine's CPUs (docs/process/checks.md).

While its test jobs run, each check holds a kernel lock (flock) on one member file in a directory
that every worktree of this user shares. The kernel drops the lock when the process ends in any
way, a reboot included, so there is no stale state to clean up: the files stay and count only
while they are locked. Never delete one: a new file would not carry the old one's lock.
"""

import contextlib
import itertools
import os
import stat
from collections.abc import Iterator
from pathlib import Path

try:
    import fcntl
except ImportError:  # not POSIX: nothing is shared
    fcntl = None

DIR_ENV = "RAVDO_CPU_DIR"  # another directory to meet in, or "off"


def cpus() -> int:
    """The CPUs this process may use."""
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def split(active: int, total: int) -> int:
    """One check's part of `total` CPUs among `active` checks, rounded up."""
    return max(1, -(-total // active))


def directory() -> Path:
    # Not TMPDIR: sandboxes and test runners change it, and every worktree must meet here.
    return Path(os.environ.get(DIR_ENV) or f"/tmp/ravdo-cpu-{os.getuid()}")


def lock(path: Path, wait: bool = False) -> int | None:
    """An open, locked descriptor of `path`; None when another one holds the lock."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BlockingIOError:
        os.close(fd)
        return None
    except BaseException:
        os.close(fd)
        raise
    return fd


def register(base: Path) -> tuple[int, int]:
    """(the descriptor that holds our share, how many checks hold one, us included)."""
    base.mkdir(mode=0o700, exist_ok=True)
    info = base.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
        raise OSError(f"{base} is not a directory of this user")
    gate = lock(base / "gate", wait=True)  # one check registers and counts at a time
    try:
        mine = next(fd for n in itertools.count() if (fd := lock(base / f"member-{n}")) is not None)
        active = 0
        for path in base.glob("member-*"):
            probe = lock(path)
            if probe is None:
                active += 1
            else:
                os.close(probe)
        return mine, active
    finally:
        os.close(gate)


@contextlib.contextmanager
def hold() -> Iterator[int]:
    """Count this check among the running ones until the block ends.

    Yields how many there are, itself included; 1 when nothing can be shared.
    """
    fd, active = None, 1
    if fcntl is not None and os.environ.get(DIR_ENV) != "off":
        try:
            fd, active = register(directory())
        except OSError as err:
            print(f"cpu share: off ({err})", flush=True)
    try:
        yield active
    finally:
        if fd is not None:
            os.close(fd)
