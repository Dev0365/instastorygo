"""Resolve IG_BUSINESS_ACCOUNT_ID for the configured access token.

Usage:
    python scripts/graph_setup.py            # read IG_ACCESS_TOKEN from .env
    python scripts/graph_setup.py --write    # also save the id to .env
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import get_settings


def update_env(path: Path, key: str, value: str) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith(f"{key}="):
            lines[index] = f"{key}={value}"
            replaced = True
            break
    if not replaced:
        lines.append(f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token", help="override IG_ACCESS_TOKEN")
    parser.add_argument("--write", action="store_true", help="write the id to .env")
    args = parser.parse_args()

    settings = get_settings()
    token = (args.token or settings.ig_access_token).strip()
    if not token:
        print("No access token. Set IG_ACCESS_TOKEN in .env or pass --token.")
        return 1

    url = f"{settings.ig_graph_base}/{settings.ig_api_version}/me/accounts"
    try:
        response = httpx.get(
            url,
            params={
                "fields": "id,name,instagram_business_account{id,username}",
                "access_token": token,
            },
            timeout=settings.request_timeout,
        )
    except httpx.HTTPError as exc:
        print(f"Network error: {exc}")
        return 1

    try:
        payload = response.json()
    except ValueError:
        payload = {}

    if response.status_code != 200:
        error = (payload.get("error") or {}).get("message", "request failed")
        print(f"Graph API error: {error}")
        return 1

    pages = payload.get("data") or []
    if not pages:
        print("This token can read no Facebook Pages. Link a Page to a Business account.")
        return 1

    candidates: list[tuple[str, str, str]] = []
    print("Pages and linked Instagram accounts:\n")
    for page in pages:
        account = page.get("instagram_business_account") or {}
        ig_id = account.get("id")
        ig_name = account.get("username")
        print(f"  Page: {page.get('name')} ({page.get('id')})")
        if ig_id:
            print(f"    Instagram: @{ig_name or '?'} -> id {ig_id}")
            candidates.append((page.get("name") or "", ig_name or "", ig_id))
        else:
            print("    Instagram: none linked")

    if not candidates:
        print("\nNo Instagram Business/Creator account is linked to these Pages.")
        return 1

    if len(candidates) == 1:
        _, username, ig_id = candidates[0]
        print(f"\nUse IG_BUSINESS_ACCOUNT_ID={ig_id}  (@{username})")
        if args.write:
            update_env(ROOT / ".env", "IG_BUSINESS_ACCOUNT_ID", ig_id)
            print("Wrote IG_BUSINESS_ACCOUNT_ID to .env")
    else:
        print("\nMultiple accounts found. Pick one and set IG_BUSINESS_ACCOUNT_ID.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
