from __future__ import annotations

from typing import Any

MISSING_AUDIENCE = (
    "Instagram did not return audience demographics for this account. Meta exposes them only for "
    "professional accounts above its thresholds, so nothing is shown rather than estimated."
)
MISSING_REACH = (
    "Per-post reach and impressions were not returned for these posts, so ranking uses likes "
    "and comments only. Meta omits per-post insights for media types and accounts it does not "
    "report on."
)


def _engagement(item: dict[str, Any]) -> int:
    return int(item.get("likes") or 0) + int(item.get("comments") or 0)


def audience_report(evidence: Any, owner_type: str, owner_id: int) -> dict[str, Any]:
    groups = evidence.audience(owner_type, owner_id)
    if not groups:
        return {"available": False, "groups": {}, "note": MISSING_AUDIENCE}
    summary: dict[str, Any] = {}
    for group, buckets in groups.items():
        total = sum(buckets.values())
        top = sorted(buckets.items(), key=lambda kv: kv[1], reverse=True)[:5]
        summary[group] = {
            "buckets": buckets,
            "total": total,
            "top": [{"bucket": name, "count": count,
                     "share": round(count / total * 100, 1) if total else None}
                    for name, count in top],
        }
    return {"available": True, "groups": summary, "note": ""}


def content_report(evidence: Any, owner_type: str, owner_id: int,
                   limit: int = 50) -> dict[str, Any]:
    media = evidence.media(owner_type, owner_id, limit)
    if not media:
        return {"available": False, "note": "No media is stored yet.", "best": [], "weakest": [],
                "by_type": {}, "trend": None}
    for item in media:
        item["reach"] = evidence.media_metric(owner_type, owner_id, str(item["media_id"]))
        item["impressions"] = evidence.media_metric(owner_type, owner_id,
                                                    str(item["media_id"]), "impressions")
    ranked = sorted(media, key=_engagement, reverse=True)
    by_type: dict[str, dict[str, Any]] = {}
    for item in media:
        kind = item.get("media_type") or "UNKNOWN"
        bucket = by_type.setdefault(kind, {"count": 0, "likes": 0, "comments": 0})
        bucket["count"] += 1
        bucket["likes"] += int(item.get("likes") or 0)
        bucket["comments"] += int(item.get("comments") or 0)
    for bucket in by_type.values():
        bucket["avg_engagement"] = round(
            (bucket["likes"] + bucket["comments"]) / bucket["count"], 1)

    ordered = sorted(media, key=lambda m: int(m.get("posted_at") or 0), reverse=True)
    trend = None
    if len(ordered) >= 6:
        recent = sum(_engagement(m) for m in ordered[:3]) / 3
        older = sum(_engagement(m) for m in ordered[3:6]) / 3
        trend = {"recent_avg": round(recent, 1), "older_avg": round(older, 1),
                 "delta": round(recent - older, 1),
                 "note": "Comparison of the three newest and three previous stored posts."}
    has_reach = any(item.get("reach") is not None for item in media)
    return {
        "available": True,
        "note": "" if has_reach else MISSING_REACH,
        "reach_available": has_reach,
        "best": ranked[:3],
        "weakest": ranked[-3:] if len(ranked) > 3 else [],
        "by_type": by_type,
        "trend": trend,
    }


def recommendations(evidence: Any, owner_type: str, owner_id: int) -> list[dict[str, str]]:
    """Evidence-backed suggestions only; each one names the data behind it."""
    out: list[dict[str, str]] = []
    report = content_report(evidence, owner_type, owner_id)
    if report["available"]:
        by_type = report["by_type"]
        if len(by_type) > 1:
            best_type = max(by_type.items(), key=lambda kv: kv[1]["avg_engagement"])
            out.append({
                "advice": f"{best_type[0]} content averages "
                          f"{best_type[1]['avg_engagement']} likes and comments per post, "
                          "the highest of your stored formats.",
                "evidence": f"{best_type[1]['count']} stored {best_type[0]} posts",
            })
        trend = report.get("trend")
        if trend and trend["delta"] < 0:
            out.append({
                "advice": "Your three newest posts engaged less than the three before them.",
                "evidence": f"{trend['recent_avg']} vs {trend['older_avg']} average interactions",
            })
    growth = evidence.change(owner_type, owner_id, "followers", 30)
    if growth and growth.get("percent") is not None:
        out.append({
            "advice": f"Followers changed {growth['percent']:+.1f}% over 30 days.",
            "evidence": f"{growth['samples']} snapshots, source {growth['source_label']}",
        })
    if not out:
        out.append({"advice": "Not enough stored data for a recommendation yet.",
                    "evidence": "no media or two-point follower series"})
    return out
