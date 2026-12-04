import json
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path


class QueueFull(Exception):
    pass


class Library:
    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(exist_ok=True, parents=True)
        self.database = directory / "library.sqlite3"
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS songs (
                id TEXT PRIMARY KEY, created REAL NOT NULL, state TEXT NOT NULL,
                details TEXT NOT NULL)""")

    def connect(self):
        db = sqlite3.connect(self.database, timeout=10)
        db.row_factory = sqlite3.Row
        return db

    @staticmethod
    def unpack(row):
        if row:
            return dict(
                json.loads(row["details"]),
                id=row["id"],
                created=row["created"],
                state=row["state"],
            )

    def create(self, spec):
        key = uuid.uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute(
                "SELECT COUNT(*) FROM songs WHERE state IN ('queued','planning','rendering','verifying')"
            ).fetchone()[0]
            if count >= 12:
                raise QueueFull
            db.execute(
                "INSERT INTO songs VALUES(?,?,?,?)",
                (key, time.time(), "queued", json.dumps(spec)),
            )
        return self.get(key)

    def get(self, key):
        with closing(self.connect()) as db:
            return self.unpack(
                db.execute("SELECT * FROM songs WHERE id=?", (key,)).fetchone()
            )

    def recent(self, offset=0):
        with closing(self.connect()) as db:
            return [
                self.unpack(row)
                for row in db.execute(
                    "SELECT * FROM songs ORDER BY created DESC LIMIT 25 OFFSET ?",
                    (offset,),
                )
            ]

    def next_job(self):
        with closing(self.connect()) as db:
            return self.unpack(
                db.execute("""SELECT * FROM songs WHERE state IN
                ('queued','planning','rendering','verifying') ORDER BY created LIMIT 1""").fetchone()
            )

    def update(self, key, state, **fields):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            details = json.loads(
                db.execute("SELECT details FROM songs WHERE id=?", (key,)).fetchone()[0]
            )
            details.update(fields)
            db.execute(
                "UPDATE songs SET state=?, details=? WHERE id=?",
                (state, json.dumps(details), key),
            )
