from __future__ import annotations

import hashlib
import hmac
import os
from typing import Any

DEFAULT_BASE = "https://api.razorpay.com/v1"


def base_url() -> str:
    """Overridable so tests and sandbox runs can point at a controlled server."""
    return os.environ.get("RAZORPAY_BASE_URL", DEFAULT_BASE).rstrip("/")


class GatewayError(RuntimeError):
    pass


class NotConfigured(GatewayError):
    pass


def credentials() -> tuple[str, str]:
    return (os.environ.get("RAZORPAY_KEY_ID", "").strip(),
            os.environ.get("RAZORPAY_KEY_SECRET", "").strip())


def webhook_secret() -> str:
    return os.environ.get("RAZORPAY_WEBHOOK_SECRET", "").strip()


def configured() -> bool:
    key_id, key_secret = credentials()
    return bool(key_id and key_secret)


def sign(payload: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()


def verify_signature(payload: bytes, signature: str, secret: str) -> bool:
    if not secret or not signature:
        return False
    return hmac.compare_digest(sign(payload, secret), signature.strip())


def verify_checkout(order_id: str, payment_id: str, signature: str) -> bool:
    _, secret = credentials()
    if not secret:
        return False
    expected = hmac.new(secret.encode(), f"{order_id}|{payment_id}".encode(),
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_webhook(body: bytes, signature: str) -> bool:
    secret = webhook_secret()
    if not secret:
        return False
    return verify_signature(body, signature, secret)


def _auth() -> tuple[str, str]:
    key_id, key_secret = credentials()
    if not (key_id and key_secret):
        raise NotConfigured("Razorpay keys are not configured")
    return key_id, key_secret


def _call(method: str, path: str, payload: dict[str, Any] | None = None,
          client: Any = None) -> dict[str, Any]:
    key_id, key_secret = _auth()
    try:
        if client is None:
            import httpx
            with httpx.Client(timeout=30) as http:
                response = http.request(method, f"{base_url()}{path}", json=payload,
                                        auth=(key_id, key_secret))
        else:
            response = getattr(client, method.lower())(f"{base_url()}{path}", json=payload,
                                                      auth=(key_id, key_secret))
    except GatewayError:
        raise
    except Exception as exc:
        raise GatewayError(f"provider unreachable: {type(exc).__name__}") from exc
    if response.status_code >= 400:
        raise GatewayError(f"{path} failed: {response.status_code}")
    return response.json()


def plan_id_for(plan: str) -> str:
    """Razorpay plan ids are created in the dashboard and mapped through the environment."""
    import json
    raw = os.environ.get("RAZORPAY_PLAN_IDS", "").strip()
    if not raw:
        return ""
    try:
        mapping = json.loads(raw)
    except ValueError:
        raise NotConfigured("RAZORPAY_PLAN_IDS is not valid JSON")
    value = mapping.get(plan)
    return str(value).strip() if value else ""


def create_order(amount_paise: int, receipt: str, notes: dict[str, str] | None = None,
                 client: Any = None) -> dict[str, Any]:
    if amount_paise < 100:
        raise GatewayError("amount must be at least 100 paise")
    return _call("POST", "/orders", {"amount": int(amount_paise), "currency": "INR",
                                     "receipt": receipt[:40], "notes": notes or {}}, client)


def fetch_payment(payment_id: str, client: Any = None) -> dict[str, Any]:
    return _call("GET", f"/payments/{payment_id}", None, client)


def refund(payment_id: str, amount_paise: int | None = None,
           client: Any = None) -> dict[str, Any]:
    return _call("POST", f"/payments/{payment_id}/refund",
                 {"amount": amount_paise} if amount_paise else {}, client)


def create_plan(amount_paise: int, name: str, period: str = "monthly",
                interval: int = 1, client: Any = None) -> dict[str, Any]:
    return _call("POST", "/plans", {"period": period, "interval": interval,
                                    "item": {"name": name[:100], "amount": int(amount_paise),
                                             "currency": "INR"}}, client)


def create_subscription(plan_id: str, total_count: int = 12, quantity: int = 1,
                        notes: dict[str, str] | None = None, client: Any = None) -> dict[str, Any]:
    if not plan_id:
        raise NotConfigured("no Razorpay plan id mapped for this plan")
    return _call("POST", "/subscriptions", {"plan_id": plan_id, "total_count": int(total_count),
                                            "quantity": int(quantity), "customer_notify": 1,
                                            "notes": notes or {}}, client)


def fetch_subscription(subscription_id: str, client: Any = None) -> dict[str, Any]:
    return _call("GET", f"/subscriptions/{subscription_id}", None, client)


def cancel_subscription(subscription_id: str, at_period_end: bool = False,
                        client: Any = None) -> dict[str, Any]:
    return _call("POST", f"/subscriptions/{subscription_id}/cancel",
                 {"cancel_at_cycle_end": 1 if at_period_end else 0}, client)
