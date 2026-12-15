"""Report which Meta API the configured Instagram token can access.

The token is read from the environment (or .env) and is never printed.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx

from app.config import load_dotenv

load_dotenv(ROOT / ".env")
VERSION = os.getenv("IG_UNIFIED_VERSION") or os.getenv("IG_LOGIN_VERSION") or "v23.0"


def probe(url: str, token: str) -> tuple[int | None, dict]:
    try:
        with httpx.Client(timeout=15) as client:
            response = client.get(url, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError as exc:
        print(f"  network error: {type(exc).__name__}")
        return None, {}
    try:
        body = response.json()
    except ValueError:
        body = {}
    return response.status_code, body if isinstance(body, dict) else {}


def reason(body: dict) -> str:
    error = body.get("error")
    if isinstance(error, dict):
        return str(error.get("message") or "")[:160]
    return str(body.get("error_message") or "")[:160]


def main() -> int:
    unified = os.getenv("IG_UNIFIED_ACCESS_TOKEN", "").strip()
    login = os.getenv("IG_LOGIN_ACCESS_TOKEN", "").strip()
    token = unified or login
    if not token:
        print("No token found.")
        print("Add it to /workspace/project/.env or expose it as a deployment secret:")
        print("  IG_UNIFIED_ACCESS_TOKEN=<token>")
        return 2

    source = "IG_UNIFIED_ACCESS_TOKEN" if unified else "IG_LOGIN_ACCESS_TOKEN"
    print(f"source: {source} (length {len(token)}, value not shown)")

    status, body = probe(
        f"https://graph.instagram.com/{VERSION}/me"
        "?fields=user_id,username,account_type",
        token,
    )
    instagram_login = status == 200 and bool(body.get("username"))
    print(
        "graph.instagram.com /me:",
        status,
        f"@{body.get('username')} ({body.get('account_type')})"
        if instagram_login
        else reason(body),
    )

    status, body = probe(
        f"https://graph.facebook.com/{VERSION}/me/assigned_instagram_accounts"
        "?fields=id,username",
        token,
    )
    accounts = body.get("data") if status == 200 else None
    unified_ok = isinstance(accounts, list)
    print(
        "graph.facebook.com assigned accounts:",
        status,
        f"{len(accounts)} account(s)"
        + (": " + ", ".join("@" + str(a.get("username")) for a in accounts) if accounts else "")
        if unified_ok
        else reason(body),
    )

    status, body = probe(f"https://graph.facebook.com/{VERSION}/me?fields=id,name", token)
    facebook_user = status == 200 and bool(body.get("id"))
    print(
        "graph.facebook.com /me:",
        status,
        f"{body.get('name')} ({body.get('id')})" if facebook_user else reason(body),
    )

    print()
    if unified_ok:
        print("RESULT: valid Business Integration System User token.")
        print("Use: IG_UNIFIED_ACCESS_TOKEN with PROVIDER=unified_login.")
        if not accounts:
            print("Warning: no Instagram accounts are shared with this app yet.")
        return 0
    if instagram_login:
        print("RESULT: valid Instagram User token (Instagram Login, not Unified Login).")
        print("Use: IG_LOGIN_ACCESS_TOKEN with PROVIDER=instagram_login.")
        return 0
    if facebook_user:
        print("RESULT: valid Facebook User token.")
        print("Use: IG_ACCESS_TOKEN with IG_BUSINESS_ACCOUNT_ID for Business Discovery.")
        return 0
    print("RESULT: the token was rejected by all three endpoints.")
    print("Check that it is not expired, that the app is live, and that the")
    print("account has an app role (Instagram Tester or equivalent).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
