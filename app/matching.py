from __future__ import annotations

from typing import Any

# Weights sum to 100. This is a rule-based score, not a trained model.
WEIGHTS = {"niche": 20, "audience": 15, "engagement": 15, "reach": 15,
           "location": 10, "budget": 10, "history": 10, "evidence": 5}

METHOD = "rule_based_v2"


def _engagement(creator: dict[str, Any], evidence: Any) -> float | None:
    latest = evidence.latest("creator", creator["id"], "engagement_rate")
    if latest:
        return float(latest["value"])
    value = creator.get("engagement_rate")
    return float(value) if value else None


def _reach(creator: dict[str, Any], evidence: Any) -> float:
    latest = evidence.latest("creator", creator["id"], "followers")
    if latest:
        return float(latest["value"])
    return float(creator.get("followers") or 0)


def _audience_part(creator: dict[str, Any], brand: dict[str, Any], evidence: Any) -> tuple[int, str]:
    groups = evidence.audience("creator", creator["id"])
    place = (brand.get("location") or "").strip().lower()
    cities = {k.lower(): v for k, v in (groups.get("cities") or {}).items()}
    if not groups:
        return 0, "no verified audience data to compare"
    if place and cities:
        match = next((share for city, share in cities.items() if place in city or city in place), 0)
        if match:
            total = sum(cities.values()) or 1
            points = min(WEIGHTS["audience"], int(match / total * WEIGHTS["audience"] * 2))
            return points, f"{place} appears in verified audience cities"
        return 0, f"verified audience has no {place} presence recorded"
    return WEIGHTS["audience"] // 3, "audience data exists but no brand location to compare"


def _budget_part(creator: dict[str, Any], campaign: dict[str, Any] | None,
                 market: Any, history: list[dict[str, Any]]) -> tuple[int, str]:
    budget = (campaign or {}).get("budget_cents") or 0
    if not budget:
        return 0, "no campaign budget to compare"
    past = [h.get("amount_cents") or 0 for h in history if h.get("creator_id") == creator["id"]]
    past = [p for p in past if p]
    if not past:
        return 0, "no past payment record; budget fit unknown"
    typical = sorted(past)[len(past) // 2]
    if typical <= budget:
        return WEIGHTS["budget"], f"typical past fee {typical / 100:.0f} fits budget {budget / 100:.0f}"
    return 0, f"typical past fee {typical / 100:.0f} exceeds budget {budget / 100:.0f}"


def score_creator(creator: dict[str, Any], brand: dict[str, Any],
                  campaign: dict[str, Any] | None, evidence: Any,
                  history: list[dict[str, Any]] | None = None,
                  market: Any = None) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    history = history or []

    category = (campaign or {}).get("category") or brand.get("category") or ""
    niche_hit = bool(category) and creator["category"].lower() == category.lower()
    parts.append({"name": "niche", "points": WEIGHTS["niche"] if niche_hit else 0,
                  "max": WEIGHTS["niche"],
                  "reason": f"category {'matches' if niche_hit else 'does not match'} "
                            f"{category or 'unknown'}"})

    audience_points, audience_reason = _audience_part(creator, brand, evidence)
    parts.append({"name": "audience", "points": audience_points, "max": WEIGHTS["audience"],
                  "reason": audience_reason})

    er = _engagement(creator, evidence)
    if er is None:
        er_points, er_reason = 0, "engagement rate unknown"
    else:
        er_points = min(WEIGHTS["engagement"], int(er / 5 * WEIGHTS["engagement"]))
        er_reason = f"{er:.2f}% engagement"
    parts.append({"name": "engagement", "points": er_points, "max": WEIGHTS["engagement"],
                  "reason": er_reason})

    followers = _reach(creator, evidence)
    if followers <= 0:
        reach_points, reach_reason = 0, "follower count unknown"
    else:
        reach_points = min(WEIGHTS["reach"], int(min(followers, 100_000) / 100_000 * WEIGHTS["reach"]))
        reach_reason = f"{int(followers):,} followers"
    parts.append({"name": "reach", "points": reach_points, "max": WEIGHTS["reach"],
                  "reason": reach_reason})

    same_place = bool(brand.get("location") and creator.get("location")
                      and creator["location"].lower() == brand["location"].lower())
    parts.append({"name": "location", "points": WEIGHTS["location"] if same_place else 0,
                  "max": WEIGHTS["location"],
                  "reason": "same city" if same_place else "location differs or unknown"})

    budget_points, budget_reason = _budget_part(creator, campaign, market, history)
    parts.append({"name": "budget", "points": budget_points, "max": WEIGHTS["budget"],
                  "reason": budget_reason})

    completed = [h for h in history if h.get("creator_id") == creator["id"]
                 and h.get("status") in ("ACTIVE", "COMPLETED")]
    history_points = min(WEIGHTS["history"], len(completed) * 5)
    parts.append({"name": "history", "points": history_points, "max": WEIGHTS["history"],
                  "reason": f"{len(completed)} past collaborations" if completed
                            else "no past collaborations"})

    coverage = evidence.coverage("creator", creator["id"])
    verified = [m for m, info in coverage.items() if info["source_label"] == "API_VERIFIED"]
    if len(verified) >= 3:
        evidence_points, evidence_reason = WEIGHTS["evidence"], "API_VERIFIED metrics available"
    elif verified:
        evidence_points = 2
        evidence_reason = f"partly verified ({len(verified)} metrics)"
    else:
        evidence_points, evidence_reason = 0, "self-reported values only"
    parts.append({"name": "evidence", "points": evidence_points, "max": WEIGHTS["evidence"],
                  "reason": evidence_reason})

    total = sum(p["points"] for p in parts)
    maximum = sum(p["max"] for p in parts)
    return {
        "creator_id": creator["id"],
        "creator": creator,
        "score": round(total / maximum * 100),
        "parts": parts,
        "method": METHOD,
        "reasons": [p["reason"] for p in parts if p["points"] >= p["max"] // 2],
        "gaps": [p["reason"] for p in parts if p["points"] < p["max"] // 2],
        "confidence": "high" if len(verified) >= 3 else "medium" if verified else "low",
    }


def match_creators(market: Any, evidence: Any, brand: dict[str, Any],
                   campaign: dict[str, Any] | None = None, limit: int = 10) -> list[dict[str, Any]]:
    creators = market.search_creators(category=(campaign or {}).get("category", ""), sort="followers")
    if not creators:
        creators = market.search_creators(sort="followers")
    history = market.collaborations_for_brand(brand["id"])
    scored = [score_creator(c, brand, campaign, evidence, history, market) for c in creators]
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:limit]
