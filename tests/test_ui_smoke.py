"""Headless smoke tests for Phase 3 UI modules, i18n symmetry, version alignment, and pure helpers."""
import ast
import importlib
import unittest
from pathlib import Path

from src.core.config import _T
from src.integrations import widget_server

try:
    import tkinter  # noqa: F401
    _HAS_TK = True
except Exception:
    _HAS_TK = False

ROOT = Path(__file__).resolve().parent.parent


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
        core_modules = (
            "src.ui.icons",
            "src.webview.bridge",
        )
        for mod_name in core_modules:
            with self.subTest(module=mod_name):
                self.assertIsNotNone(importlib.import_module(mod_name))

        if not _HAS_TK:
            self.skipTest("tkinter unavailable in headless environment")

        tk_modules = (
            "src.ui.overview_frame",
            "src.ui.api_management_frame",
            "src.ui.main_window",
            "src.ui.settings_dialog",
        )
        for mod_name in tk_modules:
            with self.subTest(module=mod_name):
                self.assertIsNotNone(importlib.import_module(mod_name))

    def test_python_version_strings_aligned_to_2_5_1(self):
        self.assertEqual(widget_server.PROVIDER["version"], "2.5.1")
        settings_src = (ROOT / "src" / "ui" / "settings_dialog.py").read_text(encoding="utf-8")
        self.assertIn('text="v2.5.1"', settings_src)
        version_info = (ROOT / "scripts" / "version_info.txt").read_text(encoding="utf-8")
        self.assertIn("2.5.1.0", version_info)
        build_mac = (ROOT / "scripts" / "build_mac.sh").read_text(encoding="utf-8")
        self.assertIn('VERSION="2.5.1"', build_mac)

    @unittest.skipUnless(_HAS_TK, "tkinter unavailable in headless environment")
    def test_reorder_ids_handles_moves_and_bounds(self):
        from src.ui.api_management_frame import reorder_ids
        base = ["a", "b", "c", "d"]
        self.assertEqual(reorder_ids(base, 0, 2), ["b", "c", "a", "d"])
        self.assertEqual(reorder_ids(base, 3, 1), ["a", "d", "b", "c"])
        self.assertEqual(reorder_ids(base, 1, 1), base)
        self.assertEqual(reorder_ids(base, -1, 2), base)
        self.assertEqual(reorder_ids(base, 0, 9), base)
        self.assertEqual(base, ["a", "b", "c", "d"], "input list must not be mutated")

    @unittest.skipUnless(_HAS_TK, "tkinter unavailable in headless environment")
    def test_subscription_formatting_helpers(self):
        from src.ui.overview_frame import _bar_color, _fmt_short_date, _fmt_value
        self.assertEqual(_bar_color(10), "#d93025")
        self.assertEqual(_bar_color(45), "#e6a23c")
        self.assertEqual(_bar_color(80), "#2e7d32")
        self.assertEqual(_fmt_value(1234.5, "credits"), "1,234.5")
        self.assertEqual(_fmt_value(7.5, "usd"), "$7.50")
        self.assertEqual(_fmt_value(12.345, "percent"), "12.35%")
        self.assertEqual(_fmt_short_date("2026-12-29"), "12/29")

    def test_all_python_sources_compile_for_py310(self):
        py_files = [ROOT / "main.py", *sorted((ROOT / "src").rglob("*.py"))]
        mod_names = set()
        for path in py_files:
            rel = path.relative_to(ROOT).with_suffix("")
            name = ".".join(rel.parts)
            if name.endswith(".__init__"):
                name = name[:-9]
            mod_names.add(name)

        for path in py_files:
            rel_str = str(path.relative_to(ROOT))
            with self.subTest(file=rel_str):
                source = path.read_bytes()
                tree = ast.parse(source, filename=rel_str, feature_version=(3, 10))
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("src"):
                        self.assertIn(
                            node.module,
                            mod_names,
                            f"{rel_str}:{node.lineno} imports missing module {node.module}",
                        )
