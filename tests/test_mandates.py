from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from app import payments_gateway as gateway
from app import webapp

KEY_ID, KEY_SECRET, HOOK_SECRET = "rzp_test_id", "rzp_test_secret", "whsec_mandate"


class MandateStub(BaseHTTPRequestHandler):
    fail_create = False
    create_calls = 0
    cancel_calls = 0
    counter = 0
    last_payload: dict = {}

    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path.endswith("/plans"):
            return self._send(200, {"id": "plan_stub", "item": body.get("item", {})})
        if self.path.endswith("/subscriptions"):
            MandateStub.create_calls += 1
            MandateStub.last_payload = body
            if MandateStub.fail_create:
                return self._send(500, {"error": "provider down"})
            MandateStub.counter += 1
            return self._send(200, {"id": f"sub_{MandateStub.counter}", "status": "created",
                                    "total_count": body.get("total_count", 12)})
        if "/subscriptions/" in self.path and self.path.endswith("/cancel"):
            MandateStub.cancel_calls += 1
            return self._send(200, {"id": "sub_cancelled", "status": "cancelled"})
        return self._send(404, {"error": "not found"})

    def do_GET(self):
        if "/subscriptions/" in self.path:
            return self._send(200, {"id": self.path.rsplit("/", 1)[-1], "status": "active",
                                    "current_end": int(time.time()) + 30 * 86400})
        return self._send(404, {"error": "not found"})


def csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


class MandateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MandateStub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env = {k: os.environ.get(k) for k in
                    ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
                     "RAZORPAY_BASE_URL", "RAZORPAY_PLAN_IDS")}
        os.environ.update({"RAZORPAY_KEY_ID": KEY_ID, "RAZORPAY_KEY_SECRET": KEY_SECRET,
                           "RAZORPAY_WEBHOOK_SECRET": HOOK_SECRET,
                           "RAZORPAY_BASE_URL": cls.base,
                           "RAZORPAY_PLAN_IDS": json.dumps({"creator_pro": "plan_stub"})})
        webapp.init(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        for key, value in cls._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.server.shutdown()
        cls.server.server_close()
        webapp.close_stores()
        cls.tmp.cleanup()

    def setUp(self):
        MandateStub.fail_create = False

    def creator(self, email, username):
        owner = webapp.accounts.create_user(email, "password123", "creator", username)
        creator = webapp.market.upsert_creator(owner["id"], ig_username=username,
                                               display_name=username, category="Tech")
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        token = csrf(client.get("/login").text)
        client.post("/login", data={"email": email, "password": "password123", "csrf": token},
                    follow_redirects=False)
        return creator, client

    def create_mandate(self, client):
        token = csrf(client.get("/app/subscription").text)
        page = client.post("/app/subscription/mandate",
                           data={"plan": "creator_pro", "csrf": token})
        self.assertEqual(page.status_code, 200, page.text[:300])
        match = re.search(r"sub_\d+", page.text)
        return page, (match.group(0) if match else "")

    def webhook(self, event, subscription_id, event_id=None, signed=True, payment=None,
                **fields):
        payload = {"subscription": {"entity": {
            "id": subscription_id, "status": "active", "paid_count": 1, "total_count": 12,
            **fields}}}
        if payment:
            payload["payment"] = {"entity": payment}
        body = json.dumps({"event": event, "payload": payload}).encode()
        headers = {"X-Razorpay-Event-Id": event_id or f"evt_{time.time()}_{subscription_id}"}
        if signed:
            headers["X-Razorpay-Signature"] = gateway.sign(body, HOOK_SECRET)
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        return client.post("/webhooks/razorpay", content=body, headers=headers)

    def test_without_keys_nothing_is_created(self):
        saved = (os.environ.pop("RAZORPAY_KEY_ID"), os.environ.pop("RAZORPAY_KEY_SECRET"))
        try:
            creator, client = self.creator("m-nokey@example.com", "mnokey")
            before = MandateStub.create_calls
            page, _ = self.create_mandate(client)
            self.assertIn("not configured", page.text)
            self.assertIsNone(webapp.billing.mandate("creator", creator["id"]))
            self.assertEqual(MandateStub.create_calls, before)
        finally:
            os.environ["RAZORPAY_KEY_ID"], os.environ["RAZORPAY_KEY_SECRET"] = saved

    def test_without_plan_mapping_nothing_is_created(self):
        saved = os.environ.get("RAZORPAY_PLAN_IDS")
        os.environ["RAZORPAY_PLAN_IDS"] = "{}"
        try:
            creator, client = self.creator("m-nomap@example.com", "mnomap")
            before = MandateStub.create_calls
            page, _ = self.create_mandate(client)
            self.assertIn("No Razorpay plan id", page.text)
            self.assertIsNone(webapp.billing.mandate("creator", creator["id"]))
            self.assertEqual(MandateStub.create_calls, before)
        finally:
            os.environ["RAZORPAY_PLAN_IDS"] = saved

    def test_provider_failure_creates_no_mandate(self):
        MandateStub.fail_create = True
        creator, client = self.creator("m-fail@example.com", "mfail")
        page, _ = self.create_mandate(client)
        self.assertIn("refused", page.text)
        self.assertIsNone(webapp.billing.mandate("creator", creator["id"]))

    def test_creation_does_not_activate_plan(self):
        creator, client = self.creator("m-create@example.com", "mcreate")
        page, subscription_id = self.create_mandate(client)
        self.assertTrue(subscription_id)
        mandate = webapp.billing.mandate("creator", creator["id"])
        self.assertEqual(mandate["status"], "CREATED")
        self.assertEqual(mandate["subscription_id"], subscription_id)
        self.assertEqual(webapp.billing.entitlement("creator", creator["id"])["plan"],
                         "creator_free")
        self.assertEqual(MandateStub.last_payload.get("total_count"), 12)

    def test_second_mandate_is_refused(self):
        creator, client = self.creator("m-dupe@example.com", "mdupe")
        _, first_id = self.create_mandate(client)
        before = MandateStub.create_calls
        page, _ = self.create_mandate(client)
        self.assertIn("already exists", page.text)
        self.assertEqual(MandateStub.create_calls, before)
        self.assertEqual(webapp.billing.mandate("creator", creator["id"])["subscription_id"],
                         first_id)

    def test_activated_webhook_activates_until_current_end(self):
        creator, client = self.creator("m-active@example.com", "mactive")
        _, subscription_id = self.create_mandate(client)
        current_end = int(time.time()) + 29 * 86400
        response = self.webhook("subscription.activated", subscription_id,
                                current_end=current_end, paid_count=1)
        self.assertEqual(response.status_code, 200)
        subscription = webapp.billing.current("creator", creator["id"])
        self.assertEqual(subscription["status"], "ACTIVE")
        self.assertEqual(int(subscription["expires_at"]), current_end)
        mandate = webapp.billing.mandate("creator", creator["id"])
        self.assertEqual(mandate["status"], "ACTIVE")
        kinds = [n["kind"] for n in webapp.notifications.list("creator", creator["id"], 20)]
        self.assertIn("subscription", kinds)

    def test_unsigned_webhook_changes_nothing(self):
        creator, client = self.creator("m-unsigned@example.com", "munsigned")
        _, subscription_id = self.create_mandate(client)
        response = self.webhook("subscription.activated", subscription_id, signed=False,
                                current_end=int(time.time()) + 86400)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(webapp.billing.entitlement("creator", creator["id"])["plan"],
                         "creator_free")
        self.assertEqual(webapp.billing.mandate("creator", creator["id"])["status"], "CREATED")

    def test_replayed_activation_is_ignored(self):
        creator, client = self.creator("m-replay@example.com", "mreplay")
        _, subscription_id = self.create_mandate(client)
        current_end = int(time.time()) + 20 * 86400
        first = self.webhook("subscription.activated", subscription_id, event_id="evt_replay_1",
                             current_end=current_end)
        second = self.webhook("subscription.activated", subscription_id, event_id="evt_replay_1",
                              current_end=current_end)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        notes = [n for n in webapp.notifications.list("creator", creator["id"], 50)
                 if n["kind"] == "subscription"]
        self.assertEqual(len(notes), 1)

    def test_charge_extends_access(self):
        creator, client = self.creator("m-charge@example.com", "mcharge")
        _, subscription_id = self.create_mandate(client)
        self.webhook("subscription.activated", subscription_id,
                     current_end=int(time.time()) + 30 * 86400)
        new_end = int(time.time()) + 60 * 86400
        response = self.webhook("subscription.charged", subscription_id, current_end=new_end,
                                paid_count=2, payment={"id": "pay_charge_1"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(int(webapp.billing.current("creator", creator["id"])["expires_at"]),
                         new_end)
        mandate = webapp.billing.mandate("creator", creator["id"])
        self.assertEqual(mandate["paid_count"], 2)
        self.assertEqual(mandate["last_payment_id"], "pay_charge_1")

    def test_halted_mandate_revokes_plan(self):
        creator, client = self.creator("m-halt@example.com", "mhalt")
        _, subscription_id = self.create_mandate(client)
        self.webhook("subscription.activated", subscription_id,
                     current_end=int(time.time()) + 30 * 86400)
        response = self.webhook("subscription.halted", subscription_id)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(webapp.billing.mandate("creator", creator["id"])["status"], "HALTED")
        self.assertEqual(webapp.billing.current("creator", creator["id"])["status"], "CANCELLED")
        self.assertEqual(webapp.billing.entitlement("creator", creator["id"])["plan"],
                         "creator_free")

    def test_cancel_calls_provider_before_state_change(self):
        creator, client = self.creator("m-cancel@example.com", "mcancel")
        _, subscription_id = self.create_mandate(client)
        self.webhook("subscription.activated", subscription_id,
                     current_end=int(time.time()) + 30 * 86400)
        before = MandateStub.cancel_calls
        token = csrf(client.get("/app/subscription").text)
        client.post("/app/subscription/mandate/cancel", data={"csrf": token},
                    follow_redirects=False)
        self.assertEqual(MandateStub.cancel_calls, before + 1)
        self.assertEqual(webapp.billing.mandate("creator", creator["id"])["status"], "CANCELLED")
        self.assertEqual(webapp.billing.current("creator", creator["id"])["status"], "CANCELLED")

    def test_forged_checkout_signature_does_not_activate(self):
        creator, client = self.creator("m-forged@example.com", "mforged")
        webapp.billing.record_order("order_forged", "creator", creator["id"],
                                    "creator_pro", 99900)
        token = csrf(client.get("/app/subscription").text)
        response = client.post("/app/subscription/verify", data={
            "razorpay_order_id": "order_forged", "razorpay_payment_id": "pay_forged",
            "razorpay_signature": "deadbeef", "csrf": token})
        self.assertIn("could not be verified", response.text)
        self.assertEqual(webapp.billing.entitlement("creator", creator["id"])["plan"],
                         "creator_free")
        self.assertEqual(webapp.billing.order("order_forged")["status"], "FAILED")
