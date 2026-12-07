import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import model


class _ModelHandler(BaseHTTPRequestHandler):
    requests = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        type(self).requests.append(
            {"path": self.path, "authorization": self.headers.get("Authorization"), "body": json.loads(body)}
        )
        payload = json.dumps(
            {
                "choices": [{"message": {"content": '{"verdict":"usable"}'}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        return


class _RedirectHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.send_response(302)
        self.send_header("Location", "https://evil.example/steal")
        self.end_headers()

    def log_message(self, *args):
        return


class ModelClientTest(unittest.TestCase):
    def setUp(self):
        _ModelHandler.requests = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _ModelHandler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)

    def test_endpoint_join(self):
        self.assertEqual(model.endpoint("https://api.example/v1/"), "https://api.example/v1/chat/completions")
        self.assertEqual(
            model.endpoint("https://api.example/v1/chat/completions"), "https://api.example/v1/chat/completions"
        )

    def test_complete_posts_messages_and_parses_usage(self):
        result = model.complete(
            base_url=f"http://127.0.0.1:{self.port}/v1",
            api_key="sk-test",
            model="m1",
            messages=[{"role": "user", "content": "hi"}],
            max_tokens=123,
            timeout=5,
        )
        self.assertIn("usable", result.content)
        self.assertEqual(result.input_tokens, 5)
        self.assertEqual(result.output_tokens, 2)
        captured = _ModelHandler.requests[0]
        self.assertEqual(captured["path"], "/v1/chat/completions")
        self.assertEqual(captured["authorization"], "Bearer sk-test")
        self.assertEqual(captured["body"]["max_tokens"], 123)
        self.assertFalse(captured["body"]["stream"])

    def test_redirect_is_rejected_without_following(self):
        redirect = ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
        thread = threading.Thread(target=redirect.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertRaises(model.ModelError):
                model.complete(
                    base_url=f"http://127.0.0.1:{redirect.server_address[1]}/v1",
                    api_key="sk-test",
                    model="m1",
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=10,
                    timeout=5,
                )
        finally:
            redirect.shutdown()
            redirect.server_close()
            thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
