from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path


class TokenStore:
    """Single-account Instagram Login token store.

    Tokens are secrets: the database file is created with 0600 permissions and
    values are never rendered to templates or API responses.
    """

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._path = path
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute(
            """
            CREATE TABLE IF NOT EXISTS instagram_login (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                access_token TEXT NOT NULL,
                user_id TEXT,
                username TEXT,
                obtained_at INTEGER NOT NULL,
                expires_at INTEGER
            )
            """
        )
        self._db.commit()
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def save(
        self,
        access_token: str,
        user_id: str | None,
        username: str | None,
        expires_in: int | None,
    ) -> None:
        now = int(time.time())
        expires_at = now + expires_in if expires_in else None
        self._db.execute(
            """
            INSERT INTO instagram_login
                (id, access_token, user_id, username, obtained_at, expires_at)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                access_token = excluded.access_token,
                user_id = excluded.user_id,
                username = excluded.username,
                obtained_at = excluded.obtained_at,
                expires_at = excluded.expires_at
            """,
            (access_token, user_id, username, now, expires_at),
        )
        self._db.commit()

    def get(self) -> dict | None:
        row = self._db.execute(
            "SELECT access_token, user_id, username, obtained_at, expires_at "
            "FROM instagram_login WHERE id = 1"
        ).fetchone()
        if not row:
            return None
        return {
            "access_token": row[0],
            "user_id": row[1],
            "username": row[2],
            "obtained_at": row[3],
            "expires_at": row[4],
        }

    def clear(self) -> None:
        self._db.execute("DELETE FROM instagram_login")
        self._db.commit()

    def close(self) -> None:
        self._db.close()
