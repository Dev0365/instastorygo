from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app import main
from app.cache import TTLCache
from app.main import app
from app.providers.errors import AccountNotAssigned
from app.providers.thirdparty import ThirdPartyProvider
from app.store import LookupStore
from app.tokens import TokenStore
from tests.graph_fixtures import default_handler, graph_error, make_provider


class AppTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        cls._old = (
            main.cache,
            main.store,
            main.token_store,
            main.unified_token_store,
            main.provider,
        )
        main.cache = TTLCache(root / "cache.db")
        main.store = LookupStore(root / "lookups.db")
        main.token_store = TokenStore(root / "login.db")
        main.unified_token_store = TokenStore(root / "unified.db")
        main.provider = make_provider(default_handler)
        cls.client = TestClient(app)
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.__exit__(None, None, None)
        (
            main.cache,
            main.store,
            main.token_store,
            main.unified_token_store,
            main.provider,
        ) = cls._old
        cls._tmp.cleanup()

    def setUp(self) -> None:
        main.cache.clear()
        main.provider = make_provider(default_handler)

    def test_health_reports_configured_provider(self) -> None:
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["configured"])
        self.assertEqual(payload["provider"], "instagram_business_discovery")

    def test_landing_pages(self) -> None:
        english = self.client.get("/en/")
        self.assertEqual(english.status_code, 200)
        self.assertIn("Instagram Story Viewer", english.text)
        self.assertIn('lang="en"', english.text)

        spanish = self.client.get("/es/")
        self.assertEqual(spanish.status_code, 200)
        self.assertIn("La curiosidad empieza aquí.", spanish.text)

    def test_landing_page_seo_urls(self) -> None:
        base_url = "https://instastorygo.com"
        language_codes = ("en", "es", "de", "fr", "it")

        for language in language_codes:
            with self.subTest(language=language):
                response = self.client.get(f"/{language}/")
                self.assertEqual(response.status_code, 200)
                self.assertIn(
                    f'<link rel="canonical" href="{base_url}/{language}/">',
                    response.text,
                )
                self.assertIn(
                    f'<meta property="og:url" content="{base_url}/{language}/">',
                    response.text,
                )
                self.assertNotIn("localhost", response.text)
                self.assertEqual(
                    response.text.count(
                        "pagead2.googlesyndication.com/pagead/js/adsbygoogle.js"
                    ),
                    1,
                )

                for alternate in language_codes:
                    self.assertIn(
                        f'<link rel="alternate" hreflang="{alternate}" '
                        f'href="{base_url}/{alternate}/">',
                        response.text,
                    )

                jsonld_blocks = re.findall(
                    r'<script type="application/ld\+json">(.*?)</script>',
                    response.text,
                )
                site_data = json.loads(jsonld_blocks[0])
                website, organization = site_data["@graph"]
                self.assertEqual(website["url"], f"{base_url}/")
                self.assertEqual(website["@id"], f"{base_url}/#website")
                self.assertEqual(organization["url"], f"{base_url}/")
                self.assertEqual(organization["@id"], f"{base_url}/#organization")
                self.assertEqual(
                    organization["logo"], f"{base_url}/static/img/favicon.svg"
                )

    def test_info_pages_render(self) -> None:
        for slug in ("about", "contact", "privacy", "terms", "data-deletion"):
            response = self.client.get(f"/{slug}/")
            self.assertEqual(response.status_code, 200, slug)
            self.assertIn("InstaStoryGo", response.text)
            self.assertIn(f'rel="canonical" href="{main.settings.base_url}/{slug}/"', response.text)

    def test_privacy_policy_covers_data_handling(self) -> None:
        response = self.client.get("/privacy/")
        for section in (
            "Information collected",
            "How information is used",
            "Instagram and Meta API processing",
            "Sharing and service providers",
            "Cookies and browser storage",
            "Retention",
            "Data deletion instructions",
            "Security",
            "Contact",
            "dvskwork@gmail.com",
        ):
            self.assertIn(section, response.text)
        self.assertIn('href="/data-deletion/"', response.text)

    def test_data_deletion_instructions_are_public(self) -> None:
        response = self.client.get("/data-deletion/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'href="mailto:dvskwork@gmail.com"', response.text
        )
        self.assertIn("does not automatically delete data", response.text)

    def test_trust_page(self) -> None:
        response = self.client.get("/trust/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Trust Centre", response.text)
        self.assertIn("Public-content restrictions", response.text)

    def test_faq_pages(self) -> None:
        root = self.client.get("/faq/", follow_redirects=False)
        self.assertIn(root.status_code, (307, 308))
        english = self.client.get("/en/faq/")
        self.assertEqual(english.status_code, 200)
        self.assertIn("Can I view someone&#39;s Stories?", english.text)
        spanish = self.client.get("/es/faq/")
        self.assertEqual(spanish.status_code, 200)
        self.assertIn("historias de otra persona", spanish.text)
        self.assertEqual(self.client.get("/xx/faq/").status_code, 404)

    def test_footer_links_info_pages(self) -> None:
        response = self.client.get("/en/")
        for slug in ("about", "contact", "privacy", "terms", "trust", "data-deletion"):
            self.assertIn(f'href="/{slug}/"', response.text)
        self.assertIn('href="/en/faq/"', response.text)

    def test_sitemap_lists_info_pages(self) -> None:
        xml = self.client.get("/sitemap.xml").text
        for slug in ("about", "contact", "privacy", "terms", "trust", "data-deletion"):
            self.assertIn(f"/{slug}/</loc>", xml)
        self.assertIn("/en/faq/</loc>", xml)

    def test_root_serves_english(self) -> None:
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn('lang="en"', response.text)

    def test_search_accepts_username_and_url_forms(self) -> None:
        for query in (
            "acme",
            "@acme",
            "https://www.instagram.com/acme/",
            "https://www.instagram.com/stories/acme/123456/",
        ):
            response = self.client.get("/api/search", params={"q": query})
            self.assertEqual(response.status_code, 200, query)
            payload = response.json()
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["username"], "acme")
            self.assertEqual(payload["url"], "/acme/")
            self.assertEqual(payload["source"], "instagram_business_discovery")
            self.assertEqual(payload["verification_status"], "verified")
            self.assertGreater(payload["retrieved_at"], 0)

    def test_profile_api_returns_source_metadata(self) -> None:
        response = self.client.get("/api/profile/acme")
        self.assertEqual(response.status_code, 200)
        profile = response.json()["profile"]
        self.assertEqual(profile["username"], "acme")
        self.assertEqual(profile["source"], "instagram_business_discovery")
        self.assertEqual(profile["verification_status"], "verified")
        self.assertEqual(profile["profile_url"], "https://www.instagram.com/acme/")
        self.assertGreater(profile["retrieved_at"], 0)
        self.assertFalse(profile["stories_supported"])
        self.assertGreater(len(profile["posts"]), 0)
        album = next(item for item in profile["posts"] if item["id"] == "m4")
        self.assertEqual(len(album["children"]), 2)

    def test_profile_page_shows_provenance_and_no_demo_assets(self) -> None:
        response = self.client.get("/acme/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("Acme Studio", response.text)
        self.assertIn("Instagram Graph API · Business Discovery", response.text)
        self.assertIn("Verified against source", response.text)
        self.assertIn("Stories are not available from this source", response.text)
        self.assertIn('data-gallery-tab="posts"', response.text)
        self.assertIn("https://www.instagram.com/acme/", response.text)
        self.assertNotIn("/demo/", response.text)

    def test_missing_fields_are_not_invented(self) -> None:
        response = self.client.get("/minimal/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("avatar-empty", response.text)
        self.assertNotIn('class="stats"', response.text)
        self.assertIn('"followers": null', response.text)
        self.assertNotIn("Acme Studio", response.text)
        self.assertIn("No posts were returned for this account.", response.text)

    def test_account_not_found(self) -> None:
        page = self.client.get("/ghost/")
        self.assertEqual(page.status_code, 404)
        self.assertIn("Account not found.", page.text)

        api = self.client.get("/api/search", params={"q": "ghost"})
        self.assertEqual(api.status_code, 404)
        self.assertEqual(api.json()["message"], "Account not found.")
        self.assertFalse(api.json()["ok"])

    def test_private_or_inaccessible(self) -> None:
        page = self.client.get("/secret/")
        self.assertEqual(page.status_code, 403)
        self.assertIn("Profile data unavailable.", page.text)

    def test_unsupported_account_type(self) -> None:
        page = self.client.get("/personal/")
        self.assertEqual(page.status_code, 422)
        self.assertIn("Account type not supported by this source.", page.text)

    def test_authentication_failure(self) -> None:
        main.provider = make_provider(
            lambda request: graph_error(401, "Invalid OAuth access token", 190)
        )
        response = self.client.get("/api/profile/acme")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["message"],
            "Instagram authentication required. Check the server access token.",
        )
        self.assertEqual(response.json()["error"], "auth")

    def test_not_assigned_explains_the_two_paths(self) -> None:
        class NotAssigned:
            name = "stub"
            label = "Stub"
            enabled = True

            async def fetch(self, username):
                raise AccountNotAssigned()

        main.provider = NotAssigned()
        page = self.client.get("/someone/")
        self.assertEqual(page.status_code, 403)
        self.assertIn("shared with the app", page.text)
        self.assertIn("public Business or Creator accounts", page.text)
        self.assertIn("/trust/", page.text)

    def test_unconfigured_provider(self) -> None:
        main.provider = make_provider(default_handler, token="", business_id="")
        response = self.client.get("/api/profile/acme")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["message"], "Instagram API not configured.")

        health = self.client.get("/api/health").json()
        self.assertFalse(health["configured"])

    def test_rate_limit_reaches_the_client(self) -> None:
        main.provider = make_provider(
            lambda request: graph_error(429, "Application request limit reached", 4)
        )
        response = self.client.get("/api/search", params={"q": "acme"})
        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.json()["message"],
            "Instagram API rate limit reached. Try again shortly.",
        )

    def test_timeout_reaches_the_client(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=request)

        main.provider = make_provider(handler)
        response = self.client.get("/api/profile/acme")
        self.assertEqual(response.status_code, 502)
        self.assertEqual(response.json()["message"], "Unable to retrieve profile.")

    def test_invalid_instagram_url(self) -> None:
        response = self.client.get(
            "/api/search", params={"q": "https://example.com/someone"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "invalid")

    def test_profile_name_search_is_rejected(self) -> None:
        response = self.client.get("/api/search", params={"q": "John Doe"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"], "name_search_unsupported")
        self.assertIn("Search by username only", response.json()["message"])

    def test_name_search_uses_capable_provider_and_dedupes(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/search"):
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {"username": "Acme"},
                            {"username": "acme"},
                            {"username": "other"},
                        ]
                    },
                )
            return httpx.Response(404, json={})

        main.provider = ThirdPartyProvider(
            "https://vendor.test",
            "key",
            5.0,
            transport=httpx.MockTransport(handler),
            name_search=True,
        )
        response = self.client.get("/api/search", params={"q": "Jane Doe"})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            [item["username"] for item in payload["results"]], ["Acme", "other"]
        )
        self.assertEqual(payload["results"][0]["verification_status"], "unverified")

    def test_lookup_audit_records_provenance(self) -> None:
        self.client.get("/api/profile/audituser")
        rows = [row for row in main.store.recent(20) if row["requested_username"] == "audituser"]
        self.assertTrue(rows)
        row = rows[0]
        self.assertEqual(row["returned_username"], "audituser")
        self.assertEqual(row["source"], "instagram_business_discovery")
        self.assertEqual(row["verification_status"], "verified")
        self.assertEqual(row["profile_url"], "https://www.instagram.com/audituser/")
        self.assertEqual(row["status"], "ok")
        self.assertGreater(row["retrieved_at"], 0)

    def test_lookup_audit_records_failures(self) -> None:
        self.client.get("/api/profile/ghost")
        rows = [row for row in main.store.recent(20) if row["requested_username"] == "ghost"]
        self.assertTrue(rows)
        self.assertEqual(rows[0]["status"], "not_found")

    def test_lookup_and_cache_records_can_be_removed_by_username(self) -> None:
        main.store.record(requested="delete-me", returned="delete-me", source="test", status="ok")
        main.store.record(requested="keep-me", returned="keep-me", source="test", status="ok")
        main.cache.set(
            "profile:test:delete-me",
            {"username": "delete-me", "requested_username": "delete-me"},
            900,
        )
        main.cache.set(
            "profile:test:keep-me",
            {"username": "keep-me", "requested_username": "keep-me"},
            900,
        )

        self.assertEqual(main.store.delete_for_username("DELETE-ME"), 1)
        self.assertEqual(main.cache.delete_profile("DELETE-ME"), 1)
        self.assertFalse(
            [
                row
                for row in main.store.recent(200)
                if row["requested_username"] == "delete-me"
            ]
        )
        self.assertIsNone(main.cache.get("profile:test:delete-me"))
        self.assertIsNotNone(main.cache.get("profile:test:keep-me"))

    def test_download_proxy_blocks_foreign_hosts(self) -> None:
        response = self.client.get(
            "/api/download", params={"u": "https://evil.example.com/file.jpg"}
        )
        self.assertEqual(response.status_code, 403)

    def test_download_proxy_blocks_plain_http(self) -> None:
        response = self.client.get(
            "/api/download", params={"u": "http://scontent.cdninstagram.com/file.jpg"}
        )
        self.assertEqual(response.status_code, 403)

    def test_robots_and_sitemap(self) -> None:
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.status_code, 200)
        self.assertIn("Sitemap:", robots.text)

        sitemap = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap.status_code, 200)
        self.assertIn("<urlset", sitemap.text)

    def test_reserved_words_are_not_profiles(self) -> None:
        for name in ("api", "data", "health"):
            response = self.client.get(f"/{name}/")
            self.assertEqual(response.status_code, 404, name)
        self.assertEqual(self.client.get("/en/").status_code, 200)


if __name__ == "__main__":
    unittest.main()
