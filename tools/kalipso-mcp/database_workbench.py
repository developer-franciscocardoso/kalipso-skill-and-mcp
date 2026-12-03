"""Transactional local SQLite work with preview rollback and pre-edit backup."""
from pathlib import Path
import sqlite3
import time
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class Statement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sql: str = Field(min_length=1, max_length=30000)
    parameters: list[str | int | float | None] = Field(default_factory=list)


DENIED = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_PRAGMA,
          sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT,
          sqlite3.SQLITE_CREATE_VTABLE, sqlite3.SQLITE_DROP_VTABLE}


def authorize(action, first, second, database, trigger):
    if action in DENIED:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION:
        forbidden = {"load_extension", "readfile", "writefile"}
        if (second or "").lower() in forbidden:
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def results(cursor: sqlite3.Cursor) -> dict:
    if not cursor.description:
        return {"affected_rows": cursor.rowcount}
    rows = cursor.fetchmany(101)
    if len(rows) > 100:
        raise ValueError("Query exceeds 100 rows; add a LIMIT")
    data = [[v.hex() if isinstance(v, bytes) else v for v in row]
            for row in rows]
    if len(str(data)) > 100000:
        raise ValueError("Query result exceeds 100000 characters")
    return {"columns": [c[0] for c in cursor.description], "rows": data,
            "blob_encoding": "hex"}


def execute(path: Path, statements: list[Statement], backup_dir: Path,
            mode: Literal["preview", "apply"] = "preview") -> dict:
    if not 1 <= len(statements) <= 50 or mode not in {"preview", "apply"}:
        raise ValueError("Use preview/apply and 1 to 50 statements")
    connection = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True,
                                 timeout=2)
    try:
        return transaction(connection, path, statements, backup_dir, mode)
    finally:
        connection.close()


def transaction(connection, path, statements, backup_dir, mode) -> dict:
    connection.execute("PRAGMA trusted_schema=OFF")
    connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 100000)
    connection.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 30000)
    deadline = time.monotonic() + 5
    connection.set_progress_handler(lambda: int(time.monotonic() > deadline),
                                    1000)
    connection.execute("BEGIN IMMEDIATE")
    backup = None
    try:
        if mode == "apply":
            backup = snapshot(path, backup_dir)
        connection.set_authorizer(authorize)
        output = [results(connection.execute(s.sql, s.parameters))
                  for s in statements]
        connection.set_authorizer(None)
        if mode == "apply":
            connection.commit()
        else:
            connection.rollback()
        return {"mode": mode, "committed": mode == "apply",
                "results": output, "backup": backup}
    except Exception:
        connection.set_authorizer(None)
        connection.rollback()
        raise


def snapshot(path: Path, backup_dir: Path) -> str:
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / ("database-" + uuid.uuid4().hex + ".db")
    source = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=2)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
    finally:
        destination.close()
        source.close()
    return str(target)
