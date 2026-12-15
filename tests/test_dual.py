from __future__ import annotations

import asyncio
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import httpx

from app.config import get_settings
from app.providers.dual import DualProvider
from app.providers.errors import (
    AccountNotAssigned,
    AccountNotFound,
    NameSearchUnsupported,
    UnsupportedAccount,
)
from app.providers.graph import GraphProvider
from app.providers.registry import build_provider
from app.providers.unified_login import UnifiedLoginProvider
from app.tokens import TokenStore
from tests.graph_fixtures import default_handler

ME = {
    "id": "17841400000000000",
    "user_id": "17841400000000000",
    "username": "studio.acme",
    "name": "Acme Studio",
    "account_type": "Business",
    "followers_count": 10,
    "follows_count": 2,
    "media_count": 0,
}


class DualProviderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = TokenStore(Path(self.tmp.name) / "unified.db")
        self.graph_calls = 0

    def tearDown(self) -> None:
        self.store.close()
        self.tmp.cleanup()

    def unified(self, token: str = "unified-token") -> UnifiedLoginProvider:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/me/assigned_instagram_accounts"):
                return httpx.Response(
                    200, json={"data": [{"id": "17841400000000000", "username": "studio.acme"}]}
                )
            if request.url.path.endswith("/media"):
                return httpx.Response(200, json={"data": []})
            if request.url.path.endswith("/17841400000000000"):
                return httpx.Response(200, json=ME)
            if request.url.path.endswith("/me"):
                return httpx.Response(200, json=ME)
            return httpx.Response(404, json={})

        return UnifiedLoginProvider(
            "app", "secret", "config", token,
            "https://graph.facebook.com", "v23.0",
            "https://example.test/auth/callback", self.store, 5.0,
            transport=httpx.MockTransport(handler),
        )

    def graph(self, token: str = "graph-token", handler=default_handler) -> GraphProvider:
        def counted(request: httpx.Request) -> httpx.Response:
            self.graph_calls += 1
            return handler(request)

        return GraphProvider(
            token, "17841400000000000", "v21.0", "https://graph.test", 5.0,
            transport=httpx.MockTransport(counted),
        )

    def test_assigned_account_uses_unified_login(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        profile = asyncio.run(dual.fetch("studio.acme"))
        self.assertEqual(profile.source, "unified_login")
        self.assertEqual(self.graph_calls, 0)

    def test_unassigned_account_falls_back_to_business_discovery(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        profile = asyncio.run(dual.fetch("acme"))
        self.assertEqual(profile.source, "instagram_business_discovery")
        self.assertEqual(profile.username, "acme")
        self.assertEqual(profile.followers, 12345)
        self.assertGreaterEqual(self.graph_calls, 1)

    def test_unassigned_without_graph_keeps_unified_error(self) -> None:
        dual = DualProvider(self.unified(), self.graph(token=""))
        with self.assertRaises(AccountNotAssigned):
            asyncio.run(dual.fetch("acme"))
        self.assertEqual(self.graph_calls, 0)

    def test_personal_account_is_unsupported(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        with self.assertRaises(UnsupportedAccount) as ctx:
            asyncio.run(dual.fetch("personal"))
        self.assertEqual(ctx.exception.http_status, 422)

    def test_unknown_account_is_not_found(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        with self.assertRaises(AccountNotFound):
            asyncio.run(dual.fetch("ghost"))

    def test_unified_disabled_still_uses_graph(self) -> None:
        dual = DualProvider(self.unified(token=""), self.graph())
        profile = asyncio.run(dual.fetch("acme"))
        self.assertEqual(profile.source, "instagram_business_discovery")

    def test_validation_reports_both_providers(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        result = asyncio.run(dual.validate_credentials())
        self.assertEqual(dual.status["unified_login"], "valid")
        self.assertEqual(dual.status["graph"], "valid")
        self.assertIn("providers", result)

    def test_broken_graph_does_not_hide_healthy_unified(self) -> None:
        def unauthorised(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                401, json={"error": {"message": "Invalid OAuth access token", "code": 190}}
            )

        dual = DualProvider(self.unified(), self.graph(handler=unauthorised))
        result = asyncio.run(dual.validate_credentials())
        self.assertEqual(dual.status["unified_login"], "valid")
        self.assertEqual(dual.status["graph"], "auth")
        self.assertIn("providers", result)

    def test_search_not_supported(self) -> None:
        dual = DualProvider(self.unified(), self.graph())
        with self.assertRaises(NameSearchUnsupported):
            asyncio.run(dual.search("Jane Doe"))


class RegistrySelectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = TokenStore(Path(self.tmp.name) / "a.db")
        self.store2 = TokenStore(Path(self.tmp.name) / "b.db")
        self.base = get_settings()

    def tearDown(self) -> None:
        self.store.close()
        self.store2.close()
        self.tmp.cleanup()

    def build(self, **overrides):
        defaults = {
            "provider": "auto",
            "unified_app_id": "",
            "unified_app_secret": "",
            "unified_config_id": "",
            "unified_access_token": "",
            "ig_access_token": "",
            "ig_business_account_id": "",
            "ig_login_app_id": "",
            "ig_login_app_secret": "",
            "ig_login_access_token": "",
            "third_party_url": "",
            "third_party_key": "",
        }
        defaults.update(overrides)
        settings = replace(self.base, **defaults)
        return build_provider(settings, self.store, self.store2)

    def test_both_configured_builds_dual(self) -> None:
        provider = self.build(
            unified_access_token="u", ig_access_token="g", ig_business_account_id="1"
        )
        self.assertIsInstance(provider, DualProvider)

    def test_only_unified_builds_unified(self) -> None:
        provider = self.build(unified_access_token="u")
        self.assertIsInstance(provider, UnifiedLoginProvider)

    def test_only_graph_builds_graph(self) -> None:
        provider = self.build(ig_access_token="g", ig_business_account_id="1")
        self.assertIsInstance(provider, GraphProvider)

    def test_forced_graph_wins_over_unified(self) -> None:
        provider = self.build(
            provider="graph", unified_access_token="u", ig_access_token="g",
            ig_business_account_id="1",
        )
        self.assertIsInstance(provider, GraphProvider)

    def test_forced_dual_builds_dual(self) -> None:
        provider = self.build(
            provider="dual", unified_access_token="u", ig_access_token="g",
            ig_business_account_id="1",
        )
        self.assertIsInstance(provider, DualProvider)


if __name__ == "__main__":
    unittest.main()
