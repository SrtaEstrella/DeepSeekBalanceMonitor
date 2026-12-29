"""Unit tests for Phase 2: atomic config, log rotation, backup validation,
120s dedup, schema v2 migration, cycle usages, and widget server hardening."""
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import Mock, patch

from src.core import backup, config, paths, storage
from src.core.app_state import AppState
from src.integrations import widget_server


class ConfigAndLogTests(unittest.TestCase):
    def test_save_config_is_atomic_and_leaves_no_temp_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg_file = root / "config.json"
            with patch.object(config, "CONFIG_DIR", root), \
                 patch.object(config, "CONFIG_FILE", cfg_file), \
                 patch.object(config, "log", lambda *_a, **_k: None):
                config.save_config({**config.DEFAULT_CONFIG, "interval_minutes": 15, "api_key": "sk-secret"})
                data = json.loads(cfg_file.read_text(encoding="utf-8"))
                self.assertEqual(data["interval_minutes"], 15)
                self.assertEqual(data["api_key"], "")
                temps = list(root.glob(".config.*.tmp"))
                self.assertEqual(temps, [])

    def test_widget_order_normalization_and_sorting(self):
        cfg = {
            **config.DEFAULT_CONFIG,
            "apis": [
                {"id": "a1", "platform": "deepseek", "mode": "payg", "show_in_widget": True},
                {"id": "a2", "platform": "opencode_go", "mode": "package", "show_in_widget": False},
                {"id": "a3", "platform": "mimo", "mode": "payg", "show_in_widget": True},
            ],
            "widget_order": ["a3", "deleted", "a2", "a3"],
        }
        # Hidden account `a2` stays in order so un-hiding restores its position.
        self.assertEqual(config.normalize_widget_order(cfg), ["a3", "a2"])
        ordered = [a["id"] for a in config.widget_accounts(cfg)]
        self.assertEqual(ordered, ["a3", "a1"])

    def test_billing_day_is_clamped_during_normalize(self):
        cfg = {
            **config.DEFAULT_CONFIG,
            "apis": [
                {"id": "a1", "billing_day": 45},
                {"id": "a2", "billing_day": 0},
                {"id": "a3", "billing_day": ""},
            ],
        }
        config.normalize_config(cfg)
        self.assertEqual([a["billing_day"] for a in cfg["apis"]], [31, 1, None])

    def test_log_rotates_and_redacts_secrets_and_newlines(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_file = root / "app.log"
            log_file.write_bytes(b"x" * (paths.MAX_LOG_BYTES + 10))
            with patch.object(paths, "CONFIG_DIR", root), patch.object(paths, "LOG_FILE", log_file):
                paths.log("line1\nsk-1234567890abcdef")
            self.assertTrue((root / "app.log.1").exists())
            content = log_file.read_text(encoding="utf-8")
            self.assertNotIn("sk-1234567890abcdef", content)
            self.assertIn("[REDACTED]", content)
            self.assertEqual(len(content.strip().splitlines()), 1)


class BackupHardeningTests(unittest.TestCase):
    def test_backup_now_uses_atomic_rename_and_rejects_self_restore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "config.json"
            db = root / "balance_history.db"
            keyfile = root / ".keyfile"
            cfg.write_text("{}", encoding="utf-8")
            sqlite3.connect(str(db)).close()
            import base64
            keyfile.write_bytes(base64.urlsafe_b64encode(b"k" * 32))

            with patch.object(backup, "CONFIG_DIR", root), \
                 patch.object(backup, "BACKUP_DIR", root / "backups"), \
                 patch.object(backup, "CONFIG_FILE", cfg), \
                 patch.object(backup, "DB_FILE", db), \
                 patch.object(backup, "PENDING", root / ".restore-pending"), \
                 patch.object(backup, "_files", lambda: [cfg, db, keyfile]), \
                 patch.object(backup, "log", lambda *_a, **_k: None):
                out = backup.backup_now()
                self.assertTrue((out / "config.json").exists())
                self.assertEqual(list((root / "backups").glob(".tmp-*")), [])
                with self.assertRaises(ValueError):
                    backup.request_restore(root)
                # Bad keyfile is rejected
                bad_dir = root / "bad_backup"
                bad_dir.mkdir()
                (bad_dir / "config.json").write_text("{}", encoding="utf-8")
                (bad_dir / "balance_history.db").write_bytes(b"")
                (bad_dir / ".keyfile").write_bytes(b"not-valid-key")
                with self.assertRaises(ValueError):
                    backup.request_restore(bad_dir)


class StorageMigrationAndStatsTests(unittest.TestCase):
    def _setup_db(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        db = root / "balance_history.db"
        p_dir = patch.object(storage, "CONFIG_DIR", root)
        p_db = patch.object(storage, "DB_FILE", db)
        p_dir.start()
        p_db.start()
        self.addCleanup(p_dir.stop)
        self.addCleanup(p_db.stop)
        return db

    def test_schema_v2_adds_four_package_columns_and_sets_user_version(self):
        db = self._setup_db()
        conn = sqlite3.connect(str(db))
        conn.execute("""
            CREATE TABLE package_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                api_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                h5_percent REAL, h5_reset INTEGER,
                weekly_percent REAL, weekly_reset INTEGER,
                monthly_percent REAL, monthly_reset INTEGER,
                service_status TEXT
            )
        """)
        conn.commit()
        conn.close()

        conn2 = storage._connect_package()
        try:
            ver = conn2.execute("PRAGMA user_version").fetchone()[0]
            cols = {r[1] for r in conn2.execute("PRAGMA table_info(package_history)").fetchall()}
        finally:
            conn2.close()
        self.assertEqual(ver, storage.SCHEMA_VERSION)
        for col in ("monthly_code_percent", "monthly_code_reset", "primary_used", "primary_cap"):
            self.assertIn(col, cols)

    def test_120s_dedup_for_balance_and_package(self):
        self._setup_db()
        self.assertTrue(storage.save_balance_record("CNY", 10.0, 10.0, 0.0, api_id="a1", timestamp="2026-12-01 10:00:00"))
        self.assertFalse(storage.save_balance_record("CNY", 9.9, 9.9, 0.0, api_id="a1", timestamp="2026-12-01 10:01:30"))
        self.assertTrue(storage.save_balance_record("CNY", 9.8, 9.8, 0.0, api_id="a1", timestamp="2026-12-01 10:02:00"))

        self.assertTrue(storage.save_package_record("p1", 10, 0, 20, 0, 30, 0, timestamp="2026-12-01 10:00:00"))
        self.assertFalse(storage.save_package_record("p1", 11, 0, 21, 0, 31, 0, timestamp="2026-12-01 10:01:00"))
        self.assertTrue(storage.save_package_record("p1", 12, 0, 22, 0, 32, 0, timestamp="2026-12-01 10:02:05"))

    def test_today_spend_uses_total_and_isolates_currency(self):
        self._setup_db()
        today = date.today().isoformat()
        storage.save_balance_record("CNY", 10.0, 5.0, 5.0, api_id="a1", timestamp=f"{today} 01:00:00")
        storage.save_balance_record("USD", 100.0, 100.0, 0.0, api_id="a1", timestamp=f"{today} 01:05:00")
        storage.save_balance_record("CNY", 8.5, 5.0, 3.5, api_id="a1", timestamp=f"{today} 02:00:00")
        # Drawn from granted bucket (`topped` stayed 5.0), must still report 1.5 CNY.
        self.assertEqual(storage.get_today_spend("a1", mode="payg"), 1.5)

    def test_package_daily_usage_falls_back_to_weekly_when_monthly_missing(self):
        self._setup_db()
        today = date.today().isoformat()
        storage.save_package_record("mm1", 10, 0, 20, 0, None, None, timestamp=f"{today} 01:00:00")
        storage.save_package_record("mm1", 15, 0, 28, 0, None, None, timestamp=f"{today} 02:00:00")
        usage = storage.get_package_daily_usage("mm1", days=36, platform="minimax_token_cn")
        self.assertEqual(usage, [(today, 8.0)])

    def test_resolve_billing_day_and_cycle_usages(self):
        self._setup_db()
        today = date(2026, 12, 20)
        self.assertEqual(storage.resolve_billing_day({"billing_day": 15}, None, today), 15)
        self.assertEqual(
            storage.resolve_billing_day({}, {"monthly": {"reset_in_sec": 5 * 86400}}, today),
            25,
        )
        self.assertEqual(storage.resolve_billing_day({}, {}, today), 1)

        # Two cycles split on day 16: [2026-11-16..2026-12-15] and [2026-12-16..2026-12-20]
        storage.save_package_record("ca1", None, None, None, None, 10, 0, primary_used=100, primary_cap=1000, timestamp="2026-12-14 10:00:00")
        storage.save_package_record("ca1", None, None, None, None, 15, 0, primary_used=150, primary_cap=1000, timestamp="2026-12-15 10:00:00")
        storage.save_package_record("ca1", None, None, None, None, 2, 0, primary_used=20, primary_cap=1000, timestamp="2026-12-16 10:00:00")
        storage.save_package_record("ca1", None, None, None, None, 5, 0, primary_used=50, primary_cap=1000, timestamp="2026-12-18 10:00:00")

        res = storage.get_package_cycle_usages("ca1", platform="codearts", billing_day=16, days=90, today=today)
        self.assertEqual(res["unit"], "credits")
        self.assertEqual(len(res["cycles"]), 2)
        self.assertEqual(res["cycles"][0]["total"], 50.0)
        self.assertEqual(res["cycles"][1]["start"], "2026-12-16")
        self.assertEqual(res["cycles"][1]["total"], 30.0)
        self.assertEqual(len(res["cycles"][1]["days"]), 5)  # zero-filled idle days 16..20


class WidgetServerHardeningTests(unittest.TestCase):
    def _app(self):
        app = AppState()
        app.config = {
            **config.DEFAULT_CONFIG,
            "apis": [
                {"id": "a1", "platform": "deepseek", "mode": "payg", "name": "DS"},
                {"id": "a2", "platform": "kimi_coding_cn", "mode": "package", "name": "Kimi"},
            ],
            "widget_order": ["a2", "a1"],
            "preferred_api_id": "a1",
            "language": "zh",
        }
        return app

    def test_respects_widget_order_and_monthly_code_and_36_day_heatmap(self):
        app = self._app()
        app._api_cache = {
            "a2": {"package_data": {"monthly_code": {"usage_percent": 35.0, "reset_in_sec": 3600}}}
        }
        with patch.object(widget_server, "read_api_key_for_id", Mock(return_value="k")), \
             patch.object(widget_server, "get_balance_series", Mock(return_value=[])), \
             patch.object(widget_server, "get_consumption_rate", Mock(return_value=None)), \
             patch.object(widget_server, "get_today_total_spend", Mock(return_value=("CNY", 4.2))), \
             patch.object(widget_server, "get_package_daily_usage", Mock(return_value=[])) as mock_daily:
            payload = widget_server.build_payload(app)
        self.assertEqual([p["account_id"] for p in payload["platforms"]], ["a2", "a1"])
        self.assertEqual(payload["platforms"][0]["windows"][0]["name_key"], "window_monthly_code")
        self.assertEqual(mock_daily.call_args.args[1], 36)
        # Top-level today_spend falls back to the first account carrying one.
        self.assertEqual(payload["today_spend"]["account_id"], "a1")

    def test_host_validation_and_check_cooldown(self):
        app = self._app()
        calls = []
        app._trigger_check = lambda: calls.append(1)
        server = widget_server._make_server(app, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/widget-status", headers={"Host": "evil.example.com"})
            self.assertEqual(conn.getresponse().status, 403)
            conn.close()

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/check")
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET", "/check")
            self.assertEqual(conn.getresponse().status, 200)
            conn.close()
            self.assertEqual(len(calls), 1, "/check within 5s cooldown must trigger poll only once")
        finally:
            server.shutdown()
            server.server_close()
