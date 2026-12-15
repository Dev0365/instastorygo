from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx

from app.providers.errors import (
    AuthFailure,
    LoginScopeLimited,
    ProviderNotConfigured,
)
from app.providers.instagram_login import InstagramLoginProvider
from app.tokens import TokenStore

ME = {
    "id": "17841400000000000",
    "user_id": "17841400000000000",
    "username": "studio.acme",
    "name": "Acme Studio",
    "account_type": "Business",
    "profile_picture_url": "https://scontent.cdninstagram.com/avatar.jpg",
    "followers_count": 1200,
    "follows_count": 42,
    "media_count": 3,
    "biography": "Product photography",
    "website": "https://acme.example/",
}
MEDIA = {
    "data": [
        {
            "id": "m1",
            "media_type": "IMAGE",
            "media_url": "https://scontent.cdninstagram.com/m1.jpg",
            "permalink": "https://www.instagram.com/p/m1/",
            "timestamp": "2026-12-01T10:00:00+0000",
            "caption": "Studio",
        },
        {
            "id": "m2",
            "media_type": "IMAGE",
            "media_url": "",
            "permalink": "https://www.instagram.com/p/m2/",
        },
    ]
}


def graph_handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/me/media"):
        return httpx.Response(200, json=MEDIA)
    if path.endswith("/me"):
        return httpx.Response(200, json=ME)
    if path.endswith("/oauth/access_token"):
        return httpx.Response(200, json={"access_token": "short-token", "user_id": "1789"})
    if path.endswith("/access_token"):
        return httpx.Response(200, json={"access_token": "long-token", "expires_in": 3600})
    if path.endswith("/refresh_access_token"):
        return httpx.Response(200, json={"access_token": "refreshed-token", "expires_in": 3600})
    return httpx.Response(404, json={})


class LoginProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = TokenStore(Path(self.tmp.name) / "tokens.db")

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def make(self, handler=graph_handler, token: str = "env-token") -> InstagramLoginProvider:
        return InstagramLoginProvider(
            "app-id",
            "app-secret",
            token,
            "https://graph.instagram.com",
            "https://api.instagram.com",
            "v23.0",
            "https://example.test/oauth/instagram/callback",
            self.store,
            5.0,
            transport=httpx.MockTransport(handler),
        )

    def test_authorize_url_uses_instagram_login_scope(self) -> None:
        url = self.make().authorize_url("state-123")
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        self.assertEqual(parsed.netloc, "api.instagram.com")
        self.assertEqual(parsed.path, "/oauth/authorize")
        self.assertEqual(params["client_id"], ["app-id"])
        self.assertEqual(params["scope"], ["instagram_business_basic"])
        self.assertEqual(params["response_type"], ["code"])
        self.assertEqual(params["state"], ["state-123"])

    def test_fetch_own_account(self) -> None:
        profile = asyncio.run(self.make().fetch("studio.acme"))
        self.assertEqual(profile.username, "studio.acme")
        self.assertEqual(profile.full_name, "Acme Studio")
        self.assertEqual(profile.followers, 1200)
        self.assertEqual(profile.following, 42)
        self.assertEqual(profile.source, "instagram_login")
        self.assertEqual(profile.verification_status, "verified")
        self.assertEqual(profile.profile_url, "https://www.instagram.com/studio.acme/")
        self.assertEqual(len(profile.posts), 1)

    def test_fetch_is_case_insensitive(self) -> None:
        profile = asyncio.run(self.make().fetch("Studio.Acme"))
        self.assertEqual(profile.username, "studio.acme")

    def test_other_account_is_rejected_with_scope_message(self) -> None:
        with self.assertRaises(LoginScopeLimited) as ctx:
            asyncio.run(self.make().fetch("someone.else"))
        self.assertIn("limited to the connected account", str(ctx.exception))

    def test_expired_token(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401, json={"error": {"message": "Invalid OAuth access token", "code": 190}}
            )

        with self.assertRaises(AuthFailure):
            asyncio.run(self.make(handler).fetch("studio.acme"))

    def test_missing_token(self) -> None:
        with self.assertRaises(ProviderNotConfigured):
            asyncio.run(self.make(token="").fetch("studio.acme"))

    def test_connect_stores_long_lived_token(self) -> None:
        provider = self.make(token="")
        me = asyncio.run(provider.connect("auth-code"))
        self.assertEqual(me["username"], "studio.acme")
        record = self.store.get()
        self.assertEqual(record["access_token"], "long-token")
        self.assertEqual(record["username"], "studio.acme")
        self.assertIsNotNone(record["expires_at"])

    def test_refresh_updates_token(self) -> None:
        provider = self.make()
        self.store.save("old-token", "1789", "studio.acme", 3600)
        asyncio.run(provider.refresh())
        self.assertEqual(self.store.get()["access_token"], "refreshed-token")

    def test_connect_requires_app_credentials(self) -> None:
        provider = InstagramLoginProvider(
            "",
            "",
            "env-token",
            "https://graph.instagram.com",
            "https://api.instagram.com",
            "v23.0",
            "https://example.test/cb",
            self.store,
            5.0,
            transport=httpx.MockTransport(graph_handler),
        )
        self.assertFalse(provider.can_authorize)
        with self.assertRaises(ProviderNotConfigured):
            provider.authorize_url("state")


if __name__ == "__main__":
    unittest.main()
