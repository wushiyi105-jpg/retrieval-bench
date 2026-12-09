import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from app import domain, server
from app.store import Store
from app.use_cases import RunUseCase


class WebFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "web.db")
        server.STORE = self.store
        server.USE_CASE = RunUseCase(self.store)
        self.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        data = response.read().decode("utf-8")
        result = (response.status, dict(response.getheaders()), data)
        conn.close()
        return result

    def post(self, path, values):
        body = urlencode(values)
        return self.request("POST", path, body, {"Content-Type": "application/x-www-form-urlencoded"})

    def create_record(self):
        status, headers, _ = self.post(
            "/app/runs/create",
            {
                "dataset": "support-faq-v1",
                "queries": "q1 | 退款多久到账 | a,b\nq2 | 发票怎么开 | c\nq3 | 改地址 | d",
                "retrieved": "q1 | b,zzz\nq2 | c\nq3 | d",
            },
        )
        self.assertEqual(status, 303)
        return headers["Location"].rsplit("/", 1)[-1]

    def test_health_and_landing(self):
        status, headers, body = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertEqual(json.loads(body)["status"], "ok")
        status, _, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Retrieval Bench", body)

    def test_create_detail_export_and_local_ai_is_unavailable(self):
        rid = self.create_record()
        status, _, body = self.request("GET", f"/app/runs/{rid}")
        self.assertEqual(status, 200)
        self.assertIn("support-faq-v1", body)
        self.assertIn("逐查询结果", body)
        status, _, body = self.post(f"/app/runs/{rid}/ai/judge", {})
        self.assertEqual(status, 400)
        self.assertIn("模型未配置", body)
        status, _, body = self.request("GET", f"/app/runs/{rid}/export")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["product"], domain.TITLE)
        self.assertEqual(data["record"]["id"], rid)
        self.assertEqual(data["boundary"]["model_request"]["state"], "no_request")
        self.assertEqual(data["boundary"]["model_request"]["request_sent"], "no")
        self.assertEqual(data["boundary"]["model_request"]["response_received"], "no")
        self.assertNotIn("real_model_sent", data["boundary"])
        self.assertFalse(data["boundary"]["model_reviewed"])

    def test_adopt_model_run_into_record(self):
        rid = self.create_record()
        run = self.store.save_run(
            rid,
            "generate",
            {"synthetic": True},
            {
                "title": "下一轮调优",
                "body": "补入 a 后回归同一查询集。",
                "suggestions": [{"qid": "q1", "suggestion": "补入 a"}],
                "editable": True,
            },
            provider="byok",
            model="synthetic-model",
        )
        status, headers, _ = self.post(
            f"/app/ai/runs/{run['id']}/adopt",
            {"record_id": rid, "record_version": str(self.store.get(rid)["version"])},
        )
        self.assertEqual(status, 303)
        message = parse_qs(urlparse(headers["Location"]).query)["msg"][0]
        self.assertIn("模型复核已采纳", message)
        updated = self.store.get(rid)
        self.assertEqual(updated["result"]["model_review"]["generate"]["run_id"], run["id"])
        status, _, body = self.request("GET", f"/app/runs/{rid}/export")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["boundary"]["model_reviewed"])
        self.assertEqual(data["boundary"]["model_request"]["state"], "unknown")

    def test_new_settings_and_help_pages(self):
        for path, text in [("/app/runs/new", "新建评测"), ("/app/settings/ai", "模型设置"), ("/help", "帮助与数据说明")]:
            status, _, body = self.request("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(text, body)

    def test_settings_save_and_reject_invalid_url(self):
        status, headers, _ = self.post(
            "/app/settings/ai",
            {"mode": "local", "base_url": "https://api.example/v1", "model_name": "m", "timeout_seconds": "5"},
        )
        self.assertEqual(status, 303)
        self.assertIn("/app/settings/ai", headers["Location"])
        status, _, _ = self.post(
            "/app/settings/ai",
            {"mode": "local", "base_url": "ftp://bad", "model_name": "m", "timeout_seconds": "5"},
        )
        self.assertEqual(status, 400)

    def test_completed_pending_redirects_to_durable_next(self):
        rid = self.create_record()
        record = self.store.get(rid)
        messages = [{"role": "user", "content": "synthetic"}]
        first = self.store.create_pending(
            record_id=rid,
            capability="observe",
            payload={},
            messages=messages,
            preview="first",
            request={"model": "m", "messages": messages, "max_tokens": 1, "timeout": 1},
            request_digest="r",
            config_digest="c",
            send_digest="s",
            request_snapshot={},
            config_snapshot={},
            record_version=0,
            step=0,
        )
        second = self.store.create_pending(
            record_id=rid,
            capability="observe",
            payload={},
            messages=messages,
            preview="second",
            request={"model": "m", "messages": messages, "max_tokens": 1, "timeout": 1},
            request_digest="r",
            config_digest="c",
            send_digest="s2",
            request_snapshot={},
            config_snapshot={},
            record_version=0,
            step=1,
            previous_pending_id=first["id"],
        )
        conn = sqlite3.connect(self.store.path)
        try:
            conn.execute(
                "UPDATE ai_pending SET status='completed', next_pending_id=? WHERE id=?",
                (second["id"], first["id"]),
            )
            conn.commit()
        finally:
            conn.close()
        status, headers, _ = self.request("GET", f"/app/ai/pending/{first['id']}")
        self.assertEqual(status, 303)
        self.assertEqual(headers["Location"], f"/app/ai/pending/{second['id']}")
        self.assertEqual(record["id"], rid)

    def test_missing_record_is_404(self):
        status, _, _ = self.request("GET", "/app/runs/ffffffffffff")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
