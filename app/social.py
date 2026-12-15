from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import time
from pathlib import Path
from typing import Any

from .db import connect, ensure_column

SCHEMA = """
CREATE TABLE IF NOT EXISTS social_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_type TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    ig_user_id TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    account_type TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'CONNECTED',
    connected_at INTEGER NOT NULL,
    last_synced_at INTEGER,
    last_sync_status TEXT,
    last_sync_error TEXT,
    UNIQUE(owner_type, owner_id, ig_user_id)
);
CREATE TABLE IF NOT EXISTS oauth_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL,
    ciphertext TEXT NOT NULL,
    scopes TEXT NOT NULL DEFAULT '',
    expires_at INTEGER,
    revoked_at INTEGER
);
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    owner_type TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    created_at INTEGER NOT NULL
);
"""


class MissingEncryptionKey(RuntimeError):
    pass


def key_is_default() -> bool:
    return not (os.environ.get("TOKEN_ENCRYPTION_KEY", "").strip()
                or os.environ.get("META_APP_SECRET", "").strip())


def _key() -> bytes:
    raw = os.environ.get("TOKEN_ENCRYPTION_KEY", "").strip()
    if not raw:
        raw = os.environ.get("META_APP_SECRET", "").strip() or "instastorygo-development-key"
    return hashlib.sha256(raw.encode()).digest()


def encrypt(value: str) -> str:
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(_key())
    return Fernet(key).encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    from cryptography.fernet import Fernet, InvalidToken
    key = base64.urlsafe_b64encode(_key())
    try:
        return Fernet(key).decrypt(value.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("token could not be decrypted; encryption key changed") from exc


class SocialStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._db = connect(self.path)
        self._db.executescript(SCHEMA)
        self._db.commit()
        for column, ddl in (("last_synced_at", "INTEGER"), ("last_sync_status", "TEXT"),
                            ("last_sync_error", "TEXT")):
            ensure_column(self._db, "social_accounts", column, ddl)

    def start_state(self, owner_type: str, owner_id: int) -> str:
        state = secrets.token_urlsafe(24)
        self._db.execute(
            "INSERT INTO oauth_states(state, owner_type, owner_id, created_at) VALUES(?,?,?,?)",
            (state, owner_type, owner_id, int(time.time())))
        self._db.commit()
        return state

    def consume_state(self, state: str, max_age: int = 900) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
        if row is None:
            return None
        self._db.execute("DELETE FROM oauth_states WHERE state=?", (state,))
        self._db.commit()
        data = dict(row)
        if int(time.time()) - int(data["created_at"]) > max_age:
            return None
        return data

    def connect(self, owner_type: str, owner_id: int, ig_user_id: str, username: str,
                account_type: str, access_token: str, scopes: str = "",
                expires_at: int | None = None) -> dict[str, Any]:
        self._db.execute(
            "INSERT INTO social_accounts(owner_type, owner_id, ig_user_id, username,"
            " account_type, status, connected_at) VALUES(?,?,?,?,?, 'CONNECTED', ?)"
            " ON CONFLICT(owner_type, owner_id, ig_user_id) DO UPDATE SET"
            " username=excluded.username, account_type=excluded.account_type,"
            " status='CONNECTED', connected_at=excluded.connected_at",
            (owner_type, owner_id, ig_user_id, username, account_type, int(time.time())))
        self._db.commit()
        account = self.account(owner_type, owner_id)
        assert account is not None
        self._db.execute(
            "INSERT INTO oauth_tokens(account_id, ciphertext, scopes, expires_at)"
            " VALUES(?,?,?,?)",
            (account["id"], encrypt(access_token), scopes, expires_at))
        self._db.commit()
        return account

    def account(self, owner_type: str, owner_id: int) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT * FROM social_accounts WHERE owner_type=? AND owner_id=?"
            " ORDER BY id DESC LIMIT 1", (owner_type, owner_id)).fetchone()
        return dict(row) if row else None

    def account_by_id(self, account_id: int) -> dict[str, Any] | None:
        row = self._db.execute("SELECT * FROM social_accounts WHERE id=?",
                               (account_id,)).fetchone()
        return dict(row) if row else None

    def connected_accounts(self) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT * FROM social_accounts WHERE status='CONNECTED' ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def token(self, account_id: int, allow_expired: bool = False) -> str | None:
        row = self._db.execute(
            "SELECT ciphertext, expires_at FROM oauth_tokens"
            " WHERE account_id=? AND revoked_at IS NULL ORDER BY id DESC LIMIT 1",
            (account_id,)).fetchone()
        if row is None:
            return None
        if not allow_expired and row["expires_at"] and int(row["expires_at"]) <= int(time.time()):
            return None
        return decrypt(row["ciphertext"])

    def token_status(self, account_id: int) -> dict[str, Any]:
        row = self._db.execute(
            "SELECT expires_at, revoked_at FROM oauth_tokens"
            " WHERE account_id=? ORDER BY id DESC LIMIT 1", (account_id,)).fetchone()
        if row is None:
            return {"present": False, "expired": True, "expires_at": None}
        expires_at = row["expires_at"]
        return {
            "present": row["revoked_at"] is None,
            "revoked": row["revoked_at"] is not None,
            "expires_at": expires_at,
            "expired": bool(expires_at and int(expires_at) <= int(time.time())),
        }

    def replace_token(self, account_id: int, access_token: str,
                      expires_at: int | None) -> None:
        now = int(time.time())
        self._db.execute("UPDATE oauth_tokens SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",
                         (now, account_id))
        self._db.execute(
            "INSERT INTO oauth_tokens(account_id, ciphertext, scopes, expires_at) VALUES(?,?,?,?)",
            (account_id, encrypt(access_token), "", expires_at))
        self._db.commit()

    def mark_status(self, account_id: int, status: str) -> None:
        self._db.execute("UPDATE social_accounts SET status=? WHERE id=?", (status, account_id))
        self._db.commit()

    def mark_sync(self, account_id: int, status: str, error: str = "") -> None:
        self._db.execute(
            "UPDATE social_accounts SET last_synced_at=?, last_sync_status=?, last_sync_error=?"
            " WHERE id=?", (int(time.time()), status, error[:500], account_id))
        self._db.commit()

    def disconnect(self, owner_type: str, owner_id: int) -> bool:
        account = self.account(owner_type, owner_id)
        if account is None:
            return False
        now = int(time.time())
        self._db.execute("UPDATE social_accounts SET status='REVOKED' WHERE id=?", (account["id"],))
        self._db.execute("UPDATE oauth_tokens SET revoked_at=? WHERE account_id=?",
                         (now, account["id"]))
        self._db.commit()
        return True
