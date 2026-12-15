from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .db import connect, ensure_column

SCHEMA = """
CREATE TABLE IF NOT EXISTS metric_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_type TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    metric TEXT NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    source_label TEXT NOT NULL,
    captured_on INTEGER NOT NULL,
    ref TEXT NOT NULL DEFAULT '',
    verification TEXT NOT NULL DEFAULT 'unverified'
);
CREATE INDEX IF NOT EXISTS idx_metric_owner ON metric_snapshots(owner_type, owner_id, metric);
CREATE TABLE IF NOT EXISTS media_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_type TEXT NOT NULL,
    owner_id INTEGER NOT NULL,
    media_id TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL DEFAULT '',
    permalink TEXT NOT NULL DEFAULT '',
    posted_at INTEGER NOT NULL,
    likes INTEGER NOT NULL DEFAULT 0,
    comments INTEGER NOT NULL DEFAULT 0,
    captured_on INTEGER NOT NULL,
    UNIQUE(owner_type, owner_id, media_id)
);
"""

LABELS = ("API_VERIFIED", "RESEARCHER_VERIFIED", "CREATOR_REPORTED",
          "BRAND_REPORTED", "ESTIMATED", "UNKNOWN")

VERIFICATION = {"API_VERIFIED": "verified", "RESEARCHER_VERIFIED": "verified",
                "CREATOR_REPORTED": "self_reported", "BRAND_REPORTED": "self_reported",
                "ESTIMATED": "estimated", "UNKNOWN": "unverified"}

TRUST = {"API_VERIFIED": 3, "RESEARCHER_VERIFIED": 3, "CREATOR_REPORTED": 2,
         "BRAND_REPORTED": 2, "ESTIMATED": 1, "UNKNOWN": 0}


class EvidenceStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._db = connect(self.path)
        self._db.executescript(SCHEMA)
        self._db.commit()
        ensure_column(self._db, "metric_snapshots", "ref", "TEXT NOT NULL DEFAULT ''")
        ensure_column(self._db, "metric_snapshots", "verification",
                      "TEXT NOT NULL DEFAULT 'unverified'")

    def record(self, owner_type: str, owner_id: int, metric: str, value: float,
               source_label: str, captured_on: int | None = None, ref: str = "") -> None:
        if source_label not in LABELS:
            raise ValueError(f"unknown source label: {source_label}")
        self._db.execute(
            "INSERT INTO metric_snapshots(owner_type, owner_id, metric, value, source_label,"
            " captured_on, ref, verification) VALUES(?,?,?,?,?,?,?,?)",
            (owner_type, owner_id, metric, float(value), source_label,
             captured_on or int(time.time()), ref, VERIFICATION.get(source_label, "unverified")),
        )
        self._db.commit()

    def media_metric(self, owner_type: str, owner_id: int, media_id: str,
                     metric: str = "reach") -> float | None:
        row = self._db.execute(
            "SELECT value FROM metric_snapshots WHERE owner_type=? AND owner_id=?"
            " AND metric=? ORDER BY captured_on DESC, id DESC LIMIT 1",
            (owner_type, owner_id, f"media_{metric}:{media_id}")).fetchone()
        return float(row["value"]) if row else None

    def audience(self, owner_type: str, owner_id: int) -> dict[str, dict[str, float]]:
        """Return stored audience buckets, grouped. Empty when the API gave none."""
        rows = self._db.execute(
            "SELECT metric, value FROM metric_snapshots"
            " WHERE owner_type=? AND owner_id=? AND metric LIKE 'audience_%'"
            " ORDER BY captured_on", (owner_type, owner_id)).fetchall()
        groups: dict[str, dict[str, float]] = {}
        for row in rows:
            key = row["metric"][len("audience_"):]
            group, _, bucket = key.partition(":")
            groups.setdefault(group, {})[bucket] = float(row["value"])
        return groups

    def record_media(self, owner_type: str, owner_id: int, item: dict[str, Any],
                     captured_on: int | None = None) -> None:
        stamp = captured_on or int(time.time())
        posted = item.get("timestamp", "")
        try:
            from datetime import datetime
            posted_at = int(datetime.fromisoformat(posted.replace("Z", "+00:00")).timestamp())
        except Exception:
            posted_at = stamp
        self._db.execute(
            "INSERT INTO media_items(owner_type, owner_id, media_id, caption, media_type,"
            " permalink, posted_at, likes, comments, captured_on)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(owner_type, owner_id, media_id) DO UPDATE SET"
            " caption=excluded.caption, likes=excluded.likes, comments=excluded.comments,"
            " captured_on=excluded.captured_on",
            (owner_type, owner_id, str(item.get("id", "")), (item.get("caption") or "")[:500],
             item.get("media_product_type") or item.get("media_type") or "",
             item.get("permalink", ""), posted_at, int(item.get("like_count") or 0),
             int(item.get("comments_count") or 0), stamp),
        )
        self._db.commit()

    def latest(self, owner_type: str, owner_id: int, metric: str) -> dict[str, Any] | None:
        row = self._db.execute(
            "SELECT value, source_label, captured_on FROM metric_snapshots"
            " WHERE owner_type=? AND owner_id=? AND metric=? ORDER BY captured_on DESC, id DESC LIMIT 1",
            (owner_type, owner_id, metric),
        ).fetchone()
        return dict(row) if row else None

    def series(self, owner_type: str, owner_id: int, metric: str,
               days: int = 180) -> list[dict[str, Any]]:
        since = int(time.time()) - days * 86400
        rows = self._db.execute(
            "SELECT value, source_label, captured_on FROM metric_snapshots"
            " WHERE owner_type=? AND owner_id=? AND metric=? AND captured_on>=?"
            " ORDER BY captured_on",
            (owner_type, owner_id, metric, since),
        ).fetchall()
        return [dict(r) for r in rows]

    def change(self, owner_type: str, owner_id: int, metric: str,
               days: int = 30) -> dict[str, Any] | None:
        points = self.series(owner_type, owner_id, metric, days)
        if len(points) < 2:
            return None
        first, last = points[0], points[-1]
        delta = last["value"] - first["value"]
        pct = (delta / first["value"] * 100) if first["value"] else None
        return {"metric": metric, "from": first["value"], "to": last["value"],
                "delta": delta, "percent": pct, "samples": len(points),
                "source_label": last["source_label"],
                "from_at": first["captured_on"], "to_at": last["captured_on"]}

    def coverage(self, owner_type: str, owner_id: int) -> dict[str, dict[str, Any]]:
        rows = self._db.execute(
            "SELECT metric, COUNT(*) AS samples, MIN(captured_on) AS first_at,"
            " MAX(captured_on) AS last_at, MAX(source_label) AS source_label"
            " FROM metric_snapshots WHERE owner_type=? AND owner_id=? GROUP BY metric",
            (owner_type, owner_id),
        ).fetchall()
        return {r["metric"]: dict(r) for r in rows}

    def media(self, owner_type: str, owner_id: int, limit: int = 25) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT * FROM media_items WHERE owner_type=? AND owner_id=?"
            " ORDER BY posted_at DESC LIMIT ?", (owner_type, owner_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def best_media(self, owner_type: str, owner_id: int, limit: int = 5) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT * FROM media_items WHERE owner_type=? AND owner_id=?"
            " ORDER BY (likes + comments) DESC LIMIT ?", (owner_type, owner_id, limit),
        ).fetchall()
        return [dict(r) for r in rows]

    def label_for(self, value: Any, source: str) -> str:
        if value is None:
            return "UNKNOWN"
        return source
