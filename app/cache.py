from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class TTLCache:
    """Small SQLite-backed cache shared by all workers of one process tree."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA busy_timeout=5000")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS cache ("
            " key TEXT PRIMARY KEY,"
            " value TEXT NOT NULL,"
            " expires REAL NOT NULL)"
        )
        self._db.commit()

    def get(self, key: str) -> Any | None:
        row = self._db.execute(
            "SELECT value, expires FROM cache WHERE key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        value, expires = row
        if expires < time.time():
            self.delete(key)
            return None
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            self.delete(key)
            return None

    def set(self, key: str, value: Any, ttl: int) -> None:
        payload = json.dumps(value, separators=(",", ":"))
        with self._lock:
            self._db.execute(
                "INSERT INTO cache(key, value, expires) VALUES(?, ?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value, expires = excluded.expires",
                (key, payload, time.time() + max(ttl, 1)),
            )
            self._db.commit()

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM cache")
            self._db.commit()

    def delete(self, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM cache WHERE key = ?", (key,))
            self._db.commit()

    def delete_profile(self, username: str) -> int:
        target = username.casefold()
        with self._lock:
            rows = self._db.execute(
                "SELECT key, value FROM cache WHERE key LIKE 'profile:%'"
            ).fetchall()
            keys = []
            for key, value in rows:
                try:
                    profile = json.loads(value)
                except json.JSONDecodeError:
                    continue
                if not isinstance(profile, dict):
                    continue
                names = (
                    profile.get("username"),
                    profile.get("requested_username"),
                )
                if any(
                    isinstance(name, str) and name.casefold() == target
                    for name in names
                ):
                    keys.append(key)
            if not keys:
                return 0
            self._db.executemany("DELETE FROM cache WHERE key = ?", [(key,) for key in keys])
            self._db.commit()
            return len(keys)

    def purge(self) -> int:
        with self._lock:
            cur = self._db.execute("DELETE FROM cache WHERE expires < ?", (time.time(),))
            self._db.commit()
            return cur.rowcount

    def close(self) -> None:
        self._db.close()
