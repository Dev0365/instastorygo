from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from app import payments_gateway as gateway
from app import webapp

KEY_ID, KEY_SECRET, HOOK_SECRET = "rzp_test_id", "rzp_test_secret", "whsec_test"


class RazorpayStub(BaseHTTPRequestHandler):
    payment_status = "captured"
    payment_order = "order_test"
    last_order = "order_test"
    refund_calls = 0
    order_calls = 0

    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _authorised(self):
        expected = "Basic " + base64.b64encode(f"{KEY_ID}:{KEY_SECRET}".encode()).decode()
        return self.headers.get("Authorization") == expected

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        if not self._authorised():
            return self._send(401, {"error": "unauthorised"})
        if self.path.endswith("/orders"):
            RazorpayStub.order_calls += 1
            order_id = f"order_{RazorpayStub.order_calls}"
            RazorpayStub.last_order = order_id
            return self._send(200, {"id": order_id, "amount": body.get("amount"),
                                    "currency": "INR", "status": "created"})
        if self.path.endswith("/refund"):
            RazorpayStub.refund_calls += 1
            return self._send(200, {"id": "rfnd_test", "status": "processed"})
        return self._send(404, {"error": "not found"})

    def do_GET(self):
        if not self._authorised():
            return self._send(401, {"error": "unauthorised"})
        if "/payments/" in self.path:
            return self._send(200, {"id": self.path.rsplit("/", 1)[-1],
                                    "order_id": RazorpayStub.last_order,
                                    "status": RazorpayStub.payment_status,
                                    "amount": 99900})
        return self._send(404, {"error": "not found"})


def checkout_signature(order_id, payment_id):
    return hmac.new(KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode(),
                    hashlib.sha256).hexdigest()


class PaymentHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), RazorpayStub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env = {k: os.environ.get(k) for k in
                    ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET",
                     "RAZORPAY_BASE_URL")}
        os.environ.update({"RAZORPAY_KEY_ID": KEY_ID, "RAZORPAY_KEY_SECRET": KEY_SECRET,
                           "RAZORPAY_WEBHOOK_SECRET": HOOK_SECRET,
                           "RAZORPAY_BASE_URL": cls.base})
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
        RazorpayStub.payment_status = "captured"
        RazorpayStub.payment_order = "order_test"

    def _signup(self, email, role="creator"):
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        token = re.search(r'name="csrf" value="([^"]+)"',
                          client.get(f"/signup?role={role}").text).group(1)
        client.post("/signup", data={"name": email, "email": email, "password": "password123",
                                     "role": role, "csrf": token}, follow_redirects=False)
        return client

    def _profile(self, client, username):
        token = re.search(r'name="csrf" value="([^"]+)"',
                          client.get("/app/creator/profile").text).group(1)
        client.post("/app/creator/profile", data={"ig_username": username,
                                                  "display_name": username, "category": "Tech",
                                                  "followers": "1000", "csrf": token},
                    follow_redirects=False)

    def _start_order(self, client):
        csrf = re.search(r'name="csrf" value="([^"]+)"',
                         client.get("/app/subscription").text).group(1)
        page = client.post("/app/subscription", data={"plan": "creator_pro", "csrf": csrf})
        self.assertEqual(page.status_code, 200)
        order_id = re.search(r"order_\d+", page.text).group(0)
        return csrf, order_id

    def test_order_creation_calls_provider(self):
        before = RazorpayStub.order_calls
        order = gateway.create_order(99900, "receipt-1", {"plan": "creator_pro"})
        self.assertTrue(order["id"].startswith("order_"))
        self.assertEqual(RazorpayStub.order_calls, before + 1)

    def test_verify_activates_only_when_provider_confirms(self):
        client = self._signup("pay-ok@example.com")
        self._profile(client, "payok")
        csrf, order_id = self._start_order(client)
        response = client.post("/app/subscription/verify", data={
            "razorpay_order_id": order_id, "razorpay_payment_id": "pay_test",
            "razorpay_signature": checkout_signature(order_id, "pay_test"), "csrf": csrf},
            follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        creator = webapp.market.creator_by_user(webapp.accounts.by_email("pay-ok@example.com")["id"])
        self.assertEqual(webapp.billing.current("creator", creator["id"])["plan"], "creator_pro")

    def test_provider_failure_blocks_activation(self):
        RazorpayStub.payment_status = "failed"
        client = self._signup("pay-bad@example.com")
        self._profile(client, "paybad")
        csrf, order_id = self._start_order(client)
        response = client.post("/app/subscription/verify", data={
            "razorpay_order_id": order_id, "razorpay_payment_id": "pay_bad",
            "razorpay_signature": checkout_signature(order_id, "pay_bad"), "csrf": csrf})
        self.assertIn("unpaid", response.text)
        creator = webapp.market.creator_by_user(webapp.accounts.by_email("pay-bad@example.com")["id"])
        self.assertEqual(webapp.billing.current("creator", creator["id"])["plan"], "creator_free")

    def test_unreachable_provider_blocks_activation(self):
        os.environ["RAZORPAY_BASE_URL"] = "http://127.0.0.1:9/v1"
        try:
            client = self._signup("pay-down@example.com")
            self._profile(client, "paydown")
            csrf = re.search(r'name="csrf" value="([^"]+)"',
                             client.get("/app/subscription").text).group(1)
            webapp.billing.record_order("order_down", "creator",
                                        webapp.market.creator_by_user(
                                            webapp.accounts.by_email("pay-down@example.com")["id"])["id"],
                                        "creator_pro", 99900)
            response = client.post("/app/subscription/verify", data={
                "razorpay_order_id": "order_down", "razorpay_payment_id": "pay_down",
                "razorpay_signature": checkout_signature("order_down", "pay_down"), "csrf": csrf})
            self.assertIn("could not be confirmed", response.text)
            self.assertEqual(webapp.billing.order("order_down")["status"], "CREATED")
        finally:
            os.environ["RAZORPAY_BASE_URL"] = self.base

    def test_webhook_replay_is_ignored(self):
        creator = webapp.market.creator_by_user(
            webapp.accounts.by_email("pay-ok@example.com")["id"])
        webapp.billing.record_order("order_hook2", "creator", creator["id"], "creator_pro", 99900)
        body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {
            "id": "pay_hook2", "order_id": "order_hook2"}}}}).encode()
        headers = {"X-Razorpay-Signature": gateway.sign(body, HOOK_SECRET),
                   "X-Razorpay-Event-Id": "evt_hook2"}
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        first = client.post("/webhooks/razorpay", content=body, headers=headers)
        second = client.post("/webhooks/razorpay", content=body, headers=headers)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.json()["status"], "duplicate")
        self.assertEqual(webapp.billing.order("order_hook2")["status"], "PAID")

    def test_admin_refund_calls_provider_and_revokes_plan(self):
        webapp.accounts.create_user("admin-pay@example.com", "password123", "admin", "Admin")
        owner = webapp.accounts.create_user("refund-target@example.com", "password123",
                                           "creator", "Refund Target")
        creator = webapp.market.upsert_creator(owner["id"], ig_username="refundtarget",
                                               display_name="Refund Target", category="Tech")
        webapp.billing.record_order("order_refund", "creator", creator["id"], "creator_pro", 99900)
        webapp.billing.mark_paid("order_refund", "pay_refund")
        before = RazorpayStub.refund_calls
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text).group(1)
        client.post("/login", data={"email": "admin-pay@example.com", "password": "password123",
                                    "csrf": csrf}, follow_redirects=False)
        csrf = re.search(r'name="csrf" value="([^"]+)"', client.get("/admin/jobs").text).group(1)
        client.post("/admin/refund", data={"order_id": "order_refund", "csrf": csrf},
                    follow_redirects=False)
        self.assertEqual(RazorpayStub.refund_calls, before + 1)
        self.assertEqual(webapp.billing.order("order_refund")["status"], "REFUNDED")
        self.assertEqual(webapp.billing.current("creator", creator["id"])["status"], "CANCELLED")
