"""Headless smoke tests for Phase 3 UI modules, i18n symmetry, and pure helpers."""
import importlib
import unittest

from src.core.config import _T


class I18nAndUiSmokeTests(unittest.TestCase):
    KNOWN_LEGACY_EN_ONLY = {"package_display_period_label"}

    def test_zh_and_en_keys_match_exactly(self):
        zh_keys = set(_T["zh"].keys())
        en_keys = set(_T["en"].keys())
        self.assertEqual(zh_keys - en_keys, set(), f"missing in en: {zh_keys - en_keys}")
        self.assertEqual(
            (en_keys - zh_keys) - self.KNOWN_LEGACY_EN_ONLY,
            set(),
            f"missing in zh: {(en_keys - zh_keys) - self.KNOWN_LEGACY_EN_ONLY}",
        )

    def test_ui_and_companion_modules_import_cleanly(self):
        modules = (
            "src.ui.icons",
            "src.ui.subscriptions_frame",
            "src.ui.overview_frame",
            "src.ui.api_management_frame",
            "src.ui.main_window",
            "src.ui.settings_dialog",
            "src.webview.bridge",
        )
        for mod_name in modules:
            with self.subTest(module=mod_name):
                self.assertIsNotNone(importlib.import_module(mod_name))

    def test_reorder_ids_handles_moves_and_bounds(self):
        from src.ui.api_management_frame import reorder_ids
        base = ["a", "b", "c", "d"]
        self.assertEqual(reorder_ids(base, 0, 2), ["b", "c", "a", "d"])
        self.assertEqual(reorder_ids(base, 3, 1), ["a", "d", "b", "c"])
        self.assertEqual(reorder_ids(base, 1, 1), base)
        self.assertEqual(reorder_ids(base, -1, 2), base)
        self.assertEqual(reorder_ids(base, 0, 9), base)
        self.assertEqual(base, ["a", "b", "c", "d"], "input list must not be mutated")

    def test_subscription_formatting_helpers(self):
        from src.ui.subscriptions_frame import _bar_color, _fmt_short_date, _fmt_value
        self.assertEqual(_bar_color(10), "#d93025")
        self.assertEqual(_bar_color(45), "#e6a23c")
        self.assertEqual(_bar_color(80), "#2e7d32")
        self.assertEqual(_fmt_value(1234.5, "credits"), "1,234.5")
        self.assertEqual(_fmt_value(7.5, "usd"), "$7.50")
        self.assertEqual(_fmt_value(12.345, "percent"), "12.35%")
        self.assertEqual(_fmt_short_date("2026-12-29"), "12/29")
