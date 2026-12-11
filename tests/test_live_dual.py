from __future__ import annotations

import asyncio
import os
import unittest
from pathlib import Path

from app.config import get_settings
from app.providers.dual import DualProvider
from app.providers.graph import GraphProvider
from app.providers.unified_login import UnifiedLoginProvider
from app.tokens import TokenStore


@unittest.skipUnless(
    all(
        os.getenv(name)
        for name in ("IG_UNIFIED_ACCESS_TOKEN", "IG_ACCESS_TOKEN", "IG_BUSINESS_ACCOUNT_ID")
    ),
    "Unified Login and Business Discovery credentials are required",
)
class LiveDualTest(unittest.TestCase):
    def test_assigned_uses_unified_and_public_uses_discovery(self) -> None:
        settings = get_settings()
        store = TokenStore(Path(settings.data_dir) / "unified_live.db")
        try:
            unified = UnifiedLoginProvider(
                settings.unified_app_id,
                settings.unified_app_secret,
                settings.unified_config_id,
                settings.unified_access_token,
                settings.unified_api_base,
                settings.unified_version,
                settings.unified_redirect_uri,
                store,
                settings.request_timeout,
            )
            graph = GraphProvider(
                settings.ig_access_token,
                settings.ig_business_account_id,
                settings.ig_api_version,
                settings.ig_graph_base,
                settings.request_timeout,
            )
            dual = DualProvider(unified, graph)

            accounts = asyncio.run(unified.assigned_accounts())
            self.assertTrue(accounts)
            assigned = asyncio.run(dual.fetch(accounts[0]["username"]))
            self.assertEqual(assigned.source, "unified_login")

            public = os.getenv("LIVE_BD_USERNAME", "nasa")
            discovered = asyncio.run(dual.fetch(public))
            self.assertEqual(discovered.source, "instagram_business_discovery")
            self.assertEqual(discovered.requested_username, public.lower())
            self.assertGreaterEqual(discovered.followers, 0)
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
