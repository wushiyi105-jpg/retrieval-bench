import unittest

from app import domain


def build(**overrides):
    values = {
        "dataset": "support-faq-v1",
        "queries": "q1 | 退款多久到账 | a,b\nq2 | 发票怎么开 | c",
        "retrieved": "q1 | b,zzz\nq2 | c",
    }
    values.update(overrides)
    return domain.create(values)


class DomainMetricTest(unittest.TestCase):
    def test_recall_mrr_precision_and_failure_detail(self):
        result = build()
        detail = result["details"][0]
        self.assertEqual(detail["recall"], 0.5)
        self.assertEqual(detail["rr"], 1.0)
        self.assertEqual(detail["precision"], 0.5)
        self.assertEqual(detail["missing"], ["a"])
        self.assertEqual(result["aggregate"]["recall"], 0.75)
        self.assertEqual(result["aggregate"]["mrr"], 1.0)
        self.assertEqual(result["aggregate"]["hit_queries"], 2)
        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(len(result["failures"]), 1)

    def test_no_retrieval_is_critical(self):
        result = build(retrieved="q1 | zzz\nq2 | zzz")
        self.assertEqual(result["aggregate"]["recall"], 0.0)
        self.assertEqual(result["status"], "critical")

    def test_all_hit_is_healthy(self):
        result = build()
        self.assertEqual(result["status"], "needs_attention")
        healthy = domain.create(
            {"dataset": "ok", "queries": "q1 | a | a\nq2 | b | b\nq3 | c | c", "retrieved": "q1 | a\nq2 | b\nq3 | c"}
        )
        self.assertEqual(healthy["status"], "healthy")
        self.assertEqual(healthy["aggregate"]["failures"], 0)

    def test_missing_result_line_is_zero_not_guessed(self):
        result = build(retrieved="")
        self.assertEqual(result["aggregate"]["hit_queries"], 0)
        self.assertEqual(result["aggregate"]["recall"], 0.0)


class DomainValidationTest(unittest.TestCase):
    def test_dataset_bounds(self):
        with self.assertRaises(ValueError):
            build(dataset="x")
        with self.assertRaises(ValueError):
            build(dataset="x" * 81)

    def test_query_shape_and_duplicate_qid(self):
        with self.assertRaises(ValueError):
            build(queries="q1 | only two")
        with self.assertRaises(ValueError):
            build(queries="q1 | a | d\nq1 | b | e")

    def test_unknown_and_duplicate_result_qid(self):
        with self.assertRaises(ValueError):
            build(retrieved="q9 | a")
        with self.assertRaises(ValueError):
            build(retrieved="q1 | a\nq1 | b")

    def test_doc_count_and_duplicate_docs(self):
        with self.assertRaises(ValueError):
            build(queries="q1 | a | " + ",".join(f"d{i}" for i in range(21)))
        with self.assertRaises(ValueError):
            build(queries="q1 | a | d1,d1")

    def test_qid_charset(self):
        with self.assertRaises(ValueError):
            build(queries="q 1 | a | d1")

    def test_context_limit(self):
        with self.assertRaises(ValueError):
            build(context="x" * 601)


class DomainActionTest(unittest.TestCase):
    def test_tune_and_memo(self):
        result = build()
        tuned = domain.act({"result": result}, "tune", {})
        self.assertEqual(tuned["stage"], "rule_draft")
        self.assertEqual(tuned["suggestion_source"], "rules")
        self.assertTrue(tuned["suggestions"])
        annotated = domain.save_memo({"result": tuned}, {"memo": "先补 a"})
        self.assertEqual(annotated["stage"], "annotated")
        self.assertEqual(annotated["memo"], "先补 a")
        with self.assertRaises(ValueError):
            domain.save_memo({"result": tuned}, {"memo": "   "})

    def test_snapshot_and_digest_are_stable(self):
        result = build()
        self.assertEqual(domain.digest(domain.snapshot(result)), domain.digest(domain.snapshot(dict(result))))
        self.assertNotEqual(domain.digest({"a": 1}), domain.digest({"a": 2}))


class DomainModelReviewTest(unittest.TestCase):
    def test_substantive_output_rules(self):
        result = build()
        self.assertFalse(domain.substantive_model_output("generate", {"title": "", "body": "", "suggestions": []}, result))
        self.assertFalse(
            domain.substantive_model_output(
                "generate",
                {"title": "t", "body": "b", "suggestions": [{"qid": "q9", "suggestion": "x"}]},
                result,
            )
        )
        self.assertTrue(
            domain.substantive_model_output(
                "generate",
                {"title": "t", "body": "b", "suggestions": [{"qid": "q1", "suggestion": "补 a"}]},
                result,
            )
        )
        self.assertFalse(domain.substantive_model_output("judge", {"verdict": "usable", "risk": "low"}, result))

    def test_adopt_model_output_enters_record_and_snapshot(self):
        result = build()
        run = {
            "id": "run1",
            "capability": "generate",
            "provider": "byok",
            "model": "synthetic",
            "created_at": "2026-12-09T00:00:00+00:00",
            "output": {"title": "t", "body": "b", "suggestions": [{"qid": "q1", "suggestion": "补 a"}]},
        }
        updated = domain.adopt_model_output(result, run)
        self.assertEqual(updated["model_review"]["generate"]["run_id"], "run1")
        self.assertEqual(updated["stage"], "model_reviewed")
        self.assertIn("model_review", domain.snapshot(updated))
        run["provider"] = "local"
        with self.assertRaises(ValueError):
            domain.adopt_model_output(result, run)

    def test_tools_and_unknown_tool(self):
        result = build()
        failures = domain.run_tool(result, "list_failures")
        self.assertEqual(failures["count"], 1)
        detail = domain.run_tool(result, "query_detail", {"qid": "q1"})
        self.assertEqual(detail["detail"]["missing"], ["a"])
        with self.assertRaises(ValueError):
            domain.run_tool(result, "query_detail", {"qid": "nope"})
        with self.assertRaises(ValueError):
            domain.run_tool(result, "drop_table")

    def test_demo_has_created_and_action(self):
        demo = domain.demo()
        self.assertIn("created", demo)
        self.assertIn("action", demo)
        self.assertGreaterEqual(demo["created"]["aggregate"]["queries"], 3)


if __name__ == "__main__":
    unittest.main()
