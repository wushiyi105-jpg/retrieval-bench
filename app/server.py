from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from . import ai, domain, provenance, ui
from .store import Store
from .use_cases import RunUseCase

STORE: Store | None = None
USE_CASE: RunUseCase | None = None


def _json(data: object, code: int = 200) -> tuple[int, str, str]:
    return code, "application/json; charset=utf-8", json.dumps(data, ensure_ascii=False, indent=2)


def _html(body: str, code: int = 200) -> tuple[int, str, str]:
    return code, "text/html; charset=utf-8", body


def _msg_location(path: str, message: str) -> str:
    """Keep redirect headers ASCII-safe; http.server headers are latin-1 only."""
    return f"{path}?msg={quote(message)}"


class Handler(BaseHTTPRequestHandler):
    server_version = "RetrievalBench/0.3.3"

    def _send(self, code: int, content_type: str, body: str, headers: dict[str, str] | None = None) -> None:
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def _read_form(self) -> dict[str, str]:
        length = min(int(self.headers.get("Content-Length", "0")), 1_000_000)
        raw = self.rfile.read(length).decode("utf-8")
        return {key: values[-1] for key, values in parse_qs(raw, keep_blank_values=True).items()}

    def _store(self) -> Store:
        if STORE is None:
            raise RuntimeError("store not initialized")
        return STORE

    def _use_case(self) -> RunUseCase:
        if USE_CASE is None:
            raise RuntimeError("use case not initialized")
        return USE_CASE

    def _pending_record(self, pending_id: str) -> tuple[dict, dict] | None:
        pending = self._store().get_pending(pending_id)
        if not pending:
            return None
        record = self._store().get(pending["record_id"])
        if not record:
            return None
        return pending, record

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        store = self._store()
        if path == "/":
            return self._send(*_html(ui.landing()))
        if path == "/app":
            items = store.list(domain.KIND)
            return self._send(*_html(ui.workbench(items, store.dashboard(), store.run_counts(), query.get("msg", [""])[-1], query.get("err", [""])[-1])))
        if path == "/app/runs":
            status = query.get("status", [""])[-1]
            q = query.get("q", [""])[-1].strip().lower()
            items = store.list(domain.KIND, limit=500)
            if status:
                items = [item for item in items if item["result"].get("status") == status]
            if q:
                items = [
                    item for item in items
                    if q in str(item["result"].get("dataset", "")).lower() or q in str(item["result"].get("summary", "")).lower()
                ]
            return self._send(*_html(ui.runs_page(items, status, q, query.get("msg", [""])[-1], query.get("err", [""])[-1])))
        if path == "/app/runs/new":
            return self._send(*_html(ui.new_page()))
        match = re.fullmatch(r"/app/runs/([a-f0-9]{12})", path)
        if match:
            item = store.get(match.group(1))
            if not item or item.get("kind") != domain.KIND:
                return self._send(*_html(ui.layout("未找到", ui.empty("记录不存在", "返回列表重新选择一条评测。")), 404))
            runs = store.list_runs(item["id"])
            pending = (store.list_pending(item["id"]) or [None])[0]
            return self._send(*_html(ui.detail_page(item, runs, pending, query.get("msg", [""])[-1], query.get("err", [""])[-1])))
        match = re.fullmatch(r"/app/runs/([a-f0-9]{12})/export", path)
        if match:
            item = store.get(match.group(1))
            if not item or item.get("kind") != domain.KIND:
                return self._send(*_json({"error": "not found"}, 404))
            data = {
                "product": domain.TITLE,
                "version": domain.VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "record": item,
                "runs": store.list_runs(item["id"]),
                "boundary": {
                    "identity_authenticated": False,
                    "receipt_tamper_proof": False,
                    "screen_reader_tested": False,
                    "wcag_full_audit": False,
                    "model_request": provenance.summarize(
                        store.list_runs(item["id"]), store.list_pending_history(item["id"])
                    ),
                    "model_reviewed": bool((item.get("result") or {}).get("model_review")),
                },
            }
            return self._send(*_json(data))
        if path == "/app/ai":
            return self._send(*_html(ui.ai_page(store.list_runs(), store.run_counts())))
        match = re.fullmatch(r"/app/ai/runs/([a-f0-9]{12})", path)
        if match:
            run = store.get_run(match.group(1))
            if not run:
                return self._send(*_html(ui.layout("未找到", ui.empty("AI 记录不存在", "返回 AI 记录列表。")), 404))
            record = store.get(run["record_id"])
            return self._send(*_html(ui.run_detail(run, record, query.get("msg", [""])[-1], query.get("err", [""])[-1])))
        match = re.fullmatch(r"/app/ai/pending/([a-f0-9]{12})", path)
        if match:
            pair = self._pending_record(match.group(1))
            if not pair:
                return self._send(*_html(ui.layout("未找到", ui.empty("待确认请求不存在", "可能已过期或被处理。")), 404))
            pending, record = pair
            if pending["status"] == "completed":
                try:
                    recovered = store.recover_confirmation(pending["id"], record["id"])
                except ValueError as exc:
                    return self._send(*_html(ui.pending_page(pending, record, str(exc)), 409))
                if recovered["kind"] == "run":
                    return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/runs/{recovered['run']['id']}"})
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/pending/{recovered['pending']['id']}"})
            return self._send(*_html(ui.pending_page(pending, record)))
        if path == "/app/settings/ai":
            saved = "设置已保存。" if query.get("saved", [""])[-1] else ""
            return self._send(*_html(ui.settings_page(store.get_settings(), saved, query.get("err", [""])[-1])))
        if path == "/help":
            return self._send(*_html(ui.help_page()))
        if path == "/api/health":
            return self._send(*_json({"status": "ok", "product": domain.TITLE, "version": domain.VERSION}))
        return self._send(*_html(ui.layout("未找到", ui.empty("页面不存在", "检查网址或返回工作台。")), 404))

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        form = self._read_form()
        store = self._store()
        use_case = self._use_case()
        try:
            if path == "/app/runs/create":
                item = use_case.create(form)
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/runs/{item['id']}"})
            match = re.fullmatch(r"/app/runs/([a-f0-9]{12})/tune", path)
            if match:
                item = use_case.tune(match.group(1), form)
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": _msg_location(f"/app/runs/{item['id']}", "已生成调优建议")})
            match = re.fullmatch(r"/app/runs/([a-f0-9]{12})/memo", path)
            if match:
                item = use_case.save_memo(match.group(1), form)
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": _msg_location(f"/app/runs/{item['id']}", "备注已保存")})
            match = re.fullmatch(r"/app/runs/([a-f0-9]{12})/ai/(judge|explain|generate|observe)", path)
            if match:
                item = store.get(match.group(1))
                if not item or item.get("kind") != domain.KIND:
                    raise ValueError("评测记录不存在")
                outcome = ai.preview(store, item, match.group(2), form)
                if outcome["kind"] == "run":
                    return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/runs/{outcome['run']['id']}"})
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/pending/{outcome['pending']['id']}"})
            match = re.fullmatch(r"/app/ai/pending/([a-f0-9]{12})/confirm", path)
            if match:
                record_id = form.get("record_id", "")
                item = store.get(record_id)
                if not item or item.get("kind") != domain.KIND:
                    raise ValueError("评测记录不存在")
                outcome = ai.confirm(store, match.group(1), item)
                if outcome["kind"] == "run":
                    return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/runs/{outcome['run']['id']}"})
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": f"/app/ai/pending/{outcome['pending']['id']}"})
            match = re.fullmatch(r"/app/ai/pending/([a-f0-9]{12})/cancel", path)
            if match:
                record_id = form.get("record_id", "")
                store.cancel_pending(match.group(1), record_id)
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": _msg_location(f"/app/runs/{record_id}", "已取消待确认请求")})
            match = re.fullmatch(r"/app/ai/runs/([a-f0-9]{12})/adopt", path)
            if match:
                run = store.get_run(match.group(1))
                if not run:
                    raise ValueError("AI 记录不存在")
                item = store.get(run["record_id"])
                if not item or item.get("kind") != domain.KIND:
                    raise ValueError("评测记录不存在")
                record_version = form.get("record_version") or str(item["version"])
                updated = store.adopt_model_output(
                    item["id"],
                    run["id"],
                    expected_version=int(record_version),
                )
                return self._send(
                    303,
                    "text/plain; charset=utf-8",
                    "",
                    {"Location": _msg_location(f"/app/runs/{updated['id']}", "模型复核已采纳并写入正式记录")},
                )
            if path == "/app/settings/ai":
                store.save_settings(form, api_key=form.get("api_key", ""), clear_key=bool(form.get("clear_key")))
                return self._send(303, "text/plain; charset=utf-8", "", {"Location": "/app/settings/ai?saved=1"})
        except (ValueError, ai.AIError) as exc:
            if path == "/app/runs/create":
                return self._send(*_html(ui.new_page(form, str(exc)), 400))
            if path == "/app/settings/ai":
                return self._send(*_html(ui.settings_page(store.get_settings(), error=str(exc)), 400))
            if path.startswith("/app/ai/pending/"):
                pair = self._pending_record(path.split("/")[4])
                if pair:
                    return self._send(*_html(ui.pending_page(pair[0], pair[1], str(exc)), 400))
            return self._send(*_html(ui.layout("操作失败", ui.empty("操作未完成", str(exc))), 400))
        except Exception as exc:
            return self._send(*_html(ui.layout("操作失败", ui.empty("操作未完成", str(exc))), 500))
        return self._send(*_html(ui.layout("未找到", ui.empty("页面不存在", "检查网址或返回工作台。")), 404))

    def log_message(self, fmt: str, *args: object) -> None:
        return


def main(argv: list[str] | None = None) -> None:
    global STORE, USE_CASE
    parser = argparse.ArgumentParser(description=domain.TITLE)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default=None)
    args = parser.parse_args(argv)
    STORE = Store(args.db)
    USE_CASE = RunUseCase(STORE)
    server = ThreadingHTTPServer(("0.0.0.0", args.port), Handler)
    print(f"{domain.TITLE} {domain.VERSION} running at http://127.0.0.1:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
