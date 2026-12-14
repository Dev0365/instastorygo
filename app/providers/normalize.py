from __future__ import annotations

from datetime import datetime
from typing import Any
from urllib.parse import urlparse

from .base import Media


def epoch(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(datetime.fromisoformat(value).timestamp())
    except ValueError:
        return None


def is_http_url(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def safe_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def parse_media_node(node: dict[str, Any]) -> list[Media]:
    """Convert one Graph media node into one post, retaining carousel children.

    Nodes without a usable media URL are skipped rather than filled in.
    """
    if not isinstance(node, dict):
        return []

    media_type = str(node.get("media_type") or "").upper()
    permalink = node.get("permalink") if is_http_url(node.get("permalink")) else ""
    caption = safe_text(node.get("caption")) or ""
    timestamp = epoch(node.get("timestamp"))
    parent_id = str(node.get("id") or "")
    likes = safe_int(node.get("like_count"))
    comments = safe_int(node.get("comments_count"))
    product_type = safe_text(node.get("media_product_type"))

    if media_type == "CAROUSEL_ALBUM":
        children = (node.get("children") or {}).get("data") or []
        slides: list[Media] = []
        for child in children:
            if not isinstance(child, dict):
                continue
            url = child.get("media_url") or child.get("thumbnail_url")
            if not is_http_url(url):
                continue
            child_id = str(child.get("id") or parent_id)
            child_kind = "video" if str(child.get("media_type") or "").upper() == "VIDEO" else "image"
            slides.append(
                Media(
                    id=child_id,
                    kind=child_kind,
                    url=url,
                    thumbnail=child.get("thumbnail_url") or url,
                    timestamp=timestamp,
                    permalink=permalink,
                    caption=caption,
                    download_name=f"instagram-{child_id}.{'mp4' if child_kind == 'video' else 'jpg'}",
                )
            )
        if slides:
            return [
                Media(
                    id=parent_id,
                    kind="carousel",
                    url=slides[0].url,
                    thumbnail=slides[0].thumbnail,
                    timestamp=timestamp,
                    permalink=permalink,
                    caption=caption,
                    download_name=f"instagram-{parent_id}",
                    children=slides,
                    likes=likes,
                    comments=comments,
                    product_type=product_type,
                )
            ]

    url = node.get("media_url") or node.get("thumbnail_url")
    if not is_http_url(url):
        return []

    kind = "video" if media_type == "VIDEO" else "image"
    return [
        Media(
            id=parent_id,
            kind=kind,
            url=url,
            thumbnail=node.get("thumbnail_url") or url,
            timestamp=timestamp,
            permalink=permalink,
            caption=caption,
            download_name=f"instagram-{parent_id}.{'mp4' if kind == 'video' else 'jpg'}",
            likes=likes,
            comments=comments,
            product_type=product_type,
        )
    ]


def collect_media(container: Any) -> list[Media]:
    if isinstance(container, dict):
        nodes = container.get("data") or []
    elif isinstance(container, list):
        nodes = container
    else:
        return []
    items: list[Media] = []
    for node in nodes:
        items.extend(parse_media_node(node))
    return items
