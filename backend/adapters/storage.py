"""Local, transactional storage for workspace records and idempotent commands."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from fcntl import LOCK_EX, flock
from hashlib import sha256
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

    def delete_conversation(self, cid: str) -> None:
        comparisons = self.db.execute(
            "SELECT key FROM records WHERE kind='comparison' AND json_extract(body, '$.conversation_id')=?",
            (cid,),
        ).fetchall()
        for comparison_id, in comparisons:
            self.db.execute("DELETE FROM records WHERE kind='comparison' AND key=?", (comparison_id,))
            self.db.executemany(
                "DELETE FROM records WHERE kind=?",
                [(f"comparison:{comparison_id}:{action}",) for action in ("candidate", "confirmation", "evaluation")],
            )
        self.db.execute("DELETE FROM records WHERE kind=?", (f"message:{cid}",))
        self.db.execute("DELETE FROM records WHERE kind='conversation' AND key=?", (cid,))
        # Keep the create request marker so a delayed retry cannot recreate the conversation.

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
    def message_execution(self, cid: str, request_id: str) -> Iterator[None]:
        # Bound the number of lock files while making concurrent requests for the same ID share a receipt.
        stripe = sha256(f"{cid}\0{request_id}".encode()).hexdigest()[:3]
        root = self.path.with_suffix(self.path.suffix + ".locks")
        root.mkdir(parents=True, exist_ok=True)
        with (root / stripe).open("a") as lock:
            flock(lock, LOCK_EX)
            yield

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
