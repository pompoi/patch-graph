"""One SQLite file: the change sets, the log, and the current graph.

`change_set`, `change` and `log` are append-only, and the database refuses
anything else. `object` is the current graph, which can be rebuilt from them.
`item` and `load` hold what was last loaded from outside. The log does not cover them.
"""

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass

from .catalogue import Catalogue, Item
from .graph import Graph, Object
from .records import Change, ChangeSet

LAYOUT = 5  # raised whenever the tables change

TABLES = """
CREATE TABLE IF NOT EXISTS change_set (
  id TEXT PRIMARY KEY, "by" TEXT NOT NULL, via TEXT NOT NULL, at TEXT NOT NULL,
  reason TEXT NOT NULL, schema TEXT NOT NULL, seen INTEGER
);
CREATE TABLE IF NOT EXISTS change (
  change_set TEXT NOT NULL REFERENCES change_set (id), place INTEGER NOT NULL,
  id TEXT NOT NULL, op TEXT NOT NULL, kind TEXT, "from" TEXT, "to" TEXT, base INTEGER,
  "set" TEXT NOT NULL, expect TEXT NOT NULL,
  PRIMARY KEY (change_set, place)
);
CREATE TABLE IF NOT EXISTS log (
  seq INTEGER PRIMARY KEY, event TEXT NOT NULL CHECK (event IN ('proposed', 'applied', 'rejected')),
  change_set TEXT NOT NULL REFERENCES change_set (id), "by" TEXT NOT NULL, "for" TEXT NOT NULL,
  at TEXT NOT NULL, reason TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_proposal ON log (change_set) WHERE event = 'proposed';
CREATE UNIQUE INDEX IF NOT EXISTS one_outcome ON log (change_set) WHERE event <> 'proposed';
CREATE TABLE IF NOT EXISTS object (
  id TEXT PRIMARY KEY, kind TEXT NOT NULL, "from" TEXT, "to" TEXT, version INTEGER NOT NULL,
  retired INTEGER NOT NULL, fields TEXT NOT NULL, author TEXT NOT NULL, editors TEXT NOT NULL,
  content_seq INTEGER NOT NULL, status_seq INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS load (place TEXT NOT NULL, seq INTEGER NOT NULL, at TEXT NOT NULL, PRIMARY KEY (place, seq));
CREATE TABLE IF NOT EXISTS item (
  place TEXT NOT NULL, id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, fields TEXT NOT NULL,
  added INTEGER NOT NULL, gone INTEGER, changed INTEGER NOT NULL, owner TEXT
);
"""

APPEND_ONLY = """
CREATE TRIGGER IF NOT EXISTS {table}_no_{action} BEFORE {action} ON {table}
BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;
"""


@dataclass(frozen=True)
class Entry:
    seq: int
    event: str
    change_set: str
    by: str
    for_: tuple[str, ...]  # owners whose yes came from someone speaking for them
    at: str
    reason: str | None


class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.db.execute("PRAGMA foreign_keys = ON")
        with self.write():
            [made_by] = self.db.execute("PRAGMA user_version").fetchone()
            if made_by != LAYOUT and self.db.execute("SELECT 1 FROM sqlite_master").fetchone():
                raise sqlite3.DatabaseError("it was made by an earlier version of the prototype; start a new file")
            self.db.execute(f"PRAGMA user_version = {LAYOUT}")
            for statement in TABLES.split(";\n"):
                if statement.strip():
                    self.db.execute(statement)
            for table in ("change_set", "change", "log"):
                for action in ("update", "delete"):
                    self.db.execute(APPEND_ONLY.format(table=table, action=action))

    @contextmanager
    def _transaction(self, begin):
        self.db.execute(begin)
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("ROLLBACK")
            raise

    def write(self):
        """Everything inside happens or nothing does, and one writer at a time."""
        return self._transaction("BEGIN IMMEDIATE")

    def read(self):
        """Everything inside sees the same moment."""
        return self._transaction("BEGIN")

    # history

    def next_change_set_id(self):
        [count] = self.db.execute("SELECT COUNT(*) FROM change_set").fetchone()
        return f"cs:{count + 1}"

    def add(self, cs):
        self.db.execute(
            "INSERT INTO change_set VALUES (?, ?, ?, ?, ?, ?, ?)",
            (cs.id, cs.by, cs.via, cs.at, cs.reason, cs.schema, cs.seen),
        )
        self.db.executemany(
            "INSERT INTO change VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (cs.id, place, c.id, c.op, c.kind, c.from_, c.to, c.base, _json(c.set), _json(c.expect))
                for place, c in enumerate(cs.changes)
            ],
        )

    def log(self, event, change_set, by, at, reason=None, for_=()):
        return self.db.execute(
            'INSERT INTO log (event, change_set, "by", "for", at, reason) VALUES (?, ?, ?, ?, ?, ?)',
            (event, change_set, by, _json(sorted(for_)), at, reason),
        ).lastrowid

    def change_set(self, id):
        row = self.db.execute("SELECT * FROM change_set WHERE id = ?", (id,)).fetchone()
        if row is None:
            return None
        changes = self.db.execute(
            'SELECT id, op, kind, "from", "to", base, "set", expect FROM change WHERE change_set = ? ORDER BY place',
            (id,),
        )
        return ChangeSet(*row, changes=tuple(Change(*c[:6], json.loads(c[6]), json.loads(c[7])) for c in changes))

    def last_seq(self):
        [seq] = self.db.execute("SELECT COALESCE(MAX(seq), 0) FROM log").fetchone()
        return seq

    def entries(self, change_set=None):
        where, args = ("WHERE change_set = ?", (change_set,)) if change_set else ("", ())
        return [_entry(row) for row in self.db.execute(f"SELECT * FROM log {where} ORDER BY seq", args)]

    def entries_about(self, id):
        """Log entries for every change set with a change to an object or to a link that starts from it."""
        rows = self.db.execute(
            """SELECT * FROM log WHERE change_set IN (
                 SELECT change_set FROM change WHERE id = :id OR "from" = :id
                 OR id IN (SELECT id FROM change WHERE "from" = :id)
               ) ORDER BY seq""",
            {"id": id},
        )
        return [_entry(row) for row in rows]

    def pending(self):
        rows = self.db.execute(
            """SELECT change_set FROM log GROUP BY change_set
               HAVING COUNT(*) = 1 AND MAX(event) = 'proposed' ORDER BY MIN(seq)"""
        ).fetchall()
        return [self.change_set(id) for [id] in rows]

    # current graph

    def load(self):
        objects = {}
        for row in self.db.execute("SELECT * FROM object"):
            id, kind, from_, to, version, retired, fields, author, editors, content, status = row
            objects[id] = Object(
                *(id, kind, from_, to, version, bool(retired), json.loads(fields)),
                *(author, frozenset(json.loads(editors)), content, status),
            )
        return Graph(objects, self.catalogue("the vault"), self.catalogue("the config"))

    def save(self, graph, ids):
        for o in map(graph.get, sorted(ids)):
            self.db.execute(
                "INSERT OR REPLACE INTO object VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (o.id, o.kind, o.from_, o.to, o.version, o.retired)
                + (_json(o.fields), o.author, _json(sorted(o.editors)), o.content_seq, o.status_seq),
            )

    def catalogue(self, place):
        [loads] = self.db.execute("SELECT COUNT(*) FROM load WHERE place = ?", (place,)).fetchone()
        items = {}
        for row in self.db.execute("SELECT * FROM item WHERE place = ?", (place,)):
            _, id, kind, name, fields, *kept = row
            items[id] = Item(id, kind, name, json.loads(fields), *kept)
        return Catalogue(place, items, loads)

    def save_catalogue(self, catalogue, at):
        self.db.execute("INSERT INTO load VALUES (?, ?, ?)", (catalogue.place, catalogue.loads, at))
        self.db.executemany(
            "INSERT OR REPLACE INTO item VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (catalogue.place, i.id, i.kind, i.name, _json(i.fields), i.added, i.gone, i.changed, i.owner)
                for i in catalogue.items.values()
            ],
        )

    def forget(self, ids):
        self.db.executemany("DELETE FROM object WHERE id = ?", [(id,) for id in ids])


def _entry(row):
    seq, event, change_set, by, for_, at, reason = row
    return Entry(seq, event, change_set, by, tuple(json.loads(for_)), at, reason)


def _json(value):
    return json.dumps(value, sort_keys=True, allow_nan=False)
