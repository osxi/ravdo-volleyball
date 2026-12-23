"""The bundled sqlite board backend (RV-47): the board in one SQLite database, stdlib only.

It proves the backend interface fits a real database; docs/process/bring-your-own-board.md shows
how to adapt the same design to Postgres or another one. The database is `board/board.sqlite3`
under the root, in normalized tables (tasks plus ordered labels, dependencies and criteria).

- Schema: `PRAGMA user_version` is the schema version, MIGRATIONS[n] the statements that take a
  database from version n to n + 1. Opening a database applies the missing steps in one write
  transaction; a version newer than this code is refused.
- `create` runs the roadmap id check, the next number and the insert in one `BEGIN IMMEDIATE`
  transaction, so the database is the lock (a UNIQUE roadmap column backs it up).
- Reads on a board that does not exist yet answer empty and create nothing.
- `export <dir>` writes the board in the flat-files layout under `<dir>` with that backend's own
  writer, so `[board] backend = "flat-files"` can read it; `import <dir>` loads such a layout
  into an empty sqlite board, ids kept.
"""

import contextlib
import sqlite3
from pathlib import Path

from . import taskshape
from .board_sdk import Board, Failure, need
from .flat_files import STARTER_MILESTONES, FlatFiles, new_task

DB = Path("board") / "board.sqlite3"
BUSY_SECONDS = 30
CHILDREN = {  # table -> (value columns, task key)
    "labels": (("label",), "labels"),
    "dependencies": (("dependency",), "dependencies"),
    "criteria": (("text", "done"), "criteria"),
}
MIGRATIONS = [
    (  # 0 -> 1: the normalized board
        """CREATE TABLE tasks (
            number INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            roadmap TEXT UNIQUE,
            status TEXT NOT NULL CHECK (status IN ('To Do', 'In Progress', 'Done')),
            lane TEXT,
            milestone TEXT,
            priority TEXT,
            size TEXT,
            body TEXT NOT NULL DEFAULT '',
            archived INTEGER NOT NULL DEFAULT 0,
            draft INTEGER NOT NULL DEFAULT 0
        )""",
        *(
            f"""CREATE TABLE {table} (
                task INTEGER NOT NULL REFERENCES tasks (number) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                {", ".join(f"{c} {'INTEGER' if c == 'done' else 'TEXT'} NOT NULL" for c in cols)},
                PRIMARY KEY (task, position)
            )"""
            for table, (cols, _) in CHILDREN.items()
        ),
        """CREATE TABLE milestones (
            position INTEGER PRIMARY KEY,
            id TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL
        )""",
    ),
]
SCALARS = ("id", "title", "status", "lane", "milestone", "priority", "size", "body")


class SqliteBoard(Board):
    name = "sqlite"

    @property
    def path(self) -> Path:
        return self.root / DB

    @contextlib.contextmanager
    def transaction(self, write: bool = False):
        """A connection inside one transaction (IMMEDIATE for writes), or None when a read
        finds no database."""
        if not write and not self.path.is_file():
            yield None
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=BUSY_SECONDS, isolation_level=None)
        try:
            db.execute("PRAGMA foreign_keys = ON")
            migrate(db)
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield db
            except BaseException:
                db.execute("ROLLBACK")
                raise
            db.execute("COMMIT")
        finally:
            db.close()

    def call(self, verb: str, args: list[str], payload: dict) -> dict:
        try:
            if verb in ("export", "import"):
                target = need(args, 1, f"{verb} <dir>")[0]
                return self.export(target) if verb == "export" else self.load(target)
            return super().call(verb, args, payload)
        except sqlite3.Error as err:
            raise Failure(f"{DB.as_posix()}: {err}", "unavailable") from None

    def verbs(self) -> list[str]:
        return [*super().verbs(), "export", "import"]

    def list_tasks(self, drafts: bool = False) -> list[dict]:
        with self.transaction() as db:
            return read_tasks(db) if db else []

    def get_task(self, task_id: str) -> dict:
        with self.transaction() as db:
            found = read_tasks(db, task_id) if db else []
        if not found:
            raise Failure(f"no task {task_id}", "not-found")
        return found[0]

    def create_task(self, payload: dict) -> dict:
        task = new_task(payload)
        roadmap = taskshape.roadmap_id(task["title"])
        with self.transaction(write=True) as db:
            owners = [r[0] for r in db.execute("SELECT id FROM tasks WHERE roadmap = ?", [roadmap])]
            if owners:
                raise Failure(
                    f"roadmap id {roadmap} is already used by {', '.join(owners)}", "conflict"
                )
            number = db.execute("SELECT coalesce(max(number), 0) + 1 FROM tasks").fetchone()[0]
            task["id"] = f"{self.config['project']['prefix'].upper()}-{number}"
            insert(db, number, task)
        return task

    def update_status(self, task_id: str, status: str) -> dict:
        if status not in taskshape.STATUSES:
            raise Failure(f"unknown status {status!r}", "invalid-input")
        with self.transaction(write=True) as db:
            done = db.execute(
                "UPDATE tasks SET status = ? WHERE upper(id) = upper(?)", [status, task_id]
            )
            if not done.rowcount:
                raise Failure(f"no task {task_id}", "not-found")
        return self.get_task(task_id)

    def milestones(self) -> list[dict]:
        with self.transaction() as db:
            if not db:
                return []
            rows = db.execute("SELECT id, title FROM milestones ORDER BY position")
            return [{"id": i, "title": t} for i, t in rows]

    def validate(self) -> list[str]:
        return [p for task in self.list_tasks() for p in taskshape.problems(task)]

    def init(self, name: str, prefix: str) -> list[str]:
        """The database with the starter milestones; an existing board is kept."""
        if self.path.exists():
            return []
        with self.transaction(write=True) as db:
            db.executemany(
                "INSERT INTO milestones (id, title) VALUES (?, ?)",
                [(m["id"], m["title"]) for m in STARTER_MILESTONES],
            )
        return [DB.as_posix()]

    def export(self, target: str) -> dict:
        """The board in the flat-files layout under `target` (relative to the root)."""
        flat = FlatFiles()
        flat.root = self.root / target
        if any(flat.tasks_dir.glob("*.json")):
            raise Failure(f"{target}/{flat.tasks_dir.relative_to(flat.root)} already holds tasks")
        tasks = self.list_tasks()
        for task in tasks:
            flat.write(flat.tasks_dir / f"{task['id']}.json", task)
        flat.write(flat.milestones_file, self.milestones())
        return {"exported": len(tasks), "path": Path(target).as_posix()}

    def load(self, source: str) -> dict:
        """`import <dir>`: a flat-files board under `source` into this empty board, ids kept."""
        flat = FlatFiles()
        flat.root = self.root / source
        tasks, problems = flat.load()
        if problems:
            raise Failure(f"{source}: {'; '.join(problems)}", "invalid-input")
        with self.transaction(write=True) as db:
            if db.execute("SELECT count(*) FROM tasks").fetchone()[0]:
                raise Failure(f"{DB.as_posix()} already holds tasks", "conflict")
            for task in tasks:
                insert(db, taskshape.number(task["id"]), task)
            db.execute("DELETE FROM milestones")
            db.executemany(
                "INSERT INTO milestones (id, title) VALUES (?, ?)",
                [(m["id"], m["title"]) for m in flat.milestones()],
            )
        return {"imported": len(tasks), "path": Path(source).as_posix()}


def insert(db: sqlite3.Connection, number: int, task: dict) -> None:
    """One normalized task as a tasks row and its ordered child rows."""
    roadmap = taskshape.roadmap_id(task["title"])
    columns = ("number", "roadmap", *SCALARS, "archived", "draft")
    values = [number, roadmap, *(task[k] for k in SCALARS), task["archived"], task["draft"]]
    marks = ", ".join("?" * len(columns))
    db.execute(f"INSERT INTO tasks ({', '.join(columns)}) VALUES ({marks})", values)
    for table, (cols, key) in CHILDREN.items():
        rows = [
            (number, i, *([v["text"], v["done"]] if table == "criteria" else [v]))
            for i, v in enumerate(task[key])
        ]
        db.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * (2 + len(cols)))})", rows)


def migrate(db: sqlite3.Connection) -> None:
    """Bring the schema to len(MIGRATIONS); refuse a database from newer code."""
    if version(db) == len(MIGRATIONS):
        return
    db.execute("BEGIN IMMEDIATE")  # another process may be migrating: re-read under the lock
    try:
        current = version(db)
        if current > len(MIGRATIONS):
            raise Failure(
                f"{DB.as_posix()} has schema version {current}; this ravdo knows up to "
                f"{len(MIGRATIONS)} (upgrade ravdo)",
                "unavailable",
            )
        for step in MIGRATIONS[current:]:
            for statement in step:  # one execute each: executescript would commit early
                db.execute(statement)
        db.execute(f"PRAGMA user_version = {len(MIGRATIONS)}")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def version(db: sqlite3.Connection) -> int:
    return db.execute("PRAGMA user_version").fetchone()[0]


def read_tasks(db: sqlite3.Connection, task_id: str | None = None) -> list[dict]:
    """Tasks in the normalized shape, by number; only `task_id` (any case) when given."""
    where, params = ("WHERE upper(id) = upper(?)", [task_id]) if task_id else ("", [])
    rows = db.execute(
        f"SELECT number, {', '.join(SCALARS)}, archived, draft FROM tasks {where} ORDER BY number",
        params,
    ).fetchall()
    tasks = {}
    for number, *scalars, archived, draft in rows:
        task = dict.fromkeys(taskshape.FIELDS)
        task.update(zip(SCALARS, scalars, strict=True))
        task.update(archived=bool(archived), draft=bool(draft), labels=[], dependencies=[])
        task["criteria"] = []
        tasks[number] = task
    for table, (cols, key) in CHILDREN.items():
        for number, *values in db.execute(
            f"SELECT task, {', '.join(cols)} FROM {table} ORDER BY task, position"
        ):
            if number in tasks:
                value = {"text": values[0], "done": bool(values[1])} if len(cols) > 1 else values[0]
                tasks[number][key].append(value)
    return list(tasks.values())
