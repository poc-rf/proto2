"""Local, transactional storage for workspace records and idempotent commands."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


from backend.errors import WorkspaceError


class Records:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def get(self, kind: str, key: str) -> dict | None:
        row = self.db.execute("SELECT body FROM records WHERE kind=? AND key=?", (kind, key)).fetchone()
        return json.loads(row[0]) if row else None

    def require(self, kind: str, key: str) -> dict:
        record = self.get(kind, key)
        if record is None:
            raise WorkspaceError(404, "not_found", "기록을 찾을 수 없습니다.")
        return record

    def put(self, kind: str, key: str, record: dict) -> None:
        self.db.execute(
            "INSERT INTO records VALUES (?, ?, ?) ON CONFLICT(kind, key) DO UPDATE SET body=excluded.body",
            (kind, key, json.dumps(record, ensure_ascii=False)),
        )

    def list(self, kind: str) -> list[dict]:
        rows = self.db.execute("SELECT body FROM records WHERE kind=? ORDER BY rowid DESC", (kind,))
        return [json.loads(body) for (body,) in rows]

    def replay(self, scope: str, command: dict) -> dict | None:
        record = self.get(scope, command["request_id"])
        if record is None:
            return None
        if record["command"] != command:
            raise WorkspaceError(409, "request_conflict", "같은 요청 ID에 다른 내용을 보낼 수 없습니다.")
        return record

    def remember(self, scope: str, command: dict, **result) -> None:
        self.put(scope, command["request_id"], {"command": command, **result})


class Store:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def transaction(self, write: bool = False) -> Iterator[Records]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, isolation_level=None)
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS records (kind TEXT NOT NULL, key TEXT NOT NULL,"
                " body TEXT NOT NULL, PRIMARY KEY(kind, key))"
            )
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield Records(db)
            db.commit()
        finally:
            db.close()
