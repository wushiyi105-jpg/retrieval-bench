import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app import domain, migrations
from app.store import Store


def form(**overrides):
    values = {
        "dataset": "support-faq-v1",
        "context": "BM25 top-5",
        "queries": "q1 | 退款多久到账 | a,b\nq2 | 发票怎么开 | c",
        "retrieved": "q1 | b,zzz\nq2 | c",
    }
    values.update(overrides)
    return values


class StoreRecordTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "app.db"
        self.store = Store(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_get_list_and_dashboard(self):
        item = self.store.save(domain.KIND, form(), domain.create(form()))
        self.assertEqual(item["version"], 0)
        self.assertEqual(item["result"]["status"], "needs_attention")
        self.assertEqual(self.store.get(item["id"])["id"], item["id"])
        self.assertEqual(len(self.store.list(domain.KIND)), 1)
        counts = self.store.dashboard()
        self.assertEqual(counts["runs"], 1)
        self.assertEqual(counts["needs_attention"], 1)

    def test_versioned_update_and_memo(self):
        item = self.store.save(domain.KIND, form(), domain.create(form()))
        first = self.store.update_result(item["id"], domain.create(form(retrieved="q1 | a,b\nq2 | c")), expected_version=0)
        self.assertEqual(first["version"], 1)
        self.assertEqual(first["result"]["status"], "healthy")
        with self.assertRaises(ValueError):
            self.store.update_result(item["id"], first["result"], expected_version=0)
        memo = self.store.save_memo(item["id"], "补同义词后重跑", expected_version=1)
        self.assertEqual(memo["version"], 2)
        self.assertEqual(memo["result"]["memo"], "补同义词后重跑")
        with self.assertRaises(ValueError):
            self.store.save_memo(item["id"], "again", expected_version=1)

    def test_save_memo_rejects_blank(self):
        item = self.store.save(domain.KIND, form(), domain.create(form()))
        with self.assertRaises(ValueError):
            self.store.save_memo(item["id"], " ", expected_version=0)


class StoreSettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "app.db")

    def tearDown(self):
        self.tmp.cleanup()

    def test_local_defaults_and_generation(self):
        settings = self.store.get_settings()
        self.assertEqual(settings["mode"], "local")
        self.assertFalse(settings["api_key_saved"])
        updated = self.store.save_settings({"mode": "local", "base_url": "https://api.example/v1", "model_name": "m"})
        self.assertEqual(updated["settings_generation"], 1)
        self.assertEqual(updated["base_url"], "https://api.example/v1")

    def test_byok_key_is_encrypted_and_fingerprinted(self):
        settings = self.store.save_settings(
            {"mode": "byok", "base_url": "https://api.example/v1", "model_name": "m", "timeout_seconds": "9"},
            api_key="sk-secret-value",
        )
        self.assertTrue(settings["api_key_saved"])
        self.assertEqual(len(settings["api_key_fingerprint"]), 12)
        self.assertEqual(self.store.get_api_key(), "sk-secret-value")
        conn = sqlite3.connect(self.store.path)
        try:
            raw = conn.execute("SELECT value FROM settings WHERE key='api_key_ciphertext'").fetchone()[0]
        finally:
            conn.close()
        self.assertNotIn("sk-secret-value", raw)
        self.assertTrue(raw.startswith("v1."))

    def test_byok_requires_a_key_and_clear_key(self):
        with self.assertRaises(ValueError):
            self.store.save_settings({"mode": "byok", "base_url": "https://api.example/v1", "model_name": "m"})
        self.store.save_settings({"mode": "local"}, api_key="sk-one")
        with self.assertRaises(ValueError):
            self.store.save_settings(
                {"mode": "byok", "base_url": "https://api.example/v1", "model_name": "m"}, clear_key=True
            )

    def test_config_snapshot_has_no_plaintext_key(self):
        self.store.save_settings(
            {"mode": "byok", "base_url": "https://api.example/v1", "model_name": "m"}, api_key="sk-another"
        )
        snapshot = self.store.config_snapshot()
        self.assertEqual(snapshot["key_fingerprint"], self.store.key_fingerprint())
        self.assertNotIn("api_key", snapshot)
        self.assertNotIn("sk-another", json.dumps(snapshot))


class StoreMigrationTest(unittest.TestCase):
    def test_old_records_table_migrates_to_latest(self):
        tmp = tempfile.TemporaryDirectory()
        db = Path(tmp.name) / "old.db"
        conn = sqlite3.connect(db)
        conn.executescript(
            "CREATE TABLE records (id TEXT PRIMARY KEY, kind TEXT NOT NULL, payload TEXT NOT NULL, "
            "result TEXT NOT NULL, created_at TEXT NOT NULL);"
            "INSERT INTO records VALUES ('old1','retrieval_run','{}','{}','2026-01-01T00:00:00+00:00');"
        )
        conn.commit()
        conn.close()
        store = Store(db)
        check = sqlite3.connect(db)
        try:
            version = migrations.schema_version(check)
            columns = {row[1] for row in check.execute("PRAGMA table_info(records)").fetchall()}
            pending_columns = {row[1] for row in check.execute("PRAGMA table_info(ai_pending)").fetchall()}
            run_columns = {row[1] for row in check.execute("PRAGMA table_info(ai_runs)").fetchall()}
        finally:
            check.close()
        self.assertEqual(version, migrations.LATEST)
        self.assertIn("version", columns)
        self.assertIn("updated_at", columns)
        self.assertTrue({"run_id", "previous_pending_id", "next_pending_id"} <= pending_columns)
        provenance_columns = {"transport", "request_sent", "response_received", "http_status", "endpoint_origin", "response_at"}
        self.assertTrue(provenance_columns <= pending_columns)
        self.assertTrue(provenance_columns <= run_columns)
        self.assertEqual(store.get("old1")["version"], 0)
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
