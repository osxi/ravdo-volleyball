"""`ravdo framework pin|commit`: switch a project between a pinned and a committed framework, in one
commit (ADR-0011). The workflow stays where it is.

The framework's files stay on disk both ways, and `pin.json` appearing or going is one step, so
`.ravdo/ravdo` starts whenever this is killed. An error or a signal is undone at once, as in
`workflow external`. After a SIGKILL a marker in the git directory is left: `check`, `doctor`,
`upgrade` and `workflow` name it, the same command finishes the switch and the other one undoes it.
"""

import contextlib
import json
import os
import sys
from pathlib import Path

from . import adapter, config, install, lock, modules, pinned, worker_state, workflow

Refused = install.Refused
USAGE = "usage: ravdo framework pin | commit"


@contextlib.contextmanager
def switching(root: Path, to: str, added: dict[str, str], setting: bool):
    """A journal for one switch, and the marker a kill leaves: `added` are the framework files it
    adds, with their digests, and `setting` says that it sets this clone's source."""
    path = pinned.switch_marker(root)
    with workflow.undone_on_failure() as journal:
        journal.add(str(path), path.unlink, True)  # undone last
        noted = json.dumps({"to": to, "added": added, "setting": setting}) + "\n"
        workflow.put(path, ("file", noted.encode("utf-8"), 0o644))
        os.environ[pinned.SWITCHING] = "1"
        try:
            yield journal
        finally:
            del os.environ[pinned.SWITCHING]
        path.unlink()


# --- after a kill ---


def restore_index(root: Path) -> None:
    install.git(root, "reset", "-q", "--", pinned.FOLDER)


def undo(root: Path, noted: dict) -> None:
    """Put back what a switch changed before its commit. No framework file is written over: one
    that was edited since is refused, or left as it is where git tracks it."""
    if noted["to"] == "commit":
        pinned.refuse_edits(root)
        restore_index(root)
        install.git(root, "checkout", "-q", "HEAD", "--", pinned.IGNORE, pinned.PIN)
        return
    (root / pinned.PIN).unlink(missing_ok=True)  # first: from here on it runs as committed
    found = pinned.entry.entries(root / pinned.FOLDER)
    for rel, what in noted["added"].items():
        if found.get(rel) == what:
            (root / pinned.FOLDER / rel).unlink()
    if noted["setting"]:
        key = pinned.entry.SOURCE_KEY
        install.git(root, "config", "--local", "--unset-all", key, check=False)
    restore_index(root)
    for rel in (pinned.STAMP, pinned.LOCK, pinned.IGNORE):
        (root / rel).unlink(missing_ok=True)


def clear_unpacked(root: Path, remove) -> None:
    """After `framework commit`: remove what only an unpacked framework has. The stamp goes last,
    since it says which files are ravdo's own."""
    for rel in (*pinned.strays(root)[0], pinned.LOCK, pinned.STAMP):
        remove(root / rel)


def settle(root: Path, wanted: str) -> bool:
    """Deal with a switch that was killed; whether `wanted` is done with that."""
    noted = pinned.stopped_switch(root)
    if noted is None:
        return False
    to = noted["to"]
    if (pinned.PIN in pinned.committed_pin(root)) == (to == "pin"):
        restore_index(root)
        if to == "commit":
            clear_unpacked(root, lambda path: path.unlink(missing_ok=True))
        pinned.switch_marker(root).unlink()
        print(f"ravdo: finished `framework {to}`, which was stopped after its commit")
        return wanted == to
    undo(root, noted)
    pinned.switch_marker(root).unlink()
    then = "starting again" if wanted == to else "nothing was committed"
    print(f"ravdo: undid `framework {to}`, which was stopped before its commit; {then}")
    return wanted != to


# --- the two switches ---


def pin(cfg: config.Config) -> None:
    root = cfg.root
    if pinned.is_pinned(root):
        raise Refused(f"this project already pins ravdo {pinned.title(root)}")
    workflow.check_quiet(cfg)
    made = pinned.plan_installed(root)
    if made is None:
        raise Refused(f"{pinned.FOLDER} is a link, not a framework of this project")
    tracked = workflow.listing(root, paths=[pinned.FOLDER])
    left = pinned.strays(root)[0]  # replaced, so they count as added
    added = {
        rel: what
        for rel, what in pinned.entry.entries(made.tree).items()
        if (path := f"{pinned.FOLDER}/{rel}") in left
        or (path not in tracked and not os.path.lexists(root / path))
    }
    with switching(root, "pin", added, bool(made.setting)) as journal:
        gone = workflow.put_pin(journal, root, made)
        message = f"Pin ravdo v{made.pin['version']} instead of committing it"
        workflow.commit(journal, root, list(pinned.TRACKED), message, gone)
    print(
        f"ravdo: pinned {pinned.title(root)}: {len(gone)} files left git and stay on disk, and git "
        f"tracks {len(pinned.TRACKED)} in .ravdo/. Git history keeps the old copies.\n"
        "next: push. The first ravdo command in another clone or in CI fetches this version, so a "
        "script runs one before it uses a path in .ravdo/. Back: `.ravdo/ravdo framework commit`"
    )
    if made.note:
        print(f"ravdo: {made.note}")


def recorded_locks(root: Path) -> list[bytes]:
    """The lock on disk, which `framework pin` and `upgrade` leave there, and the last one git had:
    another clone of a pinned project has only that."""
    out = []
    with contextlib.suppress(OSError):
        out.append((root / lock.PATH).read_bytes())
    last = ("log", "-1", "--format=%H", "--diff-filter=D", "--", lock.PATH)
    if gone := workflow.answer(root, *last):
        old = install.git(root, "show", f"{gone}^:{lock.PATH}", check=False)
        if not old.returncode:
            out.append(old.stdout.encode("utf-8"))
    return out


def lock_bytes(root: Path, agents: list[str]) -> bytes:
    """The lock.json for the unpacked files. A recorded one of this version and these files is used
    as it is, so that pin and commit give back the same tree. One of another version only names the
    source: its commit is not this version's."""
    pin = pinned.read(root)
    version, source, commit = pin["version"], "", pin.get("commit", "")
    known = []
    for data in recorded_locks(root):
        with contextlib.suppress(ValueError, KeyError, TypeError):
            old = json.loads(data)
            known.append((old["version"] == version, old["files"], old, data))
    known.sort(key=lambda item: not item[0])  # this version's first
    if known:
        same, _, old, _ = known[0]
        source = str(old.get("source", ""))
        commit = str(old.get("source_commit", "")) if same else commit
    source = source or lock.clean_origin(pinned.source(root))
    text = pinned.lock_text(root, version, source, commit, agents)
    files = json.loads(text)["files"]
    exact = [data for same, listed, _, data in known if same and listed == files]
    return exact[0] if exact else text.encode("utf-8")


def commit(cfg: config.Config) -> None:
    root = cfg.root
    if not pinned.is_pinned(root):
        raise Refused("this project already commits the framework")
    workflow.check_quiet(cfg)
    pinned.ready(root)  # exactly the release, or refused; needs no source when it is unpacked
    data = lock_bytes(root, cfg.get("project", "agents"))
    files = sorted(json.loads(data)["files"])
    title = pinned.title(root)
    with switching(root, "commit", {}, False) as journal:
        journal.put(root / lock.PATH, ("file", data, 0o644))
        for rel in (pinned.PIN, pinned.IGNORE):
            journal.put(root / rel, None)
        paths = [*files, lock.PATH, pinned.PIN, pinned.IGNORE]
        message = f"Commit ravdo {title.split()[0]} into this repository"
        workflow.commit(journal, root, paths, message)
        clear_unpacked(root, lambda path: journal.put(path, None))
    print(
        f"ravdo: committed the {len(files)} files of ravdo {title} and {lock.PATH}.\n"
        "next: push. A clone needs no source any more. Back: `.ravdo/ravdo framework pin`"
    )


def main(cfg: config.Config, args: list[str]) -> int:
    if args not in (["pin"], ["commit"]):
        print(USAGE, file=sys.stderr)
        return 2
    modules.load_all()  # the switch changes the .ravdo/ this runs from
    try:
        workflow.preflight(cfg)
        if cfg.linked:
            raise Refused(
                "this is for a project with one repository, and this one has a separate workflow "
                "repository; run `.ravdo/ravdo workflow internal` first"
            )
        if not settle(cfg.root, args[0]):
            (pin if args == ["pin"] else commit)(cfg)
    except (Refused, adapter.AdapterError, worker_state.Refused, OSError, ValueError) as err:
        print(f"ravdo: framework: {err}", file=sys.stderr)
        return 1
    except install.Terminated as err:
        return 128 + err.signum
    return 0


# --- the guard in `check` ---


def guarded(root: Path) -> bool:
    """Whether `check` has a `framework` step: with a pin, or while a switch is half done."""
    return pinned.is_pinned(root) or bool(pinned.stopped_text(root))


def guard(cfg: config.Config) -> int:
    """The `framework` step of `check`, for a project that keeps its workflow in place."""
    stopped = pinned.stopped_text(cfg.root)
    try:
        problems = [stopped] if stopped else workflow.pin_problems(cfg.root, known=())
    except Refused as err:
        problems = [str(err)]
    for problem in problems:
        print(f"framework: {problem}")
    print(f"framework: {len(problems)} problem(s)" if problems else "framework: clean")
    return int(bool(problems))
