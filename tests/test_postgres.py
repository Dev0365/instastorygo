from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

PG_URL = os.environ.get("TEST_DATABASE_URL", "")

TABLES = ("metric_snapshots", "media_items", "oauth_tokens", "oauth_states", "social_accounts",
          "subscription_orders", "subscriptions", "usage_counters", "competitor_snapshots",
          "competitor_accounts", "jobs", "payments", "collaborations", "applications",
          "campaigns", "brand_profiles", "creator_profiles", "audit", "sessions", "users",
          "notifications", "conversation_messages", "conversations", "mandates",
          "webhook_events")


@unittest.skipUnless(PG_URL, "set TEST_DATABASE_URL to run PostgreSQL tests")
class PostgresTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATABASE_URL"] = PG_URL
        from app.accounts import AccountStore
        from app.billing import SubscriptionStore
        from app.competitors import CompetitorStore
        from app.conversations import ConversationStore
        from app.db import connect
        from app.notifications import NotificationStore
        from app.evidence import EvidenceStore
        from app.jobs import JobsStore
        from app.market import MarketStore
        from app.social import SocialStore

        cls.stores = {"accounts": AccountStore, "market": MarketStore, "evidence": EvidenceStore,
                      "social": SocialStore, "billing": SubscriptionStore,
                      "competitors": CompetitorStore, "jobs": JobsStore,
                      "notifications": NotificationStore, "conversations": ConversationStore}
        cls.tmp = tempfile.mkdtemp()
        cls.conn = connect(Path(cls.tmp) / "unused.db")
        for table in TABLES:
            try:
                cls.conn.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
            except Exception:
                pass
        cls.conn.commit()
        cls.init_stores()

    @classmethod
    def init_stores(cls):
        for name, factory in cls.stores.items():
            setattr(cls, name, factory(Path(cls.tmp) / f"{name}.db"))

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("DATABASE_URL", None)

    def test_every_store_initialises_twice_without_error(self):
        self.init_stores()

    def test_full_marketplace_flow(self):
        user = self.accounts.create_user(f"pg{time.time()}@example.com", "password123",
                                         "brand", "PG Brand")
        brand = self.market.upsert_brand(user["id"], brand_name="Acme", category="Beauty")
        campaign = self.market.create_campaign(brand["id"], title="Launch", description="d",
                                               budget_cents=500000, category="Beauty",
                                               deliverables="1 reel", starts_at="2026-12-10",
                                               ends_at="2026-12-20")
        self.assertEqual(campaign["brand_id"], brand["id"])
        self.assertEqual(self.market.campaigns_for_brand(brand["id"])[0]["id"], campaign["id"])

    def test_foreign_keys_are_enforced(self):
        with self.assertRaises(Exception):
            self.market.upsert_brand(999999, brand_name="Ghost", category="Beauty")

    def test_evidence_roundtrip_and_tenant_filter(self):
        now = int(time.time())
        self.evidence.record("creator", 501, "followers", 1000, "API_VERIFIED", now - 60, ref="ig")
        self.evidence.record("creator", 501, "followers", 1100, "API_VERIFIED", now, ref="ig")
        self.evidence.record("creator", 502, "followers", 5000, "API_VERIFIED", now)
        change = self.evidence.change("creator", 501, "followers")
        self.assertEqual(change["delta"], 100)
        self.assertIsNone(self.evidence.change("creator", 503, "followers"))

    def test_concurrent_inserts(self):
        errors = []

        def worker(n):
            try:
                self.evidence.record("creator", 900 + n, "followers", n, "API_VERIFIED")
            except Exception as exc:  # surfaced below
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(self.evidence.coverage("creator", 900)["followers"]["samples"], 1)

    def test_jobs_claim_once_across_connections(self):
        from app.jobs import JobsStore
        self.assertTrue(self.jobs.enqueue("sync_account", f"pg-{time.time()}"))
        first = self.jobs.claim()
        second = self.jobs.claim()
        self.assertIsNotNone(first)
        self.assertIsNone(second)

    def test_column_migration_preserves_existing_rows(self):
        from app.db import ensure_column
        self.conn.execute("DROP TABLE IF EXISTS migration_probe")
        self.conn.execute("CREATE TABLE migration_probe (id SERIAL PRIMARY KEY, name TEXT)")
        self.conn.execute("INSERT INTO migration_probe(name) VALUES('keep me')")
        self.conn.commit()
        added = ensure_column(self.conn, "migration_probe", "note", "TEXT DEFAULT 'none'")
        self.assertTrue(added)
        self.assertFalse(ensure_column(self.conn, "migration_probe", "note", "TEXT DEFAULT 'none'"))
        row = self.conn.execute("SELECT name, note FROM migration_probe").fetchone()
        self.assertEqual(row["name"], "keep me")
        self.conn.execute("DROP TABLE migration_probe")
        self.conn.commit()

    def test_unicode_and_audit_roundtrip(self):
        user = self.accounts.create_user(f"uni{time.time()}@example.com", "password123",
                                         "creator", "Ünïcode Ñame")
        self.market.audit(user["id"], "test_event", "user", user["id"],
                          {"note": "emoji ✅ and 日本語"})
        entry = self.market.audit_log(1)[0]
        self.assertIn("日本語", json.loads(entry["meta"])["note"])
        self.assertEqual(self.accounts.by_email(user["email"])["name"], "Ünïcode Ñame")

    def test_concurrent_job_claims_are_unique(self):
        from app.jobs import JobsStore
        stamp = time.time()
        keys = [f"pg-conc-{stamp}-{i}" for i in range(8)]
        for key in keys:
            self.jobs.enqueue("subscription_expiry", key)
        claimed, lock = [], threading.Lock()

        def worker():
            while True:
                job = self.jobs.claim()
                if job is None or job["dedupe_key"] not in keys:
                    return
                with lock:
                    claimed.append(job["id"])

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(claimed), len(set(claimed)))
        self.assertEqual(len(set(claimed)), 8)

    def test_webhook_event_dedupe(self):
        event = f"evt_pg_{time.time()}"
        self.assertTrue(self.billing.claim_event(event))
        self.assertFalse(self.billing.claim_event(event))

    def test_order_expiry_on_postgres(self):
        self.billing.record_order(f"order_stale_{time.time()}", "creator", 701,
                                  "creator_pro", 99900)
        expired = self.billing.expire_orders(now=int(time.time()) + 48 * 3600)
        self.assertGreaterEqual(expired, 1)

    def test_subscription_activation_is_persistent(self):
        self.billing.record_order(f"order_pg_{time.time()}", "creator", 601, "creator_pro", 99900)
        order = self.billing.orders_for("creator", 601)[0]
        self.billing.mark_paid(order["order_id"], "pay_pg")
        self.assertEqual(self.billing.current("creator", 601)["plan"], "creator_pro")


    def test_notification_dedupe_is_per_owner(self):
        stamp = f"pg-note-{time.time()}"
        self.assertTrue(self.notifications.add("creator", 801, "renewal", "Soon", "", "", stamp))
        self.assertFalse(self.notifications.add("creator", 801, "renewal", "Soon", "", "", stamp))
        self.assertTrue(self.notifications.add("creator", 802, "renewal", "Soon", "", "", stamp))
        self.assertEqual(self.notifications.unread_count("creator", 801), 1)
        self.assertEqual(self.notifications.unread_count("creator", 802), 1)
        entry = self.notifications.list("creator", 801)[0]
        self.assertFalse(self.notifications.mark_read(entry["id"], "creator", 802))
        self.assertTrue(self.notifications.mark_read(entry["id"], "creator", 801))

    def test_conversations_are_isolated_and_cascade_on_delete(self):
        conversation = self.conversations.create("creator", 811, "creator", "PG thread")
        self.conversations.add_message(conversation["id"], "user", "hello")
        self.conversations.add_message(conversation["id"], "assistant", "hi", "llm")
        self.assertIsNone(self.conversations.get(conversation["id"], "creator", 812))
        self.assertIsNone(self.conversations.get(conversation["id"], "brand", 811))
        self.assertEqual(len(self.conversations.history(conversation["id"])), 2)
        self.assertFalse(self.conversations.delete(conversation["id"], "creator", 812))
        self.assertTrue(self.conversations.delete(conversation["id"], "creator", 811))
        self.assertEqual(self.conversations.messages(conversation["id"]), [])

    def test_mandate_lifecycle_persists(self):
        stamp = f"sub_pg_{time.time()}"
        self.billing.create_mandate("creator", 821, "creator_pro", stamp, 12)
        self.assertEqual(self.billing.mandate("creator", 821)["status"], "CREATED")
        end = int(time.time()) + 30 * 86400
        self.billing.update_mandate(stamp, event="subscription.activated", status="ACTIVE",
                                    paid_count=1, current_end=end)
        self.billing.activate_until("creator", 821, "creator_pro", end)
        mandate = self.billing.mandate("creator", 821)
        self.assertEqual(mandate["paid_count"], 1)
        self.assertEqual(int(self.billing.current("creator", 821)["expires_at"]), end)
        self.billing.revoke("creator", 821)
        self.assertEqual(self.billing.current("creator", 821)["status"], "CANCELLED")
        self.assertEqual(self.billing.entitlement("creator", 821)["plan"], "creator_free")

    def test_concurrent_webhook_claims_only_once(self):
        event = f"evt_pg_concurrent_{time.time()}"
        results: list[bool] = []
        lock = threading.Lock()

        def worker():
            try:
                claimed = self.billing.claim_event(event)
            except Exception:
                claimed = False
            with lock:
                results.append(claimed)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sum(1 for value in results if value), 1)

    def test_session_tokens_are_stored_as_digests(self):
        import hashlib
        user = self.accounts.create_user(f"pg-session-{time.time()}@example.com",
                                         "password123", "creator", "Session")
        token = self.accounts.create_session(user["id"])
        row = self.conn.execute("SELECT token FROM sessions WHERE user_id=?",
                                (user["id"],)).fetchone()
        self.assertNotEqual(row["token"], token)
        self.assertEqual(row["token"], hashlib.sha256(token.encode()).hexdigest())
        self.assertIsNotNone(self.accounts.session_user(token))
        self.accounts.delete_session(token)
        self.assertIsNone(self.accounts.session_user(token))

    def test_campaigns_are_not_visible_across_brands(self):
        first = self.accounts.create_user(f"pg-brand-a-{time.time()}@example.com",
                                          "password123", "brand", "A")
        second = self.accounts.create_user(f"pg-brand-b-{time.time()}@example.com",
                                           "password123", "brand", "B")
        brand_a = self.market.upsert_brand(first["id"], brand_name="A", category="Beauty")
        brand_b = self.market.upsert_brand(second["id"], brand_name="B", category="Beauty")
        self.market.create_campaign(brand_a["id"], title="Only A", description="d",
                                    budget_cents=100000, category="Beauty",
                                    deliverables="1 reel", starts_at="2026-12-10",
                                    ends_at="2026-12-20")
        self.assertEqual(len(self.market.campaigns_for_brand(brand_a["id"])), 1)
        self.assertEqual(len(self.market.campaigns_for_brand(brand_b["id"])), 0)

    def test_key_indexes_exist(self):
        rows = self.conn.execute(
            "SELECT indexname FROM pg_indexes WHERE schemaname='public'").fetchall()
        names = {row["indexname"] for row in rows}
        for expected in ("idx_notifications_dedupe", "idx_conversations_owner",
                         "idx_messages_conversation", "idx_mandates_owner"):
            self.assertIn(expected, names)
