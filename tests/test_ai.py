import json
import sqlite3
import subprocess
import sys
import tempfile
import threading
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


class BranchingGateway:
    """Choose the next tool from the observation result in the next request."""

    def __init__(self):
        self.calls = []
        self.prompts = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        prompt = json.loads(kwargs["messages"][1]["content"])
        self.prompts.append(prompt)
        history = prompt.get("history", [])
        if not history:
            action, args, reason = "list_failures", {}, "先看实际失败数量"
        else:
            last = history[-1]
            result = last.get("result", {})
            if last["tool"] == "list_failures":
                if result.get("count"):
                    action = "query_detail"
                    args = {"qid": result["failures"][0]["qid"]}
                    reason = "失败数量大于零，读取首个失败查询"
                else:
                    action, args, reason = "finish", {}, "失败数量为零，直接结束"
            elif last["tool"] == "query_detail":
                if result.get("detail", {}).get("missing"):
                    action, args, reason = "policy", {}, "确实存在缺失项，读取阈值"
                else:
                    action, args, reason = "finish", {}, "没有缺失项，结束"
            elif last["tool"] == "policy":
                action, args, reason = "finish", {}, "已核对阈值，结束"
            else:
                action, args, reason = "finish", {}, "已有足够观察"
        content = json.dumps({"action": action, "args": args, "reason": reason}, ensure_ascii=False)
        return ModelResult(content, 11, 7, 3)


class MutatingGateway:
    """Change model settings after the response but before the atomic commit."""

    def __init__(self, store):
        self.store = store
        self.calls = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        self.store.save_settings(
            {
                "mode": "byok",
                "base_url": "https://api.example/v1",
                "model_name": "changed-during-call",
                "timeout_seconds": "8",
                "max_output_tokens": "300",
                "daily_limit": "5",
            }
        )
        return ModelResult('{"action":"list_failures","args":{},"reason":"先看失败"}', 11, 7, 3)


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
    def test_local_ai_is_unavailable_and_writes_nothing(self):
        for capability in ("judge", "explain", "generate", "observe"):
            with self.assertRaises(ai.AIError):
                ai.preview(self.store, self.item, capability)
        self.assertEqual(self.store.list_pending(self.item["id"]), [])
        self.assertEqual(self.store.list_runs(self.item["id"]), [])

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

    def test_second_confirm_returns_same_run_without_resend(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        gateway = FakeGateway(['{"verdict":"usable","risk":"low","confidence":0.9,"findings":[],"missing":[],"next_action":"保持"}'])
        first = ai.confirm(self.store, pending["id"], self.item, gateway)
        quiet = FakeGateway([])
        second = ai.confirm(self.store, pending["id"], self.item, quiet)
        self.assertEqual(second["kind"], "run")
        self.assertEqual(second["run"]["id"], first["run"]["id"])
        self.assertEqual(quiet.calls, [])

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

    def test_observe_branches_on_actual_failure_results(self):
        self.enable_byok()
        gateway = BranchingGateway()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(self.store, pending["id"], self.item, gateway)
        second = ai.confirm(self.store, first["pending"]["id"], self.item, gateway)
        third = ai.confirm(self.store, second["pending"]["id"], self.item, gateway)
        final = ai.confirm(self.store, third["pending"]["id"], self.item, gateway)
        self.assertEqual(final["kind"], "run")
        self.assertEqual(
            [step["tool"] for step in final["run"]["output"]["steps"]],
            ["list_failures", "query_detail", "policy", "finish"],
        )
        self.assertEqual(gateway.prompts[1]["history"][0]["tool"], "list_failures")
        self.assertEqual(gateway.prompts[1]["history"][0]["result"]["count"], 1)
        self.assertIn("a", gateway.prompts[2]["history"][1]["result"]["detail"]["missing"])
        self.assertEqual(gateway.prompts[3]["history"][2]["result"]["tool"], "policy")

    def test_observe_clean_branch_finishes_without_detail(self):
        self.enable_byok()
        clean = self.store.save(
            domain.KIND,
            form(retrieved="q1 | a,b\nq2 | c\nq3 | d"),
            domain.create(form(retrieved="q1 | a,b\nq2 | c\nq3 | d")),
        )
        gateway = BranchingGateway()
        pending = ai.preview(self.store, clean, "observe")["pending"]
        second = ai.confirm(self.store, pending["id"], clean, gateway)
        final = ai.confirm(self.store, second["pending"]["id"], clean, gateway)
        self.assertEqual(final["kind"], "run")
        self.assertEqual([step["tool"] for step in final["run"]["output"]["steps"]], ["list_failures", "finish"])
        self.assertEqual(gateway.prompts[1]["history"][0]["result"]["count"], 0)
        self.assertEqual(len(gateway.calls), 2)

    def test_step_and_next_pending_are_atomic(self):
        self.enable_byok()
        conn = sqlite3.connect(self.store.path)
        conn.executescript(
            "CREATE TRIGGER injected_next_failure BEFORE INSERT ON ai_pending "
            "WHEN NEW.step = 1 BEGIN SELECT RAISE(ABORT, 'injected next failure'); END;"
        )
        conn.commit()
        conn.close()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        gateway = FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}'])
        with self.assertRaises(ai.AIError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        check = sqlite3.connect(self.store.path)
        try:
            rows = check.execute("SELECT status, next_pending_id, run_id FROM ai_pending").fetchall()
        finally:
            check.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "failed")
        self.assertEqual(rows[0][1], "")
        self.assertEqual(rows[0][2], "")
        self.assertEqual(self.store.list_runs(self.item["id"]), [])

    def test_restart_recovers_completed_step_and_next_pending_without_send(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(
            self.store,
            pending["id"],
            self.item,
            FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}']),
        )
        restarted = Store(self.store.path)
        item = restarted.get(self.item["id"])
        gateway = FakeGateway([])
        recovered = ai.confirm(restarted, pending["id"], item, gateway)
        self.assertEqual(recovered["kind"], "pending")
        self.assertEqual(recovered["pending"]["id"], first["pending"]["id"])
        self.assertEqual(gateway.calls, [])

    def test_fresh_process_recovers_completed_step_from_sqlite(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(
            self.store,
            pending["id"],
            self.item,
            FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}']),
        )
        script = (
            "import json,sys\n"
            "from app.store import Store\n"
            "store=Store(sys.argv[1])\n"
            "print(json.dumps(store.recover_confirmation(sys.argv[2], sys.argv[3]), ensure_ascii=False))\n"
        )
        completed = subprocess.run(
            [sys.executable, "-c", script, str(self.store.path), pending["id"], self.item["id"]],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)
        payload = json.loads(completed.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["kind"], "pending")
        self.assertEqual(payload["pending"]["id"], first["pending"]["id"])

    def test_duplicate_completed_observation_returns_same_final_run(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        gateway = FakeGateway(
            [
                '{"action":"list_failures","args":{},"reason":"先看失败"}',
                '{"action":"query_detail","args":{"qid":"q1"},"reason":"读取缺失"}',
                '{"action":"finish","args":{},"reason":"可以结束"}',
            ]
        )
        second = ai.confirm(self.store, pending["id"], self.item, gateway)
        third = ai.confirm(self.store, second["pending"]["id"], self.item, gateway)
        final = ai.confirm(self.store, third["pending"]["id"], self.item, gateway)
        quiet = FakeGateway([])
        recovered = ai.confirm(self.store, pending["id"], self.item, quiet)
        self.assertEqual(recovered["kind"], "run")
        self.assertEqual(recovered["run"]["id"], final["run"]["id"])
        self.assertEqual(quiet.calls, [])

    def test_concurrent_recovery_returns_same_next_without_send(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(
            self.store,
            pending["id"],
            self.item,
            FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}']),
        )
        results = []
        errors = []
        barrier = threading.Barrier(2)

        def worker():
            barrier.wait()
            try:
                results.append(self.store.recover_confirmation(pending["id"], self.item["id"]))
            except Exception as exc:  # pragma: no cover - failure path asserted below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertEqual([item["pending"]["id"] for item in results], [first["pending"]["id"]] * 2)

    def test_next_pending_rejects_config_change_without_sending(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(
            self.store,
            pending["id"],
            self.item,
            FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}']),
        )
        self.store.save_settings(
            {
                "mode": "byok",
                "base_url": "https://api.example/v1",
                "model_name": "changed-after-preview",
                "timeout_seconds": "8",
                "max_output_tokens": "300",
                "daily_limit": "5",
            }
        )
        gateway = FakeGateway([])
        with self.assertRaises(ValueError):
            ai.confirm(self.store, first["pending"]["id"], self.item, gateway)
        self.assertEqual(gateway.calls, [])
        self.assertEqual(self.store.get_pending(first["pending"]["id"])["status"], "stale")

    def test_next_pending_rejects_record_change_without_sending(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        first = ai.confirm(
            self.store,
            pending["id"],
            self.item,
            FakeGateway(['{"action":"list_failures","args":{},"reason":"先看失败"}']),
        )
        self.store.update_result(
            self.item["id"],
            domain.create(form(retrieved="q1 | a,b\nq2 | c\nq3 | d")),
            expected_version=0,
        )
        gateway = FakeGateway([])
        with self.assertRaises(ValueError):
            ai.confirm(self.store, first["pending"]["id"], self.item, gateway)
        self.assertEqual(gateway.calls, [])
        self.assertEqual(self.store.get_pending(first["pending"]["id"])["status"], "stale")

    def test_config_race_before_atomic_commit_rejects_without_next(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        gateway = MutatingGateway(self.store)
        with self.assertRaises(ValueError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        check = sqlite3.connect(self.store.path)
        try:
            rows = check.execute("SELECT status, next_pending_id, run_id FROM ai_pending").fetchall()
        finally:
            check.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "failed")
        self.assertEqual(rows[0][1], "")
        self.assertEqual(rows[0][2], "")
        self.assertEqual(self.store.list_runs(self.item["id"]), [])

    def test_unknown_tool_is_rejected(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "observe")["pending"]
        gateway = FakeGateway(['{"action":"rm_rf","args":{},"reason":"bad"}'])
        with self.assertRaises(ai.AIError):
            ai.confirm(self.store, pending["id"], self.item, gateway)
        self.assertEqual(self.store.get_pending(pending["id"])["status"], "failed")


class AdoptionTest(AITestBase):
    def test_generate_is_reviewed_and_adopted_into_record(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "generate")["pending"]
        gateway = FakeGateway(
            [
                json.dumps(
                    {
                        "title": "下一轮调优",
                        "body": "补入缺失文档 a，再用同一查询集回归。",
                        "suggestions": [{"qid": "q1", "suggestion": "补入 a 并检查同义词"}],
                        "editable": True,
                    },
                    ensure_ascii=False,
                )
            ]
        )
        confirmed = ai.confirm(self.store, pending["id"], self.item, gateway)
        record = self.store.adopt_model_output(
            self.item["id"],
            confirmed["run"]["id"],
            expected_version=0,
        )
        review = record["result"]["model_review"]["generate"]
        self.assertEqual(review["run_id"], confirmed["run"]["id"])
        self.assertEqual(review["output"]["suggestions"][0]["qid"], "q1")
        self.assertEqual(record["result"]["stage"], "model_reviewed")
        self.assertIn("模型复核", record["result"]["summary"])
        self.assertNotEqual(
            domain.digest(domain.snapshot(self.item["result"])),
            domain.digest(domain.snapshot(record["result"])),
        )

    def test_adoption_is_idempotent_and_record_bound(self):
        self.enable_byok()
        pending = ai.preview(self.store, self.item, "judge")["pending"]
        gateway = FakeGateway(
            ['{"verdict":"usable","risk":"low","confidence":0.9,"findings":[],"next_action":"继续观察"}']
        )
        confirmed = ai.confirm(self.store, pending["id"], self.item, gateway)
        first = self.store.adopt_model_output(
            self.item["id"],
            confirmed["run"]["id"],
            expected_version=0,
        )
        second = self.store.adopt_model_output(
            self.item["id"],
            confirmed["run"]["id"],
            expected_version=first["version"],
        )
        self.assertEqual(second["version"], first["version"])
        other = self.store.save(domain.KIND, form(), domain.create(form()))
        with self.assertRaises(ValueError):
            self.store.adopt_model_output(other["id"], confirmed["run"]["id"], expected_version=0)

    def test_local_run_cannot_be_adopted(self):
        run = self.store.save_run(
            self.item["id"],
            "judge",
            {},
            {"verdict": "usable", "risk": "low", "findings": [], "next_action": "保持"},
            provider="local",
            model="local",
        )
        with self.assertRaises(ValueError):
            self.store.adopt_model_output(self.item["id"], run["id"], expected_version=0)


class ParseOutputTest(unittest.TestCase):
    def test_json_fence_is_tolerated(self):
        parsed = ai.parse_output("explain", '```json\n{"title":"t","body":"b","citations":["q1"],"uncertainties":[]}\n```')
        self.assertEqual(parsed["citations"], ["q1"])

    def test_invalid_verdict_is_rejected(self):
        with self.assertRaises(ai.AIError):
            ai.parse_output("judge", '{"verdict":"maybe","risk":"low","findings":[]}')

    def test_empty_generate_output_is_rejected(self):
        with self.assertRaises(ai.AIError):
            ai.parse_output("generate", '{"title":"","body":"","suggestions":[],"editable":true}')
        with self.assertRaises(ai.AIError):
            ai.parse_output("generate", '{"title":"t","body":"b","suggestions":[{"qid":"q1","suggestion":""}]}')

    def test_empty_explain_output_is_rejected(self):
        with self.assertRaises(ai.AIError):
            ai.parse_output("explain", '{"title":"","body":"","citations":[],"uncertainties":[]}')


if __name__ == "__main__":
    unittest.main()
