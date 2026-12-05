"""A thin, crash-safe SQLite wrapper shared by the journal, trace store and proposal store.

Design choices (see ``docs/adr/0003-sqlite-journal.md``):

* WAL journal mode, so readers never block the writer and a crash cannot
  corrupt committed data.
* ``synchronous=FULL`` by default: every commit is fsynced, so a committed
  journal entry survives power loss, not only process death. ``durability="normal"``
  (``synchronous=NORMAL``) is still safe against process crashes and kills but
  may lose the last commits on power loss or OS crash; Ratchet uses it only for
  throwaway eval journals, never for the default production journal.
* Explicit ``BEGIN IMMEDIATE`` transactions: the write lock is taken up front, so
  two processes resuming the same run cannot interleave half-written steps.
* One connection per :class:`Database` object, guarded by a lock, so it is safe
  to share between threads in one process.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Literal

_MIGRATIONS: dict[str, str] = {}


def register_schema(name: str, ddl: str) -> None:
    """Register DDL to run (idempotently) whenever a :class:`Database` opens.

    Each module that owns tables registers its ``CREATE TABLE IF NOT EXISTS``
    statements here, so a fresh database is always fully initialised.
    """
    _MIGRATIONS[name] = ddl


class Database:
    """A SQLite database file with safe defaults.

    Args:
        path: Database file. Parent directories are created. ``":memory:"``
            gives a private in-memory database (useful for tests and simulators).
        durability: ``"full"`` (fsync every commit; default) or ``"normal"``.

    """

    def __init__(self, path: Path | str, durability: Literal["full", "normal"] = "full") -> None:
        if durability not in ("full", "normal"):
            raise ValueError(f"durability must be 'full' or 'normal', not {durability!r}")
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, isolation_level=None, check_same_thread=False, timeout=30.0)
        self._conn.row_factory = sqlite3.Row
        self._depth = 0
        with self._lock:
            if self.path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=FULL" if durability == "full" else "PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA busy_timeout=30000")
            for ddl in _MIGRATIONS.values():
                self._conn.executescript(ddl)

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection]:
        """Run the block inside one ``BEGIN IMMEDIATE`` transaction (re-entrant)."""
        with self._lock:
            if self._depth > 0:
                self._depth += 1
                try:
                    yield self._conn
                finally:
                    self._depth -= 1
                return
            self._conn.execute("BEGIN IMMEDIATE")
            self._depth = 1
            try:
                yield self._conn
            except BaseException:
                self._depth = 0
                self._conn.execute("ROLLBACK")
                raise
            self._depth = 0
            self._conn.execute("COMMIT")

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        """Run a read query and return all rows."""
        with self._lock:
            return list(self._conn.execute(sql, params).fetchall())

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        """Run a read query and return the first row, or ``None``."""
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        """Run one write statement in its own transaction."""
        with self.transaction() as conn:
            conn.execute(sql, params)

    def close(self) -> None:
        """Close the connection."""
        with self._lock:
            self._conn.close()

    def __enter__(self) -> Database:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
