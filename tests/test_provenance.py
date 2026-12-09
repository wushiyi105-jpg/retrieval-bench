import http.client
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse

from app import domain, provenance, server
from app.store import Store
from app.use_cases import RunUseCase

VALID_JUDGE = json.dumps(
    {
        "verdict": "usable",
        "risk": "low",
        "confidence": 0.9,
        "findings": [],
        "missing": [],
        "next_action": "保持同一查询集回归",
    },
    ensure_ascii=False,
)


class ProbeModel(BaseHTTPRequestHandler):
    content = VALID_JUDGE
    status = 200
    calls = 0

    def _send(self, code: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        type(self).calls += 1
        if type(self).status != 200:
            self._send(type(self).status, {"error": "synthetic failure"})
            return
        self._send(
            200,
            {
                "choices": [{"message": {"content": type(self).content}}],
                "usage": {"prompt_tokens": 9, "completion_tokens": 5},
            },
        )

    def log_message(self, *args: object) -> None:
        return


class ProvenanceExportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "app.db")
        server.STORE = self.store
        server.USE_CASE = RunUseCase(self.store)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_port
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        ProbeModel.content = VALID_JUDGE
        ProbeModel.status = 200
        ProbeModel.calls = 0
        self.model = ThreadingHTTPServer(("127.0.0.1", 0), ProbeModel)
        self.model_port = self.model.server_port
        self.model_thread = threading.Thread(target=self.model.serve_forever, daemon=True)
        self.model_thread.start()

    def tearDown(self):
        self.model.shutdown()
        self.model.server_close()
        self.model_thread.join(timeout=2)
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        server.STORE = None
        server.USE_CASE = None
        self.tmp.cleanup()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        conn.request(method, path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        data = response.read().decode("utf-8")
        result = (response.status, dict(response.getheaders()), data)
        conn.close()
        return result

    def post(self, path, values=None):
        return self.request("POST", path, urlencode(values or {}))

    def create_record(self, dataset="support-faq-v1"):
        status, headers, _ = self.post(
            "/app/runs/create",
            {
                "dataset": dataset,
                "queries": "q1 | 退款多久到账 | a,b\nq2 | 发票怎么开 | c\nq3 | 改地址 | d",
                "retrieved": "q1 | b,zzz\nq2 | c\nq3 | d",
            },
        )
        self.assertEqual(status, 303)
        return headers["Location"].rsplit("/", 1)[-1]

    def enable_model(self):
        self.store.save_settings(
            {
                "mode": "byok",
                "base_url": f"http://127.0.0.1:{self.model_port}/v1",
                "model_name": "synthetic-provenance",
                "timeout_seconds": "5",
                "max_output_tokens": "300",
                "daily_limit": "10",
            },
            api_key="sk-provenance-test",
        )

    def export(self, rid):
        status, _, body = self.request("GET", f"/app/runs/{rid}/export")
        self.assertEqual(status, 200)
        return json.loads(body), body

    def test_no_run_reports_no_request(self):
        rid = self.create_record()
        data, _ = self.export(rid)
        request = data["boundary"]["model_request"]
        self.assertEqual(request["state"], "no_request")
        self.assertEqual(request["request_sent"], "no")
        self.assertEqual(request["response_received"], "no")
        self.assertEqual(request["attempt_count"], 0)
        self.assertNotIn("real_model_sent", data["boundary"])

    def test_valid_http_response_persists_status_and_origin_without_secret(self):
        self.enable_model()
        rid = self.create_record()
        status, headers, _ = self.post(f"/app/runs/{rid}/ai/judge")
        self.assertEqual(status, 303)
        pending_id = headers["Location"].rsplit("/", 1)[-1]
        status, headers, _ = self.post(f"/app/ai/pending/{pending_id}/confirm", {"record_id": rid})
        self.assertEqual(status, 303)
        run_id = headers["Location"].rsplit("/", 1)[-1]
        self.assertEqual(ProbeModel.calls, 1)

        data, body = self.export(rid)
        request = data["boundary"]["model_request"]
        self.assertEqual(request["state"], "response_received")
        self.assertEqual(request["request_sent"], "yes")
        self.assertEqual(request["response_received"], "yes")
        self.assertEqual(request["transport"], "http")
        self.assertEqual(request["http_statuses"], [200])
        self.assertEqual(request["endpoint_origins"], [f"http://127.0.0.1:{self.model_port}"])
        self.assertEqual(request["provider_identity"], "unknown")
        run = next(item for item in data["runs"] if item["id"] == run_id)
        self.assertEqual(run["request_sent"], "yes")
        self.assertEqual(run["response_received"], "yes")
        self.assertEqual(run["http_status"], 200)
        self.assertEqual(run["endpoint_origin"], f"http://127.0.0.1:{self.model_port}")
        self.assertEqual(run["input"]["request"]["endpoint"], f"http://127.0.0.1:{self.model_port}")
        self.assertNotIn("/v1/chat/completions", body)
        self.assertNotIn("sk-provenance-test", body)

    def test_response_with_invalid_output_still_counts_as_received(self):
        self.enable_model()
        ProbeModel.content = "not a JSON object"
        rid = self.create_record()
        status, headers, _ = self.post(f"/app/runs/{rid}/ai/judge")
        self.assertEqual(status, 303)
        pending_id = headers["Location"].rsplit("/", 1)[-1]
        status, _, _ = self.post(f"/app/ai/pending/{pending_id}/confirm", {"record_id": rid})
        self.assertEqual(status, 400)
        self.assertEqual(ProbeModel.calls, 1)
        data, _ = self.export(rid)
        request = data["boundary"]["model_request"]
        self.assertEqual(request["state"], "response_received")
        self.assertEqual(request["response_received"], "yes")
        self.assertEqual(request["http_statuses"], [200])
        self.assertEqual(request["attempt_count"], 1)
        self.assertEqual(data["runs"], [])

    def test_settings_change_does_not_rewrite_historical_endpoint(self):
        self.enable_model()
        rid = self.create_record()
        status, headers, _ = self.post(f"/app/runs/{rid}/ai/judge")
        self.assertEqual(status, 303)
        pending_id = headers["Location"].rsplit("/", 1)[-1]
        status, headers, _ = self.post(f"/app/ai/pending/{pending_id}/confirm", {"record_id": rid})
        self.assertEqual(status, 303)
        before, _ = self.export(rid)
        old_request = dict(before["boundary"]["model_request"])
        old_run = before["runs"][0]

        self.store.save_settings(
            {
                "mode": "byok",
                "base_url": "https://api.other-provider.example/v9",
                "model_name": "changed-model",
                "timeout_seconds": "5",
                "max_output_tokens": "300",
                "daily_limit": "10",
            }
        )
        after, _ = self.export(rid)
        self.assertEqual(after["boundary"]["model_request"], old_request)
        self.assertEqual(after["runs"][0]["endpoint_origin"], old_run["endpoint_origin"])
        self.assertEqual(after["runs"][0]["http_status"], 200)
        self.assertNotIn("api.other-provider.example", json.dumps(after, ensure_ascii=False))

    def test_historical_full_endpoint_is_redacted_on_export(self):
        rid = self.create_record()
        self.store.save_run(
            rid,
            "judge",
            {"request": {"endpoint": "https://user:pass@api.example/v1/chat/completions?key=secret"}},
            {"verdict": "usable", "risk": "low", "findings": [], "missing": [], "next_action": "保持"},
            provider="byok",
            model="legacy-model",
        )
        data, body = self.export(rid)
        self.assertEqual(data["runs"][0]["input"]["request"]["endpoint"], "https://api.example")
        self.assertNotIn("user:pass", body)
        self.assertNotIn("?key=secret", body)
        self.assertEqual(data["boundary"]["model_request"]["state"], "unknown")

    def test_endpoint_origin_strips_userinfo_path_query_and_fragment(self):
        self.assertEqual(
            provenance.endpoint_origin(
                "https://user:pass@api.example:8443/v1/chat/completions?api_key=secret#x"
            ),
            "https://api.example:8443",
        )
        self.assertEqual(provenance.endpoint_origin("ftp://api.example/v1"), "")


if __name__ == "__main__":
    unittest.main()
