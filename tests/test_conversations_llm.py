from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fastapi.testclient import TestClient

from app import webapp

CAPTURED: list[dict] = []


class LLMStub(BaseHTTPRequestHandler):
    fail = False

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        CAPTURED.append({"path": self.path, "body": body,
                         "auth": self.headers.get("Authorization")})
        if LLMStub.fail:
            self.send_response(500)
            self.end_headers()
            return
        payload = {"id": "chatcmpl-stub", "model": body.get("model", "stub"),
                   "choices": [{"index": 0, "message": {"role": "assistant",
                                                        "content": "LLM answer from stub."}}],
                   "usage": {"total_tokens": 12}}
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def csrf(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


class ConversationLLMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clients = []
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LLMStub)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"
        cls.tmp = tempfile.TemporaryDirectory()
        cls._env = {k: os.environ.get(k) for k in
                    ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_ATTEMPTS")}
        os.environ.update({"LLM_API_KEY": "test-key", "LLM_BASE_URL": cls.base,
                           "LLM_MODEL": "stub-model", "LLM_ATTEMPTS": "1"})
        webapp.init(Path(cls.tmp.name))

    @classmethod
    def tearDownClass(cls):
        for client in cls.clients:
            client.close()
        webapp.close_stores()
        for key, value in cls._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        CAPTURED.clear()
        LLMStub.fail = False

    def signup(self, email, role, username):
        client = TestClient(webapp._web().app)
        self.__class__.clients.append(client)
        token = csrf(client.get(f"/signup?role={role}").text)

        client.post("/signup", data={"name": email, "email": email, "password": "password123",
                                     "role": role, "csrf": token}, follow_redirects=False)
        if role == "creator":
            token = csrf(client.get("/app/creator/profile").text)
            client.post("/app/creator/profile", data={
                "ig_username": username, "display_name": username.title(),
                "category": "Tech", "followers": "1000", "csrf": token},
                follow_redirects=False)
        else:
            token = csrf(client.get("/app/brand/profile").text)
            client.post("/app/brand/profile", data={
                "brand_name": username.title(), "category": "Tech", "csrf": token},
                follow_redirects=False)
        return client

    def ask(self, client, question, conversation_id=None):
        token = csrf(client.get("/app/ai").text)
        data = {"question": question, "csrf": token}
        if conversation_id:
            data["conversation_id"] = str(conversation_id)
        return client.post("/app/ai", data=data, follow_redirects=False)

    def test_llm_answer_is_persisted_with_history(self):
        client = self.signup("llm-user@example.com", "creator", "llmuser")
        first = self.ask(client, "How is my reach?")
        self.assertEqual(first.status_code, 303)
        location = first.headers["location"]
        conversation_id = int(location.rsplit("=", 1)[1])
        page = client.get(location).text
        self.assertIn("LLM answer from stub.", page)
        self.assertIn("llm", page)
        self.assertEqual(len(CAPTURED), 1)
        self.assertEqual(CAPTURED[0]["path"], "/v1/chat/completions")
        self.assertIn("Bearer test-key", CAPTURED[0]["auth"])

        second = self.ask(client, "And compared to last month?", conversation_id)
        self.assertEqual(second.status_code, 303)
        self.assertEqual(len(CAPTURED), 2)
        messages = CAPTURED[1]["body"]["messages"]
        self.assertGreaterEqual(len(messages), 4)
        self.assertEqual(messages[0]["role"], "system")
        self.assertTrue(any(m["content"] == "How is my reach?" for m in messages))
        self.assertTrue(any(m["role"] == "assistant" for m in messages))

        conversation = webapp.conversations.get(conversation_id, "creator",
                                                self.creator_id("llm-user@example.com"))
        messages_db = webapp.conversations.messages(conversation["id"])
        self.assertEqual([m["role"] for m in messages_db], ["user", "assistant", "user", "assistant"])
        self.assertEqual(messages_db[1]["mode"], "llm")

    def creator_id(self, email):
        return webapp.market.creator_by_user(webapp.accounts.by_email(email)["id"])["id"]

    def test_conversation_is_private_to_owner_and_agent(self):
        creator = self.signup("private-a@example.com", "creator", "privatea")
        response = self.ask(creator, "Private question")
        conversation_id = int(response.headers["location"].rsplit("=", 1)[1])
        brand = self.signup("private-b@example.com", "brand", "privateb")
        page = brand.get(f"/app/ai?c={conversation_id}", follow_redirects=False)
        self.assertEqual(page.status_code, 303)
        self.assertNotIn("Private question", page.text)
        token = csrf(brand.get("/app/ai").text)
        brand.post("/app/ai", data={"question": "Hijack", "conversation_id": str(conversation_id),
                                    "csrf": token}, follow_redirects=False)
        messages = webapp.conversations.messages(conversation_id)
        self.assertEqual(len(messages), 2)

    def test_delete_is_scoped_to_owner(self):
        creator = self.signup("delete-a@example.com", "creator", "deletea")
        response = self.ask(creator, "Delete me")
        conversation_id = int(response.headers["location"].rsplit("=", 1)[1])
        other = self.signup("delete-b@example.com", "creator", "deleteb")
        token = csrf(other.get("/app/ai").text)
        other.post(f"/app/ai/{conversation_id}/delete", data={"csrf": token},
                   follow_redirects=False)
        self.assertIsNotNone(webapp.conversations.get(
            conversation_id, "creator", self.creator_id("delete-a@example.com")))
        token = csrf(creator.get("/app/ai").text)
        creator.post(f"/app/ai/{conversation_id}/delete", data={"csrf": token},
                     follow_redirects=False)
        self.assertIsNone(webapp.conversations.get(
            conversation_id, "creator", self.creator_id("delete-a@example.com")))

    def test_llm_failure_falls_back_to_rules_and_is_recorded(self):
        LLMStub.fail = True
        client = self.signup("llm-fail@example.com", "creator", "llmfail")
        response = self.ask(client, "What should I post?")
        self.assertEqual(response.status_code, 303)
        page = client.get(response.headers["location"]).text
        self.assertIn("rules", page)
        self.assertNotIn("LLM answer from stub.", page)

    def test_missing_key_disables_llm_without_calling_provider(self):
        saved = os.environ.pop("LLM_API_KEY")
        try:
            client = self.signup("llm-nokey@example.com", "creator", "llmnokey")
            page = client.get("/app/ai").text
            self.assertIn("language model not configured", page.lower())
            self.ask(client, "Anything?")
            self.assertEqual(len(CAPTURED), 0)
        finally:
            os.environ["LLM_API_KEY"] = saved
