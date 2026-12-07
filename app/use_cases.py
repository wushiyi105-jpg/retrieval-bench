"""Run use cases driven by the store port, independent of HTTP and SQLite."""
from __future__ import annotations

from typing import Any

from . import domain
from .ports import RetrievalStorePort


class RunUseCase:
    def __init__(self, store: RetrievalStorePort):
        self.store = store

    def create(self, form: dict[str, Any]) -> dict[str, Any]:
        result = domain.create(form)
        return self.store.save(domain.KIND, form, result)

    def tune(self, rid: str, form: dict[str, Any]) -> dict[str, Any]:
        item = self.store.get(rid)
        if not item or item.get("kind") != domain.KIND:
            raise ValueError("评测记录不存在")
        result = domain.act(item, "tune", form)
        return self.store.update_result(rid, result, expected_version=int(item["version"]))

    def save_memo(self, rid: str, form: dict[str, Any]) -> dict[str, Any]:
        item = self.store.get(rid)
        if not item or item.get("kind") != domain.KIND:
            raise ValueError("评测记录不存在")
        return self.store.save_memo(rid, str(form.get("memo", "")), expected_version=int(item["version"]))
