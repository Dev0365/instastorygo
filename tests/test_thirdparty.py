from __future__ import annotations

import asyncio
import unittest

import httpx

from app.providers.errors import AuthFailure, NameSearchUnsupported, RateLimited
from app.providers.thirdparty import ThirdPartyProvider


def make(handler, name_search: bool = False) -> ThirdPartyProvider:
    return ThirdPartyProvider(
        "https://vendor.test",
        "vendor-key",
        5.0,
        transport=httpx.MockTransport(handler),
        name_search=name_search,
    )


def vendor_handler(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("/search"):
        return httpx.Response(
            200,
            json={
                "results": [
                    {"username": "Acme", "full_name": "Acme Studio"},
                    {"username": "acme", "full_name": "Duplicate"},
                    {"username": "other"},
                ]
            },
        )
    return httpx.Response(
        200,
        json={
            "source": "vendor-x",
            "username": "acme",
            "full_name": "Acme Studio",
            "followers": 10,
            "posts": [],
        },
    )


class ThirdPartyTest(unittest.TestCase):
    def test_fetch_keeps_vendor_source_and_verifies_username(self) -> None:
        provider = make(vendor_handler)
        profile = asyncio.run(provider.fetch("acme"))
        self.assertEqual(profile.username, "acme")
        self.assertEqual(profile.source, "vendor-x")
        self.assertEqual(profile.verification_status, "verified")
        self.assertEqual(profile.profile_url, "https://www.instagram.com/acme/")

    def test_token_is_sent_as_header_only(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["auth"] = request.headers.get("authorization")
            seen["query"] = dict(request.url.params)
            return vendor_handler(request)

        asyncio.run(make(handler).fetch("acme"))
        self.assertEqual(seen["auth"], "Bearer vendor-key")
        self.assertNotIn("access_token", seen["query"])

    def test_search_dedupes_usernames_case_insensitively(self) -> None:
        provider = make(vendor_handler, name_search=True)
        results = asyncio.run(provider.search("Jane Doe"))
        self.assertEqual([item.username for item in results], ["Acme", "other"])
        self.assertTrue(all(item.verification_status == "unverified" for item in results))

    def test_search_requires_capability(self) -> None:
        provider = make(vendor_handler, name_search=False)
        with self.assertRaises(NameSearchUnsupported):
            asyncio.run(provider.search("Jane Doe"))

    def test_auth_failure(self) -> None:
        provider = make(lambda request: httpx.Response(401, json={}))
        with self.assertRaises(AuthFailure):
            asyncio.run(provider.fetch("acme"))

    def test_rate_limit(self) -> None:
        provider = make(lambda request: httpx.Response(429, json={}))
        with self.assertRaises(RateLimited):
            asyncio.run(provider.fetch("acme"))


if __name__ == "__main__":
    unittest.main()
