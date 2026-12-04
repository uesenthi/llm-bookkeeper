"""SQLite storage layer for llm-bookkeeper.

All database access goes through the Store class. The schema is applied
idempotently on connect, and the database runs in WAL mode.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Self

logger = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    path TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    extension TEXT,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT UNIQUE,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS file_tags (
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (file_id, tag)
);

CREATE TABLE IF NOT EXISTS file_metadata (
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (file_id, key)
);

CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE VIRTUAL TABLE IF NOT EXISTS file_fts USING fts5(
    content,
    content='chunks',
    content_rowid='id'
);

CREATE TRIGGER IF NOT EXISTS chunks_after_insert
AFTER INSERT ON chunks
BEGIN
    INSERT INTO file_fts (rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_after_update
AFTER UPDATE ON chunks
BEGIN
    DELETE FROM file_fts WHERE rowid = old.id;
    INSERT INTO file_fts (rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS chunks_after_delete
AFTER DELETE ON chunks
BEGIN
    DELETE FROM file_fts WHERE rowid = old.id;
END;

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class Store:
    """Wraps all SQLite access for the file index.

    The schema is migrated idempotently when the store is created. Every
    write method commits in a single transaction; failures roll back.
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self.migrate()

    def migrate(self) -> None:
        """Apply the schema; safe to run multiple times."""
        self._conn.executescript(SCHEMA)
        self._conn.commit()
        logger.info("Database migrated: %s", self.db_path)

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            with self._conn:
                yield self._conn
        except Exception:
            logger.warning("Transaction rolled back", exc_info=True)
            raise

    # -- files ---------------------------------------------------------

    def add_file(
        self,
        path: str,
        name: str,
        *,
        extension: str | None = None,
        size_bytes: int = 0,
        sha256: str | None = None,
        status: str = "pending",
    ) -> int:
        """Insert a file row and return its id."""
        with self._transaction():
            row = self._conn.execute(
                """
                INSERT INTO files (path, name, extension, size_bytes, sha256, status)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (path, name, extension, size_bytes, sha256, status),
            )
        return int(row.lastrowid)

    def get_file(self, file_id: int) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM files WHERE id = ?", (file_id,)
        ).fetchone()

    def find_file_by_sha256(self, sha256: str) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM files WHERE sha256 = ?", (sha256,)
        ).fetchone()

    def update_file_status(self, file_id: int, status: str) -> None:
        with self._transaction():
            self._conn.execute(
                "UPDATE files SET status = ?, updated_at = datetime('now') WHERE id = ?",
                (status, file_id),
            )

    def list_files(self, status: str | None = None) -> list[sqlite3.Row]:
        if status is None:
            rows = self._conn.execute("SELECT * FROM files ORDER BY id").fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM files WHERE status = ? ORDER BY id", (status,)
            ).fetchall()
        return rows

    # -- groups --------------------------------------------------------

    def add_group(self, name: str) -> int:
        """Insert a group and return its id."""
        with self._transaction():
            row = self._conn.execute(
                "INSERT INTO groups (name) VALUES (?)", (name,)
            )
        return int(row.lastrowid)

    def get_group(self, group_id: int) -> sqlite3.Row | None:
        return self._conn.execute(
            "SELECT * FROM groups WHERE id = ?", (group_id,)
        ).fetchone()

    def list_groups(self) -> list[sqlite3.Row]:
        return self._conn.execute("SELECT * FROM groups ORDER BY id").fetchall()

    # -- file tags -----------------------------------------------------

    def add_file_tag(self, file_id: int, tag: str) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT OR IGNORE INTO file_tags (file_id, tag) VALUES (?, ?)",
                (file_id, tag),
            )

    def remove_file_tag(self, file_id: int, tag: str) -> None:
        with self._transaction():
            self._conn.execute(
                "DELETE FROM file_tags WHERE file_id = ? AND tag = ?",
                (file_id, tag),
            )

    def list_file_tags(self, file_id: int) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM file_tags WHERE file_id = ? ORDER BY tag", (file_id,)
        ).fetchall()

    # -- file metadata -------------------------------------------------

    def set_file_metadata(self, file_id: int, key: str, value: str) -> None:
        with self._transaction():
            self._conn.execute(
                """
                INSERT INTO file_metadata (file_id, key, value)
                VALUES (?, ?, ?)
                ON CONFLICT (file_id, key) DO UPDATE SET value = excluded.value
                """,
                (file_id, key, value),
            )

    def get_file_metadata(self, file_id: int) -> dict[str, str]:
        rows = self._conn.execute(
            "SELECT key, value FROM file_metadata WHERE file_id = ?", (file_id,)
        ).fetchall()
        return {row["key"]: row["value"] for row in rows}

    # -- chunks & full-text search --------------------------------------

    def add_chunk(
        self,
        file_id: int,
        sequence: int,
        content: str,
        token_count: int = 0,
    ) -> int:
        """Insert a chunk (and its FTS5 entry) and return its id."""
        with self._transaction():
            row = self._conn.execute(
                """
                INSERT INTO chunks (file_id, sequence, content, token_count)
                VALUES (?, ?, ?, ?)
                """,
                (file_id, sequence, content, token_count),
            )
        return int(row.lastrowid)

    def list_chunks(self, file_id: int) -> list[sqlite3.Row]:
        return self._conn.execute(
            "SELECT * FROM chunks WHERE file_id = ? ORDER BY sequence", (file_id,)
        ).fetchall()

    def delete_chunks(self, file_id: int) -> None:
        with self._transaction():
            self._conn.execute(
                "DELETE FROM chunks WHERE file_id = ?", (file_id,)
            )

    def search(self, query: str) -> list[sqlite3.Row]:
        """Full-text search over chunks; invalid FTS queries return []."""
        try:
            rows = self._conn.execute(
                """
                SELECT c.id, c.file_id, c.sequence, c.content, c.token_count
                FROM chunks c
                WHERE c.id IN (SELECT rowid FROM file_fts WHERE file_fts MATCH ?)
                ORDER BY c.file_id, c.sequence
                """,
                (query,),
            ).fetchall()
        except sqlite3.Error as exc:
            logger.warning("FTS search failed for query %r: %s", query, exc)
            return []
        return rows

    # -- events ---------------------------------------------------------

    def add_event(
        self, file_id: int, event_type: str, detail: str | None = None
    ) -> None:
        with self._transaction():
            self._conn.execute(
                "INSERT INTO events (file_id, event_type, detail) VALUES (?, ?, ?)",
                (file_id, event_type, detail),
            )

    def list_events(
        self, file_id: int | None = None, event_type: str | None = None
    ) -> list[sqlite3.Row]:
        conditions: list[str] = []
        params: list[Any] = []
        if file_id is not None:
            conditions.append("file_id = ?")
            params.append(file_id)
        if event_type is not None:
            conditions.append("event_type = ?")
            params.append(event_type)
        sql = "SELECT * FROM events"
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY id"
        return self._conn.execute(sql, params).fetchall()

    # -- lifecycle ------------------------------------------------------

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            logger.info("Closed database: %s", self.db_path)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
