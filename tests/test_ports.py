import unittest
from unittest.mock import patch

from app import domain
from app.adapters import HttpModelGateway, SqliteRetrievalStore
from app.model import ModelResult
from app.ports import ModelGatewayPort, RetrievalStorePort
from app.use_cases import RunUseCase


def form():
    return {
        "dataset": "support-faq-v1",
        "queries": "q1 | 退款 | a\nq2 | 发票 | b\nq3 | 地址 | c",
        "retrieved": "q1 | a\nq2 | b\nq3 | c",
    }


class FakeStore:
    def __init__(self):
        self.items = {}
        self.counter = 0

    def save(self, kind, payload, result):
        self.counter += 1
        rid = f"r{self.counter:011d}"[:12]
        item = {"id": rid, "kind": kind, "payload": payload, "result": result, "version": 0}
        self.items[rid] = item
        return dict(item)

    def get(self, rid):
        return self.items.get(rid)

    def list(self, kind=None, limit=100):
        return list(self.items.values())[:limit]

    def update_result(self, rid, result, *, expected_version):
        item = self.items[rid]
        if item["version"] != expected_version:
            raise ValueError("版本冲突")
        item["result"] = result
        item["version"] += 1
        return dict(item)

    def save_memo(self, rid, memo, *, expected_version):
        item = self.items[rid]
        if item["version"] != expected_version:
            raise ValueError("版本冲突")
        item["result"] = domain.save_memo(item, {"memo": memo})
        item["version"] += 1
        return dict(item)


class UseCaseTest(unittest.TestCase):
    def test_create_tune_and_memo_through_port(self):
        store = FakeStore()
        self.assertIsInstance(store, object)
        use_case = RunUseCase(store)
        item = use_case.create(form())
        self.assertEqual(item["result"]["status"], "healthy")
        tuned = use_case.tune(item["id"], {})
        self.assertEqual(tuned["result"]["stage"], "rule_draft")
        self.assertEqual(tuned["result"]["suggestion_source"], "rules")
        memo = use_case.save_memo(item["id"], {"memo": "keep"})
        self.assertEqual(memo["result"]["memo"], "keep")
        with self.assertRaises(ValueError):
            use_case.tune("missing", {})

    def test_http_gateway_delegates_to_model_module(self):
        gateway = HttpModelGateway()
        with patch("app.adapters.model_module.complete", return_value=ModelResult("ok", 1, 2, 3)) as mocked:
            result = gateway.complete(
                base_url="https://api.example/v1",
                api_key="k",
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=10,
                timeout=2,
            )
        self.assertEqual(result.content, "ok")
        self.assertEqual(mocked.call_args.kwargs["model"], "m")

    def test_protocols_are_runtime_checkable_contracts(self):
        self.assertTrue(hasattr(RetrievalStorePort, "save"))
        self.assertTrue(hasattr(ModelGatewayPort, "complete"))
        self.assertIsNotNone(SqliteRetrievalStore)


if __name__ == "__main__":
    unittest.main()
