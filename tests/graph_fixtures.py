from __future__ import annotations

import copy
import re
from typing import Any

import httpx

from app.providers.graph import GraphProvider

PROFILE_PAYLOAD: dict[str, Any] = {
    "business_discovery": {
        "username": "acme",
        "name": "Acme Studio",
        "biography": "Independent design studio.",
        "website": "https://acme.example/",
        "profile_picture_url": "https://scontent.cdninstagram.com/avatar.jpg",
        "followers_count": 12345,
        "follows_count": 321,
        "media_count": 42,
        "media": {
            "data": [
                {
                    "id": "m1",
                    "media_type": "IMAGE",
                    "like_count": 24,
                    "comments_count": 3,
                    "media_url": "https://scontent.cdninstagram.com/m1.jpg",
                    "thumbnail_url": "https://scontent.cdninstagram.com/m1t.jpg",
                    "permalink": "https://www.instagram.com/p/m1/",
                    "timestamp": "2026-12-01T10:00:00+0000",
                    "caption": "First post",
                },
                {
                    "id": "m2",
                    "media_type": "VIDEO",
                    "media_product_type": "REELS",
                    "like_count": 15,
                    "comments_count": 2,
                    "media_url": "https://scontent.cdninstagram.com/m2.mp4",
                    "thumbnail_url": "https://scontent.cdninstagram.com/m2.jpg",
                    "permalink": "https://www.instagram.com/p/m2/",
                    "timestamp": "2026-12-02T10:00:00+0000",
                    "caption": "",
                },
                {"id": "m3", "media_type": "IMAGE"},
                {
                    "id": "m4",
                    "media_type": "CAROUSEL_ALBUM",
                    "permalink": "https://www.instagram.com/p/m4/",
                    "timestamp": "2026-12-03T10:00:00+0000",
                    "caption": "Album",
                    "like_count": 99,
                    "comments_count": 8,
                    "children": {
                        "data": [
                            {
                                "id": "m4a",
                                "media_type": "IMAGE",
                                "media_url": "https://scontent.cdninstagram.com/m4a.jpg",
                            },
                            {
                                "id": "m4b",
                                "media_type": "VIDEO",
                                "media_url": "https://scontent.cdninstagram.com/m4b.mp4",
                                "thumbnail_url": "https://scontent.cdninstagram.com/m4b.jpg",
                            },
                        ]
                    },
                },
            ]
        },
    }
}


def make_provider(handler, token: str = "test-token", business_id: str = "17841400000000000"):
    return GraphProvider(
        access_token=token,
        business_account_id=business_id,
        version="v21.0",
        base_url="https://graph.test",
        timeout=5.0,
        transport=httpx.MockTransport(handler),
    )


def target_from(request: httpx.Request) -> str:
    fields = request.url.params.get("fields", "")
    match = re.search(r"business_discovery\.username\(([^)]+)\)", fields)
    return match.group(1) if match else ""


def success(username: str) -> httpx.Response:
    payload = copy.deepcopy(PROFILE_PAYLOAD)
    payload["business_discovery"]["username"] = username
    return httpx.Response(200, json=payload)


def graph_error(status: int, message: str, code: int) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": message, "code": code}})


def default_handler(request: httpx.Request) -> httpx.Response:
    target = target_from(request)
    if target == "ghost":
        return graph_error(400, "(#803) Some of the aliases you requested do not exist", 803)
    if target == "secret":
        return graph_error(400, "Application does not have permission for this action", 10)
    if target == "personal":
        return graph_error(400, "Unsupported request - not a business account", 100)
    if target == "missinguser":
        return httpx.Response(200, json={"business_discovery": {}})
    if target == "renamed":
        return success("acme")
    if target == "minimal":
        return httpx.Response(200, json={"business_discovery": {"username": "minimal"}})
    if target == "broken":
        return httpx.Response(500, text="upstream exploded")
    return success(target)
