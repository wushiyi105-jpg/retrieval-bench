"""CI-only browser evidence for Retrieval Bench.

Starts the real handler with a temporary SQLite database, creates runs, asserts
local AI is unavailable, then drives a synthetic OpenAI-compatible model through
judge/explain/generate plus a three-step observation, adopts the outputs into the
record, and exports the formal model review. No real key or model is used.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import re
import struct
import tempfile
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

from app import __version__, server
from app.store import Store
from app.use_cases import RunUseCase


class SyntheticModel(BaseHTTPRequestHandler):
    calls = 0

    def _json(self, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).calls += 1
        prompt = json.loads(body["messages"][1]["content"])
        task = prompt.get("task")
        history = prompt.get("history", [])
        if task == "judge":
            content = json.dumps(
                {
                    "verdict": "needs_tuning",
                    "risk": "medium",
                    "confidence": 0.86,
                    "findings": [{"qid": "q1", "finding": "q1 缺失 d1，召回未满"}],
                    "missing": ["d1"],
                    "next_action": "补入 d1 后重跑同一查询集",
                },
                ensure_ascii=False,
            )
        elif task == "explain":
            content = json.dumps(
                {
                    "title": "失败集中在 q1 与 q3",
                    "body": "q1 的 recall 为 0.5，q3 的 recall 为 0.5；两处都缺少相关文档，拉低了平均 recall。",
                    "citations": ["q1", "q3"],
                    "uncertainties": ["查询集规模较小，指标波动会被放大"],
                },
                ensure_ascii=False,
            )
        elif task == "generate":
            content = json.dumps(
                {
                    "title": "下一轮召回调优方案",
                    "body": "先补入 q1 缺失的 d1 与 q3 缺失的 d4，再复核同义词扩展和 top-k。",
                    "suggestions": [
                        {"qid": "q1", "suggestion": "补入 d1，并检查退款同义词"},
                        {"qid": "q3", "suggestion": "补入 d4，并复核地址改写"},
                    ],
                    "editable": True,
                },
                ensure_ascii=False,
            )
        elif not history:
            content = json.dumps({"action": "list_failures", "args": {}, "reason": "先看失败样例"}, ensure_ascii=False)
        elif len(history) == 1:
            content = json.dumps(
                {"action": "query_detail", "args": {"qid": "q1"}, "reason": "读取首个失败查询的缺失项"},
                ensure_ascii=False,
            )
        else:
            content = json.dumps({"action": "finish", "args": {}, "reason": "已获得足够信息"}, ensure_ascii=False)
        self._json(
            {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 10, "completion_tokens": 6}}
        )

    def log_message(self, *args: object) -> None:
        return


def png_size(data: bytes) -> tuple[int, int]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("not a PNG")
    return struct.unpack(">II", data[16:24])


def post(port: int, path: str, data: dict[str, str]) -> tuple[int, str, str]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    body = urllib.parse.urlencode(data)
    conn.request("POST", path, body=body, headers={"Content-Type": "application/x-www-form-urlencoded"})
    response = conn.getresponse()
    text = response.read().decode("utf-8")
    result = (response.status, response.getheader("Location") or "", text)
    conn.close()
    return result


def get(port: int, path: str) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    conn.request("GET", path)
    response = conn.getresponse()
    data = response.read()
    status = response.status
    conn.close()
    return status, data


def capture(
    page,
    base: str,
    path: str,
    filename: str,
    out: Path,
    width: int,
    manifest: list[dict],
    *,
    check_overflow: bool = True,
) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(base + path, wait_until="networkidle")
    if check_overflow:
        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
        if overflow:
            raise AssertionError(f"horizontal overflow at {width}px: {path}")
    target = out / filename
    page.screenshot(path=str(target), full_page=True)
    data = target.read_bytes()
    pixel_width, pixel_height = png_size(data)
    manifest.append(
        {
            "file": filename,
            "path": path,
            "viewport": f"{width}x900",
            "pixels": f"{pixel_width}x{pixel_height}",
            "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    tmp = tempfile.TemporaryDirectory()
    synthetic = ThreadingHTTPServer(("127.0.0.1", 0), SyntheticModel)
    synthetic_thread = threading.Thread(target=synthetic.serve_forever, daemon=True)
    synthetic_thread.start()
    SyntheticModel.calls = 0
    store = Store(Path(tmp.name) / "app.db")
    server.STORE = store
    server.USE_CASE = RunUseCase(store)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_port
    base = f"http://127.0.0.1:{port}"
    manifest: list[dict] = []
    try:
        status, location, _ = post(
            port,
            "/app/runs/create",
            {
                "dataset": "support-faq-v1",
                "context": "BM25 + 同义词扩展；top-5；客服 FAQ 2026-11 版",
                "queries": "q1 | 退款多久到账 | d1,d2\nq2 | 发票怎么开 | d3\nq3 | 如何修改收货地址 | d4,d5\nq4 | 会员怎么续费 | d6",
                "retrieved": "q1 | d2,d7\nq2 | d3\nq3 | d5,d4\nq4 | d8",
            },
        )
        if status != 303:
            raise AssertionError(f"create failed: {status}")
        run_id = location.rsplit("/", 1)[-1]
        status, location, _ = post(
            port,
            "/app/runs/create",
            {
                "dataset": "support-faq-v2-regression",
                "context": "同义词回滚对照",
                "queries": "r1 | 退款多久到账 | d1,d2\nr2 | 发票怎么开 | d3\nr3 | 修改地址 | d4",
                "retrieved": "r1 | d1,d2\nr2 | d3\nr3 | d4",
            },
        )
        if status != 303:
            raise AssertionError(f"second create failed: {status}")
        second_run = location.rsplit("/", 1)[-1]

        store.save_settings(
            {
                "mode": "local",
                "base_url": "https://api.openai.com/v1",
                "model_name": "local-metrics",
                "timeout_seconds": "5",
                "max_output_tokens": "256",
                "daily_limit": "20",
            }
        )
        local_status, _, local_body = post(port, f"/app/runs/{run_id}/ai/judge", {})
        if local_status != 400 or "模型未配置" not in local_body:
            raise AssertionError(f"local AI was not rejected: {local_status}")
        if store.list_runs(run_id):
            raise AssertionError("local AI produced an official run")

        store.save_settings(
            {
                "mode": "byok",
                "base_url": f"http://127.0.0.1:{synthetic.server_port}/v1",
                "model_name": "synthetic-ui-model",
                "timeout_seconds": "5",
                "max_output_tokens": "256",
                "daily_limit": "20",
            },
            api_key="sk-synthetic-ui",
        )
        runs = {}
        for capability in ("judge", "explain", "generate"):
            status, location, _ = post(port, f"/app/runs/{run_id}/ai/{capability}", {})
            if status != 303:
                raise AssertionError(f"{capability} preview failed")
            pending_id = location.rsplit("/", 1)[-1]
            status, location, _ = post(port, f"/app/ai/pending/{pending_id}/confirm", {"record_id": run_id})
            if status != 303:
                raise AssertionError(f"{capability} confirm failed")
            runs[capability] = location.rsplit("/", 1)[-1]
        for capability in ("judge", "explain", "generate"):
            record = store.get(run_id)
            status, _, _ = post(
                port,
                f"/app/ai/runs/{runs[capability]}/adopt",
                {"record_id": run_id, "record_version": str(record["version"])},
            )
            if status != 303:
                raise AssertionError(f"{capability} adoption failed")
        record = store.get(run_id)
        if sorted(record["result"]["model_review"]) != ["explain", "generate", "judge"]:
            raise AssertionError("model review pack missing capabilities")
        status, _, _ = post(port, f"/app/runs/{run_id}/memo", {"memo": "合成模型复核已采纳；人工备注保留。"})
        if status != 303:
            raise AssertionError("memo save failed")

        status, location, _ = post(port, f"/app/runs/{run_id}/ai/observe", {})
        if status != 303:
            raise AssertionError("observe preview failed")
        pending_one = location.rsplit("/", 1)[-1]
        status, location, _ = post(port, f"/app/ai/pending/{pending_one}/confirm", {"record_id": run_id})
        if status != 303:
            raise AssertionError("observe first step failed")
        pending_two = location.rsplit("/", 1)[-1]
        calls_after_first = SyntheticModel.calls
        status, location, _ = post(port, f"/app/ai/pending/{pending_one}/confirm", {"record_id": run_id})
        if status != 303 or location != f"/app/ai/pending/{pending_two}":
            raise AssertionError("completed step did not recover to the same next pending")
        if SyntheticModel.calls != calls_after_first:
            raise AssertionError("recovering a completed step sent another model request")
        recovery = {
            "from_pending": pending_one,
            "to_pending": pending_two,
            "model_calls_before": calls_after_first,
            "model_calls_after": SyntheticModel.calls,
        }

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(device_scale_factor=1, locale="zh-CN")
            capture(page, base, "/", "01-landing-1280.png", out, 1280, manifest)
            capture(page, base, "/app", "02-workbench-1280.png", out, 1280, manifest)
            capture(page, base, "/app/runs/new", "03-new-run-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/runs/{run_id}", "04-run-detail-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/runs/{run_id}", "05-run-detail-390.png", out, 390, manifest)
            capture(page, base, f"/app/runs/{run_id}", "06-run-detail-360.png", out, 360, manifest)
            capture(page, base, f"/app/runs/{run_id}", "07-run-detail-768.png", out, 768, manifest)
            capture(page, base, "/app/settings/ai", "08-settings-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/pending/{pending_two}", "09-pending-step-1280.png", out, 1280, manifest)
            status, location, _ = post(port, f"/app/ai/pending/{pending_two}/confirm", {"record_id": run_id})
            if status != 303:
                raise AssertionError("observe second step failed")
            pending_three = location.rsplit("/", 1)[-1]
            capture(page, base, f"/app/ai/pending/{pending_three}", "10-pending-step-390.png", out, 390, manifest)
            status, location, _ = post(port, f"/app/ai/pending/{pending_three}/confirm", {"record_id": run_id})
            if status != 303:
                raise AssertionError("observe finish failed")
            runs["observe"] = location.rsplit("/", 1)[-1]
            record = store.get(run_id)
            status, _, _ = post(
                port,
                f"/app/ai/runs/{runs['observe']}/adopt",
                {"record_id": run_id, "record_version": str(record["version"])},
            )
            if status != 303:
                raise AssertionError("observe adoption failed")
            record = store.get(run_id)
            if sorted(record["result"]["model_review"]) != ["explain", "generate", "judge", "observe"]:
                raise AssertionError("model review pack missing observe")
            capture(page, base, "/app/ai", "11-ai-audit-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['observe']}", "12-observe-run-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/ai/runs/{runs['generate']}", "13-generate-run-1280.png", out, 1280, manifest)
            capture(page, base, "/app/runs", "14-runs-list-1280.png", out, 1280, manifest)
            capture(page, base, "/app", "15-workbench-390.png", out, 390, manifest)
            capture(page, base, "/app/runs/new", "16-new-run-390.png", out, 390, manifest)

            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + "/app/runs/new", wait_until="networkidle")
            page.locator('input[name="dataset"]').focus()
            page.keyboard.type("keyboard-support-faq")
            page.locator('textarea[name="queries"]').focus()
            page.keyboard.type("k1 | 退款多久到账 | d1,d2\nk2 | 发票怎么开 | d3\nk3 | 改地址 | d4")
            page.locator('textarea[name="retrieved"]').focus()
            page.keyboard.type("k1 | d2,d9\nk2 | d3\nk3 | d4")
            page.locator('input[name="dataset"]').focus()
            keyboard_target = out / "17-keyboard-form-1280.png"
            page.screenshot(path=str(keyboard_target), full_page=True)
            keyboard_data = keyboard_target.read_bytes()
            keyboard_width, keyboard_height = png_size(keyboard_data)
            manifest.append(
                {
                    "file": keyboard_target.name,
                    "path": "/app/runs/new",
                    "viewport": "1280x900",
                    "pixels": f"{keyboard_width}x{keyboard_height}",
                    "bytes": len(keyboard_data),
                    "sha256": hashlib.sha256(keyboard_data).hexdigest(),
                    "keyboard_focus": True,
                }
            )
            page.locator('button[type="submit"]').focus()
            page.keyboard.press("Enter")
            page.wait_for_url(re.compile(r"/app/runs/[a-f0-9]{12}$"), timeout=15000)
            keyboard_run = page.url.rsplit("/", 1)[-1]
            capture(page, base, f"/app/runs/{keyboard_run}", "18-keyboard-created-1280.png", out, 1280, manifest)
            capture(page, base, f"/app/runs/{run_id}/export", "19-export-390.png", out, 390, manifest, check_overflow=False)
            browser.close()

        status, data = get(port, f"/app/runs/{run_id}/export")
        if status != 200:
            raise AssertionError("export failed")
        export = out / "retrieval-bench-export.json"
        export.write_bytes(data)
        exported = json.loads(data)
        if "sk-" in data.decode("utf-8", errors="ignore"):
            raise AssertionError("export leaked a key-like string")
        review = exported["record"]["result"].get("model_review") or {}
        if sorted(review) != ["explain", "generate", "judge", "observe"]:
            raise AssertionError("export missing adopted model review pack")
        if review["generate"]["run_id"] != runs["generate"]:
            raise AssertionError("exported plan is not the adopted model run")
        model_request = exported["boundary"].get("model_request") or {}
        expected_origin = f"http://127.0.0.1:{synthetic.server_port}"
        if model_request.get("state") != "response_received":
            raise AssertionError("export did not record the synthetic HTTP response")
        if model_request.get("transport") != "http" or model_request.get("http_statuses") != [200]:
            raise AssertionError("export lost HTTP transport/status facts")
        if model_request.get("endpoint_origins") != [expected_origin]:
            raise AssertionError("export endpoint origin was rewritten or leaked path")
        if model_request.get("provider_identity") != "unknown":
            raise AssertionError("export claimed an unverified provider identity")
        manifest.append(
            {
                "file": export.name,
                "path": f"/app/runs/{run_id}/export",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "status": exported["record"]["result"]["status"],
                "run_id": run_id,
                "model_review": sorted(review),
                "adopted_generate_run_id": runs["generate"],
                "model_request_state": model_request.get("state"),
                "model_request_http_statuses": model_request.get("http_statuses"),
                "model_request_endpoint_origins": model_request.get("endpoint_origins"),
            }
        )
        report = {
            "product": "Retrieval Bench",
            "version": __version__,
            "run_id": run_id,
            "second_run_id": second_run,
            "keyboard_run_id": keyboard_run,
            "runs": runs,
            "recovery": recovery,
            "local_ai_status": local_status,
            "model_review_capabilities": sorted(review),
            "adopted_generate_run_id": runs["generate"],
            "model_request_state": model_request.get("state"),
            "model_request_provider_identity": model_request.get("provider_identity"),
            "model_request_endpoint_origins": model_request.get("endpoint_origins"),
            "model_request_http_statuses": model_request.get("http_statuses"),
            "files": manifest,
            "synthetic_model_sent": True,
            "synthetic_model_calls": SyntheticModel.calls,
            "synthetic_ci_real_provider_sent": False,
            "identity_authenticated": False,
            "receipt_tamper_proof": False,
            "screen_reader_tested": False,
            "wcag_full_audit": False,
            "horizontal_overflow": False,
        }
        (out / "manifest.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"files": len(manifest), "run_id": run_id}, ensure_ascii=False))
    finally:
        httpd.shutdown()
        httpd.server_close()
        synthetic.shutdown()
        synthetic.server_close()
        server.STORE = None
        server.USE_CASE = None
        tmp.cleanup()


if __name__ == "__main__":
    main()
