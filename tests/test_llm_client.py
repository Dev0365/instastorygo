from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app.ai import LLM


class Handler(BaseHTTPRequestHandler):
    plan: list[tuple[int, dict]] = []
    requests: list[dict] = []

    def log_message(self, *args):  # silence the test server
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        Handler.requests.append({"path": self.path, "body": body,
                                 "auth": self.headers.get("Authorization", "")})
        status, payload = Handler.plan.pop(0) if Handler.plan else (200, {
            "choices": [{"message": {"content": "OK"}}]})
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class LLMClientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Handler.plan = []
        Handler.requests = []
        import os
        self._old = {k: os.environ.get(k) for k in
                     ("LLM_API_KEY", "LLM_BASE_URL", "LLM_ATTEMPTS", "LLM_TIMEOUT")}
        os.environ.update({"LLM_API_KEY": "test-key", "LLM_BASE_URL": self.base,
                           "LLM_ATTEMPTS": "3", "LLM_TIMEOUT": "5"})

    def tearDown(self):
        import os
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_completion_over_real_http(self):
        Handler.plan = [(200, {"choices": [{"message": {"content": "  Hello creator  "}}]})]
        llm = LLM()
        self.assertEqual(llm.complete("sys", "q", "evidence"), "Hello creator")
        sent = Handler.requests[0]
        self.assertEqual(sent["path"], "/v1/chat/completions")
        self.assertEqual(sent["auth"], "Bearer test-key")
        self.assertEqual(sent["body"]["model"], llm.model)
        self.assertIn("evidence", sent["body"]["messages"][1]["content"])

    def test_retries_on_rate_limit_then_succeeds(self):
        Handler.plan = [(429, {"error": "slow down"}),
                        (200, {"choices": [{"message": {"content": "after retry"}}]})]
        llm = LLM()
        self.assertEqual(llm.complete("sys", "q", "e"), "after retry")
        self.assertEqual(len(Handler.requests), 2)

    def test_auth_failure_is_reported_not_hidden(self):
        Handler.plan = [(401, {"error": {"message": "bad key"}})]
        llm = LLM()
        self.assertIsNone(llm.complete("sys", "q", "e"))
        self.assertEqual(llm.last_status, 401)
        self.assertIn("401", llm.last_error)

    def test_malformed_response_is_reported(self):
        Handler.plan = [(200, {"unexpected": True})]
        llm = LLM()
        self.assertIsNone(llm.complete("sys", "q", "e"))
        self.assertEqual(llm.last_error, "malformed provider response")

    def test_missing_key_does_not_call_network(self):
        import os
        os.environ.pop("LLM_API_KEY")
        llm = LLM()
        self.assertIsNone(llm.complete("sys", "q", "e"))
        self.assertEqual(Handler.requests, [])
        self.assertIn("no API key", llm.last_error)

    def test_probe_reports_latency(self):
        Handler.plan = [(200, {"choices": [{"message": {"content": "OK"}}]})]
        result = LLM().probe()
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["latency_ms"], 0)
