from __future__ import annotations

import asyncio
import os
import unittest
from pathlib import Path

from app.config import get_settings
from app.providers.instagram_login import InstagramLoginProvider
from app.tokens import TokenStore


@unittest.skipUnless(
    os.getenv("IG_LOGIN_ACCESS_TOKEN"), "IG_LOGIN_ACCESS_TOKEN is not set"
)
class LiveInstagramLoginTest(unittest.TestCase):
    """Hits graph.instagram.com with a real Instagram Login token."""

    def test_connected_account_profile(self) -> None:
        settings = get_settings()
        store = TokenStore(Path(settings.data_dir) / "instagram_login_live.db")
        try:
            provider = InstagramLoginProvider(
                settings.ig_login_app_id,
                settings.ig_login_app_secret,
                settings.ig_login_access_token,
                settings.ig_login_api_base,
                settings.ig_login_auth_base,
                settings.ig_login_version,
                settings.ig_login_redirect_uri,
                store,
                settings.request_timeout,
            )
            me = asyncio.run(provider.fetch_me())
            username = me["username"]
            profile = asyncio.run(provider.fetch(username))

            self.assertEqual(profile.username, username)
            self.assertEqual(profile.source, "instagram_login")
            self.assertEqual(
                profile.profile_url, f"https://www.instagram.com/{username}/"
            )
            self.assertEqual(profile.verification_status, "verified")
            self.assertIsNotNone(profile.retrieved_at)
            self.assertIn(me.get("account_type"), {"Business", "Media_Creator"})
        finally:
            store.close()


if __name__ == "__main__":
    unittest.main()
