"""Tiny SQLite helper (WAL, one process-wide connection per path, serialized by a lock).
Swap for PostgreSQL by replacing `get_db()` – all SQL in the app is portable ANSI-style."""
from __future__ import annotations

import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from config.settings import settings

_lock = threading.RLock()
_conns: dict[str, 'DB'] = {}


class Result:
    """Fully materialised result so no cursor is ever shared between threads."""

    def __init__(self, rows, rowcount, lastrowid):
        self._rows, self.rowcount, self.lastrowid, self._i = rows, rowcount, lastrowid, 0

    def fetchone(self):
        if self._i < len(self._rows):
            self._i += 1
            return self._rows[self._i - 1]
        return None

    def fetchall(self):
        r, self._i = self._rows[self._i:], len(self._rows)
        return r

    def __iter__(self):
        return iter(self.fetchall())


class DB:
    """Thread-safe facade over one sqlite3 connection (every statement serialised by the process-wide RLock)."""

    def __init__(self, conn: sqlite3.Connection):
        self._c = conn

    def execute(self, sql: str, params=()):
        with _lock:
            cur = self._c.execute(sql, params)
            rows = cur.fetchall() if cur.description else []
            return Result(rows, cur.rowcount, cur.lastrowid)

    def executescript(self, sql: str):
        with _lock:
            self._c.executescript(sql)

    def close(self):
        self._c.close()


def get_db(path: str | None = None) -> DB:
    path = path or settings.db_path
    with _lock:
        c = _conns.get(path)
        if c is None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            raw = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
            raw.row_factory = sqlite3.Row
            raw.execute("PRAGMA journal_mode=WAL")
            raw.execute("PRAGMA busy_timeout=5000")
            c = _conns[path] = DB(raw)
        return c


_depth = 0


@contextmanager
def locked(path: str | None = None):
    """Serialised transaction (BEGIN IMMEDIATE ... COMMIT); re-entrant (nested use joins the outer transaction)."""
    global _depth
    c = get_db(path)
    with _lock:
        if _depth > 0:
            _depth += 1
            try:
                yield c
            finally:
                _depth -= 1
            return
        c.execute("BEGIN IMMEDIATE")
        _depth = 1
        try:
            yield c
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
        finally:
            _depth = 0


def reset_connections() -> None:
    with _lock:
        for c in _conns.values():
            try:
                c.close()
            except Exception:
                pass
        _conns.clear()
