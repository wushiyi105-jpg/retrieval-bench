import tempfile
import unittest
from pathlib import Path

from app import ai, domain
from app.model import ModelResult
from app.store import Store


def form(**overrides):
    values = {
        "dataset": "support-faq-v1",
        "context": "BM25 top-5",
        "queries": "q1 | 退款多久到账 | a,b\nq2 | 发票怎么开 | c\nq3 | 改地址 | d",
        "retrieved": "q1 | b,zzz\nq2 | c\nq3 | d",
    }
    values.update(overrides)
    return values


class FakeGateway:
    def __init__(self, contents):
        self.contents = list(contents)
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        return ModelResult(self.contents.pop(0), 11, 7, 3)


class AITestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "app.db")
        self.item = self.store.save(domain.KIND, form(), domain.create(form()))

    def tearDown(self):
        self.tmp.cleanup()

    def enable_byok(self):
        self.store.save_settings(
            {
                "mode": "byok",
                "base_url": "https://api.example/v1",
                "model_name": "synthetic-model",
                "timeout_seconds": "8",
                "max_output_tokens": "300",
                "daily_limit": "5",
            },
            api_key="sk-synthetic",
        )


class LocalAITest(AITestBase):
    def test_local_judge_writes_run_without_pending(self):
        outcome = ai.preview(self.store, self.item, "judge")
        self.assertEqual(outcome["kind"], "run")
        self.assertEqual(outcome["run"]["provider"], "local")
        self.assertEqual(outcome["run"]["output"]["verdict"], "needs_tuning")
        self.assertEqual(self.store.list_pending(self.item["id"]), [])
        self.assertEqual(len(self.store.list_runs(self.item["id"])), 1)

    def test_local_observe_has_branching_tool_history(self):
        outcome = ai.preview(self.store, self.item, "observe")
        self.assertEqual(outcome["kind"], "run")
        steps = outcome["run"]["output"]["steps"]
        self.assertEqual([step["tool"] for step in steps], ["list_failures", "query_detail", "policy", "finish"])
        self.assertEqual(outcome["run"]["output"]["branch"], "failures")

    def test_local_unknown_capability_rejected(self):
        with self.assertRaises(ValueError):
            ai.preview(self.store, self.item, "unknown")


class BYOKPreviewTest(AITestBase):
    def test_preview_only_writes_pending(self):
        self.enable_byok()
        outcome = ai.preview(self.store, self.item, "judge")
        self.assertEqual(outcome["kind"], "pending")
        pending = outcome["pending"]
        self.assertEqual(pending["status"], "pending")
        self.assertEqual(self.store.list_runs(self.item["id"]), [])
        request = self.store.get_pending(pending["id"])["request_json"]
        self.assertEqual(request["endpoint"], "https://api.example/v1/chat/completions")
        self.assertEqual(request["max_tokens"], 300)
        self.assertEqual(request["timeout"], 8)
        self.assertIn("确认前不会发起网络请求", pending["preview"])

    def test_confirm_uses_gateway_and_writes_byok_run(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        gateway = FakeGateway(
            ['{"verdict":"usable","risk":"low","confidence":0.9,"findings":[],"missing":[],"next_action":"保持"}']
        )
        outcome = ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(outcome["kind"], "run")
        self.assertEqual(outcome["run"]["provider"], "byok")
        self.assertEqual(outcome["run"]["model"], "synthetic-model")
        self.assertEqual(gateway.calls[0]["api_key"], "sk-synthetic")
        self.assertEqual(gateway.calls[0]["base_url"], "https://api.example/v1")
        self.assertEqual(self.store.get_pending(pending["id"])["status"], "completed")
        self.assertEqual(len(self.store.list_runs(self.item["id"])), 1)

    def test_second_confirm_is_rejected(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        gateway = FakeGateway(['{"verdict":"usable","risk":"low","confidence":0.9,"findings":[],"missing":[],"next_action":"保持"}'])
        ai.confirm(self.store, pending["id"], self.item, gateway)
        with self.assertRaises(ValueError):
            ai.confirm(self.store, pending["id"], self.item, gateway)

    def test_stale_snapshot_is_rejected_before_send(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        self.store.update_result(
            self.item["id"], domain.create(form(retrieved="q1 | a,b\nq2 | c\nq3 | d")), expected_version=0
        )
        gateway = FakeGateway(['{"verdict":"usable","risk":"low","confidence":0.9,"findings":[],"missing":[],"next_action":"保持"}'])
        with self.assertRaises(ValueError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(gateway.calls, [])
        self.assertEqual(self.store.get_pending(pending["id"])["status"], "stale")

    def test_invalid_model_json_fails_pending(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        gateway = FakeGateway(["not json"])
        with self.assertRaises(ai.AIError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(self.store.get_pending(pending["id"])["status"], "failed")


class ObserveBYOKTest(AITestBase):
    def test_observe_uses_tool_results_step_by_step(self):
        self.enable_byok()
        gateway = FakeGateway(
            [
                '{"action":"list_failures","args":{},"reason":"先看失败"}',
                '{"action":"query_detail","args":{"qid":"q1"},"reason":"读取缺失"}',
                '{"action":"finish","args":{},"reason":"可以结束"}',
            ]
        )
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        self.assertEqual(pending["step"], 0)
        second = ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(second["kind"], "pending")
        self.assertEqual(second["step"], 1)
        third = ai.confirm(self.store, second["pending"]["id"], self.item, gateway)
        self.assertEqual(third["step"], 2)
        final = ai.confirm(self.store, third["pending"]["id"], self.item, gateway)
        self.assertEqual(final["kind"], "run")
        self.assertEqual([step["tool"] for step in final["run"]["output"]["steps"]], ["list_failures", "query_detail", "finish"])
        self.assertEqual(final["run"]["output"]["steps"][1]["result"]["detail"]["qid"], "q1")
        self.assertEqual(len(gateway.calls), 3)

    def test_unknown_tool_is_rejected(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        gateway = FakeGateway(['{"action":"rm_rf","args":{},"reason":"bad"}'])
        with self.assertRaises(ai.AIError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(self.store.get_pending(pending["id"])["status"], "failed")


class ParseOutputTest(unittest.TestCase):
    def test_json_fence_is_tolerated(self):
        parsed = ai.parse_output("explain", '```json\n{"title":"t","body":"b","citations":["q1"],"uncertainties":[]}\n```')
        self.assertEqual(parsed["citations"], ["q1"])

    def test_invalid_verdict_is_rejected(self):
        with self.assertRaises(ai.AIError):
            ai.parse_output("judge", '{"verdict":"maybe","risk":"low","findings":[]}')


if __name__ == "__main__":
    unittest.main()
