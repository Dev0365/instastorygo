from __future__ import annotations

import os
import re
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import webapp


def csrf_from(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.clients = []
        cls._env = {k: os.environ.get(k) for k in
                    ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET")}
        for key in cls._env:
            os.environ.pop(key, None)
        webapp.init(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        for client in cls.clients:
            client.close()

        webapp.close_stores()

        for key, value in cls._env.items():
            if value is not None:
                os.environ[key] = value
        cls.tmp.cleanup()

    def signup(self, email: str, role: str) -> TestClient:
        client = TestClient(webapp._web().app)
        self.clients.append(client)
        token = csrf_from(client.get(f"/signup?role={role}").text)
        response = client.post("/signup", data={"name": email, "email": email,
                                                "password": "password123", "role": role,
                                                "csrf": token}, follow_redirects=False)
        self.assertEqual(response.status_code, 303, response.text[:200])
        return client

    def creator(self, email: str, username: str) -> TestClient:
        client = self.signup(email, "creator")
        token = csrf_from(client.get("/app/creator/profile").text)
        client.post("/app/creator/profile", data={
            "ig_username": username, "display_name": username.title(),
            "category": "Beauty", "followers": "12000", "engagement_rate": "3.4",
            "location": "Pune", "csrf": token}, follow_redirects=False)
        return client

    def brand(self, email: str, name: str) -> TestClient:
        client = self.signup(email, "brand")
        token = csrf_from(client.get("/app/brand/profile").text)
        client.post("/app/brand/profile", data={
            "brand_name": name, "category": "Beauty", "location": "Pune", "csrf": token},
            follow_redirects=False)
        return client


class SecurityTests(Base):
    def test_missing_csrf_changes_nothing(self):
        client = self.creator("csrf@example.com", "csrfuser")
        before = webapp.market.creator_by_user(
            webapp.accounts.by_email("csrf@example.com")["id"])["followers"]
        client.post("/app/creator/profile", data={"ig_username": "hacked", "display_name": "H",
                                                  "category": "Tech", "followers": "999999"},
                    follow_redirects=False)
        after = webapp.market.creator_by_user(
            webapp.accounts.by_email("csrf@example.com")["id"])
        self.assertEqual(after["followers"], before)
        self.assertEqual(after["ig_username"], "csrfuser")

    def test_creator_cannot_create_campaign(self):
        brand_client = self.brand("owner@example.com", "Owner Brand")
        campaign_count = len(webapp.market.campaigns_for_brand(
            webapp.market.brand_by_user(
                webapp.accounts.by_email("owner@example.com")["id"])["id"]))
        client = self.creator("intruder@example.com", "intruder")
        csrf = csrf_from(client.get("/app/").text)
        response = client.post("/app/campaigns/new", data={
            "title": "Hijack", "description": "d", "category": "Beauty", "budget": "1000",
            "deliverables": "reel", "starts_at": "2026-01-01", "ends_at": "2026-01-02",
            "csrf": csrf}, follow_redirects=False)
        self.assertEqual(response.status_code, 303)
        self.assertEqual(len(webapp.market.campaigns_for_brand(
            webapp.market.brand_by_user(
                webapp.accounts.by_email("owner@example.com")["id"])["id"])), campaign_count)

    def test_brand_cannot_see_another_brands_campaign(self):
        client_a = self.brand("a-brand@example.com", "A Brand")
        client_b = self.brand("b-brand@example.com", "B Brand")
        brand_a = webapp.market.brand_by_user(webapp.accounts.by_email("a-brand@example.com")["id"])
        csrf = csrf_from(client_a.get("/app/campaigns/new").text)
        client_a.post("/app/campaigns/new", data={
            "title": "Private", "description": "d", "category": "Beauty", "budget": "5000",
            "deliverables": "reel", "starts_at": "2026-01-01", "ends_at": "2026-01-02",
            "csrf": csrf}, follow_redirects=False)
        campaign = webapp.market.campaigns_for_brand(brand_a["id"])[0]
        page = client_b.get(f"/app/campaigns/{campaign['id']}", follow_redirects=False)
        self.assertEqual(page.status_code, 303)
        self.assertNotIn("Private", page.text)

    def test_orders_are_scoped_per_owner(self):
        client_a = self.creator("orders-a@example.com", "ordersa")
        creator_a = webapp.market.creator_by_user(
            webapp.accounts.by_email("orders-a@example.com")["id"])
        webapp.billing.record_order("order_scope_a", "creator", creator_a["id"],
                                    "creator_pro", 99900)
        client_b = self.creator("orders-b@example.com", "ordersb")
        self.assertNotIn("order_scope_a", client_b.get("/app/subscription").text)
        self.assertIn("order_scope_a", client_a.get("/app/subscription").text)

    def test_ai_status_requires_login(self):
        client = TestClient(webapp._web().app)
        self.clients.append(client)
        self.assertEqual(client.get("/api/ai/status").status_code, 401)


class EndToEndTests(Base):
    def test_campaign_to_payment_flow(self):
        brand_client = self.brand("flow-brand@example.com", "Flow Brand")
        creator_client = self.creator("flow-creator@example.com", "flowcreator")

        csrf = csrf_from(brand_client.get("/app/campaigns/new").text)
        brand_client.post("/app/campaigns/new", data={
            "title": "Spring launch", "description": "Reels for spring", "category": "Beauty",
            "budget": "25000", "deliverables": "2 reels", "starts_at": "2026-01-05",
            "ends_at": "2026-02-05", "csrf": csrf}, follow_redirects=False)
        brand = webapp.market.brand_by_user(
            webapp.accounts.by_email("flow-brand@example.com")["id"])
        campaign = webapp.market.campaigns_for_brand(brand["id"])[0]
        self.assertEqual(campaign["budget_cents"], 2500000)

        csrf = csrf_from(creator_client.get(f"/app/campaigns/{campaign['id']}").text)
        creator_client.post(f"/app/campaigns/{campaign['id']}/apply",
                            data={"message": "I fit this brief", "csrf": csrf},
                            follow_redirects=False)
        creator = webapp.market.creator_by_user(
            webapp.accounts.by_email("flow-creator@example.com")["id"])
        applications = webapp.market.applications_for_campaign(campaign["id"])
        self.assertEqual(len(applications), 1)
        self.assertEqual(applications[0]["creator_id"], creator["id"])

        csrf = csrf_from(brand_client.get(f"/app/campaigns/{campaign['id']}").text)
        brand_client.post(f"/app/applications/{applications[0]['id']}/decide",
                          data={"decision": "ACCEPTED", "agreed": "20000", "csrf": csrf},
                          follow_redirects=False)
        self.assertEqual(webapp.market.application(applications[0]["id"])["status"], "ACCEPTED")
        collabs = webapp.market.collaborations_for_brand(brand["id"])
        self.assertEqual(len(collabs), 1)
        collab = collabs[0]

        csrf = csrf_from(brand_client.get(f"/app/collaborations/{collab['id']}").text)
        brand_client.post(f"/app/collaborations/{collab['id']}/payment",
                          data={"amount": "20000", "kind": "balance", "status": "PAID",
                                "csrf": csrf}, follow_redirects=False)
        payments = webapp.market.payments(collab["id"])
        self.assertEqual(payments[0]["amount_cents"], 2000000)

        dashboard = brand_client.get("/app/")
        self.assertEqual(dashboard.status_code, 200)
        creator_dash = creator_client.get("/app/")
        self.assertEqual(creator_dash.status_code, 200)
        self.assertIn("Spring launch", creator_dash.text)
