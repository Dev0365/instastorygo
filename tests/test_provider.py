from __future__ import annotations

import asyncio
import unittest

import httpx

from app.providers.errors import (
    AccountNotFound,
    AuthFailure,
    DiscoveryPermissionDenied,
    NameSearchUnsupported,
    ProfileUnavailable,
    ProviderNotConfigured,
    RateLimited,
    UnsupportedAccount,
    UpstreamFailure,
)
from tests.graph_fixtures import (
    default_handler,
    graph_error,
    make_provider,
    target_from,
)


def fetch(handler, username: str = "acme"):
    provider = make_provider(handler)
    return asyncio.run(provider.fetch(username))


class GraphProviderTest(unittest.TestCase):
    def test_success_parses_only_returned_fields(self) -> None:
        profile = fetch(default_handler)
        self.assertEqual(profile.username, "acme")
        self.assertEqual(profile.full_name, "Acme Studio")
        self.assertEqual(profile.biography, "Independent design studio.")
        self.assertEqual(profile.website, "https://acme.example/")
        self.assertEqual(profile.followers, 12345)
        self.assertEqual(profile.following, 321)
        self.assertEqual(profile.posts_count, 42)
        self.assertEqual(profile.source, "instagram_business_discovery")
        self.assertEqual(profile.verification_status, "verified")
        self.assertEqual(profile.profile_url, "https://www.instagram.com/acme/")
        self.assertFalse(profile.stories_supported)
        self.assertEqual(profile.stories, [])
        self.assertGreater(profile.retrieved_at, 0)

    def test_media_nodes_without_urls_are_skipped(self) -> None:
        profile = fetch(default_handler)
        ids = [item.id for item in profile.posts]
        self.assertNotIn("m3", ids)
        # A carousel remains one post, with children grouped under its parent id.
        self.assertIn("m4", ids)
        self.assertNotIn("m4a", ids)
        album = next(item for item in profile.posts if item.id == "m4")
        self.assertEqual([item.id for item in album.children], ["m4a", "m4b"])
        self.assertEqual(album.likes, 99)
        self.assertEqual(album.comments, 8)
        video = next(item for item in profile.posts if item.id == "m2")
        self.assertEqual(video.kind, "video")
        self.assertEqual(video.product_type, "REELS")
        self.assertEqual(video.likes, 15)

    def test_request_uses_business_discovery_for_requested_username(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["target"] = target_from(request)
            seen["auth"] = request.headers.get("authorization")
            seen["query_token"] = request.url.params.get("access_token")
            seen["fields"] = request.url.params.get("fields", "")
            return default_handler(request)

        fetch(handler, "acme")
        self.assertEqual(seen["target"], "acme")
        self.assertEqual(seen["auth"], "Bearer test-token")
        self.assertIsNone(seen["query_token"])
        self.assertIn("media_product_type", seen["fields"])
        self.assertIn("like_count,comments_count", seen["fields"])
        self.assertIn("children{id,media_type,media_url,thumbnail_url}", seen["fields"])

    def test_username_mismatch_is_flagged(self) -> None:
        profile = fetch(default_handler, "renamed")
        self.assertEqual(profile.username, "acme")
        self.assertEqual(profile.verification_status, "mismatch")
        self.assertEqual(profile.profile_url, "https://www.instagram.com/acme/")

    def test_missing_optional_fields_stay_none(self) -> None:
        profile = fetch(default_handler, "minimal")
        self.assertEqual(profile.username, "minimal")
        self.assertIsNone(profile.biography)
        self.assertIsNone(profile.followers)
        self.assertIsNone(profile.following)
        self.assertIsNone(profile.posts_count)
        self.assertIsNone(profile.avatar)
        self.assertIsNone(profile.website)
        self.assertEqual(profile.posts, [])

    def test_account_not_found(self) -> None:
        with self.assertRaises(AccountNotFound) as ctx:
            fetch(default_handler, "ghost")
        self.assertEqual(str(ctx.exception), "Account not found.")
        self.assertEqual(ctx.exception.http_status, 404)

    def test_private_or_inaccessible(self) -> None:
        with self.assertRaises(ProfileUnavailable) as ctx:
            fetch(default_handler, "secret")
        self.assertEqual(str(ctx.exception), "Profile data unavailable.")
        self.assertEqual(ctx.exception.http_status, 403)

    def test_unsupported_account_type(self) -> None:
        with self.assertRaises(UnsupportedAccount) as ctx:
            fetch(default_handler, "personal")
        self.assertEqual(str(ctx.exception), "Account type not supported by this source.")
        self.assertEqual(ctx.exception.http_status, 422)

    def test_missing_username_is_upstream_failure(self) -> None:
        with self.assertRaises(UpstreamFailure) as ctx:
            fetch(default_handler, "missinguser")
        self.assertEqual(str(ctx.exception), "Unable to retrieve profile.")

    def test_upstream_failure(self) -> None:
        with self.assertRaises(UpstreamFailure) as ctx:
            fetch(default_handler, "broken")
        self.assertEqual(str(ctx.exception), "Unable to retrieve profile.")
        self.assertEqual(ctx.exception.http_status, 502)

    def test_authentication_failure(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return graph_error(401, "Invalid OAuth access token", 190)

        with self.assertRaises(AuthFailure) as ctx:
            fetch(handler)
        self.assertEqual(
            str(ctx.exception),
            "Instagram authentication required. Check the server access token.",
        )
        self.assertEqual(ctx.exception.http_status, 502)
        self.assertEqual(ctx.exception.code, "auth")

    def test_expired_token_error_code(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return graph_error(400, "Error validating access token: Session has expired", 190)

        with self.assertRaises(AuthFailure):
            fetch(handler)

    def test_not_configured(self) -> None:
        provider = make_provider(default_handler, token="", business_id="")
        with self.assertRaises(ProviderNotConfigured):
            asyncio.run(provider.fetch("acme"))

    def test_rate_limit(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return graph_error(429, "Application request limit reached", 4)

        with self.assertRaises(RateLimited) as ctx:
            fetch(handler)
        self.assertEqual(
            str(ctx.exception), "Instagram API rate limit reached. Try again shortly."
        )
        self.assertEqual(ctx.exception.http_status, 429)

    def test_timeout_is_upstream_failure(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

        with self.assertRaises(UpstreamFailure) as ctx:
            fetch(handler)
        self.assertEqual(str(ctx.exception), "Unable to retrieve profile.")

    def test_invalid_username_is_not_sent_upstream(self) -> None:
        with self.assertRaises(AccountNotFound):
            fetch(default_handler, "bad name")

    def test_name_search_not_supported(self) -> None:
        provider = make_provider(default_handler)
        with self.assertRaises(NameSearchUnsupported):
            asyncio.run(provider.search("Jane Doe"))

    def test_validate_credentials_success(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/me/permissions"):
                return httpx.Response(200, json={"data": []})
            self.assertTrue(
                request.url.path.endswith("/17841400000000000"),
                request.url.path,
            )
            self.assertEqual(request.headers.get("authorization"), "Bearer test-token")
            return httpx.Response(200, json={"id": "123", "username": "owner"})

        provider = make_provider(handler)
        payload = asyncio.run(provider.validate_credentials())
        self.assertEqual(payload["username"], "owner")

    def test_validate_credentials_flags_missing_discovery_scopes(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/me/permissions"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"permission": "instagram_basic", "status": "granted"},
                        ]
                    },
                )
            return httpx.Response(200, json={"id": "123", "username": "owner"})

        provider = make_provider(handler)
        with self.assertRaises(DiscoveryPermissionDenied):
            asyncio.run(provider.validate_credentials())

    def test_validate_credentials_accepts_full_scopes(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/me/permissions"):
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {"permission": "instagram_basic", "status": "granted"},
                            {
                                "permission": "instagram_manage_insights",
                                "status": "granted",
                            },
                        ]
                    },
                )
            return httpx.Response(200, json={"id": "123", "username": "owner"})

        provider = make_provider(handler)
        payload = asyncio.run(provider.validate_credentials())
        self.assertEqual(payload["username"], "owner")

    def test_validate_credentials_failure(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return graph_error(401, "Invalid OAuth access token", 190)

        provider = make_provider(handler)
        with self.assertRaises(AuthFailure):
            asyncio.run(provider.validate_credentials())

    def test_non_http_website_is_dropped(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "business_discovery": {
                        "username": "acme",
                        "website": "javascript:alert(1)",
                        "profile_picture_url": "javascript:alert(2)",
                    }
                },
            )

        profile = fetch(handler)
        self.assertIsNone(profile.website)
        self.assertIsNone(profile.avatar)


if __name__ == "__main__":
    unittest.main()
