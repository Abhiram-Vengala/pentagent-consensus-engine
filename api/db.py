"""sqlite3 helpers. One connection per request or background task, never shared."""
from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

SCHEMA = Path(__file__).with_name("schema.sql")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@contextmanager
def connect(path: Path) -> Iterator[sqlite3.Connection]:
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:  # commits, or rolls back on error
            yield con
    finally:
        con.close()


def init(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript(SCHEMA.read_text(encoding="utf-8"))


def fail_stale_runs(path: Path) -> int:
    with connect(path) as con:
        cur = con.execute(
            "UPDATE runs SET status='FAILED', error='server restarted', finished_at=? "
            "WHERE status IN ('QUEUED','RUNNING')", (now(),))
        return cur.rowcount


def rows(con: sqlite3.Connection, sql: str, args: tuple = ()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def row(con: sqlite3.Connection, sql: str, args: tuple = ()) -> dict | None:
    found = con.execute(sql, args).fetchone()
    return dict(found) if found else None
