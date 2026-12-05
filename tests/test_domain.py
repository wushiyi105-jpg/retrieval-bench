import unittest
from app import domain


class RetrievalBenchTest(unittest.TestCase):
    def test_recall_and_mrr(self):
        result = domain.create({"dataset": "d", "queries": "q1 | x | a,b", "retrieved": "q1 | b,c"})
        self.assertEqual(result["recall"], 0.5)
        self.assertEqual(result["mrr"], 1.0)

    def test_tune_lists_missing_doc(self):
        result = domain.create({"dataset": "d", "queries": "q1 | x | a,b", "retrieved": "q1 | b"})
        tuned = domain.act({"result": result}, "tune", {})
        self.assertEqual(tuned["suggestions"][0]["qid"], "q1")
        self.assertIn("a", tuned["suggestions"][0]["suggestion"])
