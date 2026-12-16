from __future__ import annotations

import json
import re
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import webapp
from app.notifications import NotificationStore


def csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


class NotificationStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = NotificationStore(Path(self.tmp.name) / "n.db")
        self.addCleanup(self.store.close)

    def test_dedupe_and_tenant_scoping(self):
        self.assertTrue(self.store.add("creator", 1, "renewal", "Soon", "body", "", "k1"))
        self.assertFalse(self.store.add("creator", 1, "renewal", "Soon", "body", "", "k1"))
        self.assertTrue(self.store.add("creator", 2, "renewal", "Soon", "body", "", "k1"))
        self.assertEqual(self.store.unread_count("creator", 1), 1)
        self.assertEqual(self.store.unread_count("creator", 2), 1)
        entry = self.store.list("creator", 1)[0]
        self.assertFalse(self.store.mark_read(entry["id"], "creator", 2))
        self.assertTrue(self.store.mark_read(entry["id"], "creator", 1))
        self.assertEqual(self.store.unread_count("creator", 1), 0)

    def test_mark_all_read_is_scoped(self):
        self.store.add("creator", 1, "renewal", "A", "", "", "a")
        self.store.add("creator", 1, "renewal", "B", "", "", "b")
        self.store.add("creator", 2, "renewal", "C", "", "", "c")
        self.assertEqual(self.store.mark_all_read("creator", 1), 2)
        self.assertEqual(self.store.unread_count("creator", 1), 0)
        self.assertEqual(self.store.unread_count("creator", 2), 1)


class NotificationJobTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        webapp.init(Path(cls.tmp.name))
        cls.owner = webapp.accounts.create_user("notify@example.com", "password123",
                                                "creator", "Notify")
        cls.creator = webapp.market.upsert_creator(cls.owner["id"], ig_username="notifyuser",
                                                   display_name="Notify", category="Tech")

    @classmethod
    def tearDownClass(cls):
        webapp.close_stores()
        cls.tmp.cleanup()

    def setUp(self):
        webapp.billing.record_order(f"order_{time.time()}", "creator", self.creator["id"],
                                    "creator_pro", 99900)
        webapp.billing.assign("creator", self.creator["id"], "creator_pro")
        webapp.billing.set_expiry("creator", self.creator["id"], int(time.time()) + 2 * 86400)

    def test_reminder_is_created_once_per_period(self):
        first = webapp.dispatch_renewal_reminders()
        self.assertGreaterEqual(first, 1)
        second = webapp.dispatch_renewal_reminders()
        self.assertEqual(second, 0)
        entries = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                   if e["kind"] == "renewal"]
        self.assertEqual(len(entries), 1)
        self.assertIn("expires", entries[0]["title"].lower())
        self.assertIn("creator_pro", entries[0]["body"])

    def test_expiry_job_notifies_and_downgrades(self):
        webapp.billing.set_expiry("creator", self.creator["id"], int(time.time()) - 60)
        webapp.run_job({"kind": "subscription_expiry", "payload": json.dumps({})})
        self.assertEqual(webapp.billing.current("creator", self.creator["id"])["status"],
                         "EXPIRED")
        entries = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                   if e["kind"] == "expired"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(webapp.billing.entitlement("creator", self.creator["id"])["plan"],
                         "creator_free")

    def test_payment_receipt_is_deduplicated(self):
        order_id = f"order_receipt_{time.time()}"
        webapp.billing.record_order(order_id, "creator", self.creator["id"],
                                    "creator_pro", 99900)
        webapp.billing.mark_paid(order_id, "pay_receipt")
        webapp.notify_payment(order_id)
        webapp.notify_payment(order_id)
        entries = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                   if e["kind"] == "payment"]
        self.assertEqual(len(entries), 1)


class NotificationHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        webapp.init(Path(cls.tmp.name))
        cls.creator_owner = webapp.accounts.create_user("page-a@example.com", "password123",
                                                        "creator", "Page A")
        cls.creator = webapp.market.upsert_creator(cls.creator_owner["id"],
                                                   ig_username="pagea", display_name="Page A",
                                                   category="Tech")
        cls.other_owner = webapp.accounts.create_user("page-b@example.com", "password123",
                                                      "creator", "Page B")
        cls.other = webapp.market.upsert_creator(cls.other_owner["id"], ig_username="pageb",
                                                 display_name="Page B", category="Tech")

    @classmethod
    def tearDownClass(cls):
        webapp.close_stores()
        cls.tmp.cleanup()

    def login(self, email):
        client = TestClient(webapp._web().app)
        self.addCleanup(client.close)
        token = csrf(client.get("/login").text)
        client.post("/login", data={"email": email, "password": "password123", "csrf": token},
                    follow_redirects=False)
        return client

    def test_page_lists_and_marks_read(self):
        webapp.notifications.add("creator", self.creator["id"], "renewal", "Renew soon",
                                 "Body text", "/app/subscription",
                                 f"page-test:{time.time()}")
        client = self.login("page-a@example.com")
        page = client.get("/app/notifications").text
        self.assertIn("Renew soon", page)
        entry = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                 if e["title"] == "Renew soon"][0]
        token = csrf(page)
        client.post(f"/app/notifications/{entry['id']}/read", data={"csrf": token},
                    follow_redirects=False)
        refreshed = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                     if e["id"] == entry["id"]][0]
        self.assertIsNotNone(refreshed["read_at"])

    def test_cross_tenant_mark_read_is_refused(self):
        webapp.notifications.add("creator", self.creator["id"], "renewal", "Private note",
                                 "", "", f"cross:{time.time()}")
        entry = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                 if e["title"] == "Private note"][0]
        client = self.login("page-b@example.com")
        token = csrf(client.get("/app/notifications").text)
        client.post(f"/app/notifications/{entry['id']}/read", data={"csrf": token},
                    follow_redirects=False)
        self.assertIsNone(webapp.notifications.list("creator", self.creator["id"], 50)[0]["read_at"])
        self.assertNotIn("Private note", client.get("/app/notifications").text)

    def test_missing_csrf_does_not_mark_read(self):
        webapp.notifications.add("creator", self.creator["id"], "renewal", "No csrf",
                                 "", "", f"nocsrf:{time.time()}")
        entry = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                 if e["title"] == "No csrf"][0]
        client = self.login("page-a@example.com")
        client.post(f"/app/notifications/{entry['id']}/read", data={}, follow_redirects=False)
        refreshed = [e for e in webapp.notifications.list("creator", self.creator["id"], 50)
                     if e["id"] == entry["id"]][0]
        self.assertIsNone(refreshed["read_at"])
