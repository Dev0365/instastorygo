from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass
class Media:
    id: str
    kind: str  # "image" | "video" | "carousel"
    url: str
    thumbnail: str
    timestamp: int | None = None
    permalink: str = ""
    caption: str = ""
    download_name: str = ""
    children: list[Media] = field(default_factory=list)
    likes: int | None = None
    comments: int | None = None
    product_type: str | None = None


@dataclass
class Highlight:
    id: str
    title: str
    cover: str
    items: list[Media] = field(default_factory=list)


@dataclass
class Profile:
    requested_username: str
    username: str
    full_name: str | None
    avatar: str | None
    biography: str | None
    website: str | None
    followers: int | None
    following: int | None
    posts_count: int | None
    stories: list[Media]
    highlights: list[Highlight]
    posts: list[Media]
    source: str
    source_label: str
    retrieved_at: int
    verification_status: str  # "verified" | "mismatch"
    profile_url: str
    stories_supported: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ProfileProvider(Protocol):
    name: str
    label: str

    @property
    def enabled(self) -> bool: ...

    async def fetch(self, username: str) -> Profile: ...
