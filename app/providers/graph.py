from __future__ import annotations

import re
import time
from typing import Any
from urllib.parse import quote

import httpx

from .base import Profile
from .errors import (
    AccountNotFound,
    DiscoveryPermissionDenied,
    NameSearchUnsupported,
    ProviderNotConfigured,
    UpstreamFailure,
    classify_graph_error,
)
from .normalize import collect_media, is_http_url, safe_int, safe_text

USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")

REQUIRED_SCOPES = {"instagram_basic", "instagram_manage_insights"}

BUSINESS_FIELDS = (
    "username,name,biography,website,profile_picture_url,followers_count,"
    "follows_count,media_count,"
    "media.limit(24){id,caption,media_type,media_product_type,media_url,"
    "thumbnail_url,permalink,timestamp,like_count,comments_count,"
    "children{id,media_type,media_url,thumbnail_url}}"
)


class GraphProvider:
    """Instagram Graph API Business Discovery.

    The token must belong to an Instagram Business/Creator account (the
    "business account id"). Business Discovery can then read public profile
    fields and media for other Business/Creator accounts. It does not expose
    stories, highlights, or personal accounts, and this provider never
    substitutes values for fields the API omits.
    """

    name = "instagram_business_discovery"
    label = "Instagram Graph API · Business Discovery"
    supports_name_search = False

    def __init__(
        self,
        access_token: str,
        business_account_id: str,
        version: str = "v21.0",
        base_url: str = "https://graph.facebook.com",
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._token = access_token.strip()
        self._business_id = business_account_id.strip()
        self._version = version.strip()
        self._base = base_url.rstrip("/")
        self._timeout = timeout
        self._transport = transport

    @property
    def enabled(self) -> bool:
        return bool(self._token and self._business_id)

    async def fetch(self, username: str) -> Profile:
        if not self.enabled:
            raise ProviderNotConfigured("missing IG_ACCESS_TOKEN or IG_BUSINESS_ACCOUNT_ID")

        target = username.strip().lstrip("@").lower()
        if not USERNAME_RE.match(target):
            raise AccountNotFound("invalid username")

        fields = f"business_discovery.username({target}){{{BUSINESS_FIELDS}}}"
        url = f"{self._base}/{self._version}/{self._business_id}"

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.get(
                    url,
                    params={"fields": fields},
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.HTTPError as exc:
            raise UpstreamFailure(str(exc)) from exc

        try:
            payload: Any = response.json()
        except ValueError:
            payload = None

        if response.status_code != 200:
            raise classify_graph_error(response.status_code, payload)

        node = payload.get("business_discovery") if isinstance(payload, dict) else None
        if not isinstance(node, dict):
            raise classify_graph_error(response.status_code, payload)

        returned = safe_text(node.get("username"))
        if not returned:
            raise UpstreamFailure("source response missing username")

        website = node.get("website")
        avatar = node.get("profile_picture_url")

        return Profile(
            requested_username=target,
            username=returned,
            full_name=safe_text(node.get("name")),
            avatar=avatar if is_http_url(avatar) else None,
            biography=safe_text(node.get("biography")),
            website=website if is_http_url(website) else None,
            followers=safe_int(node.get("followers_count")),
            following=safe_int(node.get("follows_count")),
            posts_count=safe_int(node.get("media_count")),
            stories=[],
            highlights=[],
            posts=collect_media(node.get("media")),
            source=self.name,
            source_label=self.label,
            retrieved_at=int(time.time()),
            verification_status=(
                "verified" if returned.lower() == target else "mismatch"
            ),
            profile_url=f"https://www.instagram.com/{quote(returned)}/",
            stories_supported=False,
        )

    async def search(self, query: str) -> list[Profile]:
        raise NameSearchUnsupported("Business Discovery has no name search")

    async def validate_credentials(self) -> dict[str, Any]:
        if not self.enabled:
            raise ProviderNotConfigured()
        url = f"{self._base}/{self._version}/{self._business_id}"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.get(
                    url,
                    params={"fields": "id,username"},
                    headers={"Authorization": f"Bearer {self._token}"},
                )
        except httpx.HTTPError as exc:
            raise UpstreamFailure(str(exc)) from exc
        try:
            payload: Any = response.json()
        except ValueError:
            payload = None
        if response.status_code != 200:
            raise classify_graph_error(response.status_code, payload)
        account = payload if isinstance(payload, dict) else {}
        await self._check_scopes()
        return account

    async def _check_scopes(self) -> None:
        """Fail validation when the token cannot perform Business Discovery."""
        url = f"{self._base}/{self._version}/me/permissions"
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, transport=self._transport
            ) as client:
                response = await client.get(
                    url, headers={"Authorization": f"Bearer {self._token}"}
                )
        except httpx.HTTPError as exc:
            raise UpstreamFailure(str(exc)) from exc
        try:
            payload: Any = response.json()
        except ValueError:
            return
        data = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(data, list) or not data:
            return
        granted = {
            str(item.get("permission"))
            for item in data
            if isinstance(item, dict) and item.get("status") == "granted"
        }
        missing = REQUIRED_SCOPES - granted
        if missing:
            raise DiscoveryPermissionDenied(
                "Missing Business Discovery permissions: " + ", ".join(sorted(missing))
            )
