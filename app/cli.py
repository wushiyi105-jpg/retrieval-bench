from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from . import __version__, ai, domain, provenance
from .store import Store


def _print(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=f"{domain.TITLE} {__version__}")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--db", default=None)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="运行内置端到端示例")
    list_cmd = sub.add_parser("list", help="列出评测记录")
    list_cmd.add_argument("--limit", type=int, default=50)
    show = sub.add_parser("show", help="查看一条评测记录")
    show.add_argument("record_id")
    export = sub.add_parser("export", help="导出 JSON")
    export.add_argument("record_id")
    export.add_argument("--out", default="")
    sub.add_parser("settings", help="查看模型设置（不显示 Key）")
    sub.add_parser("ai", help="对 demo 数据运行一次判断（需在设置中配置 BYOK）")
    serve = sub.add_parser("serve", help="启动本地工作台")
    serve.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)

    if args.command == "demo":
        result = domain.demo()
        _print(result)
        return

    if args.command == "ai":
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "demo.db"))
            created = domain.demo()["created"]
            item = store.save(
                domain.KIND,
                {"dataset": created["dataset"], "queries": "", "retrieved": ""},
                created,
            )
            try:
                _print(ai.preview(store, item, "judge"))
            except ai.AIError as exc:
                _print({"status": "model_unavailable", "error": str(exc)})
                raise SystemExit(2) from exc
        return

    store = Store(args.db)
    if args.command == "list":
        _print(store.list(domain.KIND, limit=args.limit))
        return
    if args.command == "show":
        item = store.get(args.record_id)
        if not item:
            raise SystemExit("记录不存在")
        _print(item)
        return
    if args.command == "export":
        item = store.get(args.record_id)
        if not item:
            raise SystemExit("记录不存在")
        data = {
            "product": domain.TITLE,
            "version": domain.VERSION,
            "record": item,
            "runs": store.list_runs(item["id"]),
            "boundary": {
                "identity_authenticated": False,
                "model_request": provenance.summarize(
                    store.list_runs(item["id"]), store.list_pending_history(item["id"])
                ),
            },
        }
        text = json.dumps(data, ensure_ascii=False, indent=2)
        if args.out:
            Path(args.out).write_text(text + "\n", encoding="utf-8")
            print(args.out)
        else:
            print(text)
        return
    if args.command == "settings":
        settings = store.get_settings()
        settings["api_key_saved"] = bool(settings.pop("api_key", ""))
        _print(settings)
        return
    if args.command == "serve":
        from .server import main as serve_main

        serve_main(["--port", str(args.port)] + (["--db", args.db] if args.db else []))
        return
    raise SystemExit("未知命令")


if __name__ == "__main__":
    main()
