from __future__ import annotations

import asyncio
import os
import unittest

from tests.live_gate import live_skip_reason

LIVE_ENV = ("IG_ACCESS_TOKEN", "IG_BUSINESS_ACCOUNT_ID")


from app.providers.graph import GraphProvider

TOKEN = os.getenv("IG_ACCESS_TOKEN", "").strip()
BUSINESS_ID = os.getenv("IG_BUSINESS_ACCOUNT_ID", "").strip()
TARGET = os.getenv("LIVE_TEST_USERNAME", "nasa").strip()


@unittest.skipUnless(
    not live_skip_reason(*LIVE_ENV),
    live_skip_reason(*LIVE_ENV),
)
class LiveGraphTest(unittest.TestCase):
    """Hits the real Graph API. Run only with valid credentials."""

    def test_real_eligible_username(self) -> None:
        provider = GraphProvider(
            TOKEN,
            BUSINESS_ID,
            os.getenv("IG_API_VERSION", "v21.0"),
            os.getenv("IG_GRAPH_BASE", "https://graph.facebook.com"),
        )
        profile = asyncio.run(provider.fetch(TARGET))

        self.assertEqual(profile.username.lower(), TARGET.lower())
        self.assertEqual(profile.verification_status, "verified")
        self.assertEqual(
            profile.profile_url, f"https://www.instagram.com/{profile.username}/"
        )
        self.assertGreater(profile.retrieved_at, 0)
        self.assertEqual(profile.source, "instagram_business_discovery")


if __name__ == "__main__":
    unittest.main()
