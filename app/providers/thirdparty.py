from __future__ import annotations

import re
import time
from typing import Any

import httpx

from .base import Profile
from .errors import (
    AccountNotFound,
    AuthFailure,
    NameSearchUnsupported,
    ProfileUnavailable,
    ProviderNotConfigured,
    RateLimited,
    UnsupportedAccount,
    UpstreamFailure,
)
from .normalize import collect_media, is_http_url, safe_int, safe_text

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")

CONTRACT = """
GET {base}/profile?username={username}
GET {base}/search?q={query}&limit=10        (only when name search is enabled)
Authorization: Bearer <key>

200 profile: {
  "source": "vendor-name",
  "username": "...", "full_name": "...", "biography": "...", "website": "...",
  "avatar_url": "...", "followers": 0, "following": 0, "posts_count": 0,
  "stories_supported": false,
  "stories": [ <media node> ], "posts": [ <media node> ]
}
200 search: {"results": [ <profile payload>, ... ]}
404 not found, 401 auth failure, 403 unavailable, 422 unsupported account.
"""


class ThirdPartyProvider:
    """Adapter for a licensed profile-data vendor.

    No vendor is bundled. It activates only when both THIRD_PARTY_API_URL and
    THIRD_PARTY_API_KEY are set. Results are only shown with the username the
    vendor returns, and exact-username lookups are checked against the request.
    Name search is opt-in because not every vendor supports it.
    """

    name = "third_party"
    label = "Authorised third-party provider"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
        name_search: bool = False,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._key = api_key.strip()
        self._timeout = timeout
        self._transport = transport
        self.supports_name_search = name_search

    @property
    def enabled(self) -> bool:
        return bool(self._base and self._key)

    async def _get(self, path: str, params: dict[str, Any]) -> httpx.Response:
        if not self.enabled:
            raise ProviderNotConfigured(
                "missing THIRD_PARTY_API_URL or THIRD_PARTY_API_KEY"
            )
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                return await client.get(
                    f"{self._base}{path}",
                    params=params,
                    headers={
                        "Authorization": f"Bearer {self._key}",
                        "Accept": "application/json",
                    },
                )
        except httpx.HTTPError as exc:
            raise UpstreamFailure(str(exc)) from exc

    @staticmethod
    def _payload(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        if response.status_code == 401:
            raise AuthFailure("third-party authentication failed")
        if response.status_code == 404:
            raise AccountNotFound("third-party returned 404")
        if response.status_code == 403:
            raise ProfileUnavailable("third-party returned 403")
        if response.status_code == 422:
            raise UnsupportedAccount("third-party returned 422")
        if response.status_code == 429:
            raise RateLimited("third-party returned 429")
        if response.status_code != 200:
            raise UpstreamFailure(f"third-party HTTP {response.status_code}")

    def _profile(self, payload: dict[str, Any], requested: str, verified: bool) -> Profile:
        returned = safe_text(payload.get("username"))
        if not returned:
            raise UpstreamFailure("third-party response missing username")

        stories_supported = bool(payload.get("stories_supported"))
        avatar = payload.get("avatar_url")
        website = payload.get("website")

        if verified:
            status = "verified" if returned.lower() == requested.lower() else "mismatch"
        else:
            status = "unverified"

        return Profile(
            requested_username=requested,
            username=returned,
            full_name=safe_text(payload.get("full_name")),
            avatar=avatar if is_http_url(avatar) else None,
            biography=safe_text(payload.get("biography")),
            website=website if is_http_url(website) else None,
            followers=safe_int(payload.get("followers")),
            following=safe_int(payload.get("following")),
            posts_count=safe_int(payload.get("posts_count")),
            stories=collect_media(payload.get("stories")) if stories_supported else [],
            highlights=[],
            posts=collect_media(payload.get("posts")),
            source=safe_text(payload.get("source")) or self.name,
            source_label=self.label,
            retrieved_at=int(time.time()),
            verification_status=status,
            profile_url=f"https://www.instagram.com/{returned}/",
            stories_supported=stories_supported,
        )

    async def fetch(self, username: str) -> Profile:
        target = username.strip().lstrip("@").lower()
        if not USERNAME_RE.match(target):
            raise AccountNotFound("invalid username")

        response = await self._get("/profile", {"username": target})
        self._raise_for_status(response)
        payload = self._payload(response)
        if not isinstance(payload, dict):
            raise UpstreamFailure("third-party response was not an object")
        return self._profile(payload, target, verified=True)

    async def search(self, query: str) -> list[Profile]:
        if not self.supports_name_search:
            raise NameSearchUnsupported("vendor does not support name search")

        response = await self._get("/search", {"q": query, "limit": 10})
        self._raise_for_status(response)
        payload = self._payload(response)
        if not isinstance(payload, dict):
            raise UpstreamFailure("third-party search response was not an object")

        seen: set[str] = set()
        results: list[Profile] = []
        for item in payload.get("results") or []:
            if not isinstance(item, dict):
                continue
            name = safe_text(item.get("username"))
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            results.append(self._profile(item, query, verified=False))
        return results
