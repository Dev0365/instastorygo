"""Fetch one real profile and print its provenance.

Usage:
    python scripts/verify_live.py nasa
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.providers.errors import ProfileError
from app.providers.registry import build_provider
from app.tokens import TokenStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username")
    args = parser.parse_args()

    settings = get_settings()
    token_store = TokenStore(Path(settings.data_dir) / "instagram_login.db")
    unified_token_store = TokenStore(Path(settings.data_dir) / "unified_login.db")
    provider = build_provider(settings, token_store, unified_token_store)
    if not provider.enabled:
        print("Not configured: set Instagram Login or Facebook Login credentials in .env.")
        return 1

    try:
        profile = asyncio.run(provider.fetch(args.username))
    except ProfileError as exc:
        print(f"{exc.code}: {exc.message}")
        return 1

    print(f"provider:            {provider.name}")
    print(f"username:            @{profile.username}")
    print(f"requested:           @{profile.requested_username}")
    print(f"verification:        {profile.verification_status}")
    print(f"profile_url:         {profile.profile_url}")
    print(f"source:              {profile.source}")
    print(f"retrieved_at:        {profile.retrieved_at}")
    print(f"followers:           {profile.followers}")
    print(f"posts_count:         {profile.posts_count}")
    print(f"posts returned:      {len(profile.posts)}")
    print(f"stories supported:   {profile.stories_supported}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
