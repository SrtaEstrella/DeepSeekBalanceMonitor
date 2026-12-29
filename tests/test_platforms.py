"""Unit tests covering HTTP hardening and all 10 platform families (Rust 2.5.1 parity)."""
import io
import unittest
import urllib.error
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from src.platforms import (
    _http,
    codearts,
    command_code,
    deepseek,
    glm,
    key_test,
    kimi,
    minimax,
    mimo,
    opencode,
    openrouter,
    registry,
    stepfun,
)


def _http_err(code: int, body: bytes = b"") -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid", code, "err", {}, io.BytesIO(body))


class HttpHardeningTests(unittest.TestCase):
    def test_clean_header_token_strips_control_chars(self):
        self.assertEqual(_http.clean_header_token("  sk-abc\r\nX-Injected: 1\t\x00 "), "sk-abcX-Injected: 1")

    def test_sanitize_message_redacts_secrets_and_tp_tokens(self):
        raw = (
            "Authorization: Bearer abc.def.ghi api_key=\"sk-1234567890\" "
            "tp-abcdef123456\npassword=hunter2"
        )
        cleaned = _http.sanitize_message(raw)
        self.assertNotIn("abc.def.ghi", cleaned)
        self.assertNotIn("sk-1234567890", cleaned)
        self.assertNotIn("tp-abcdef123456", cleaned)
        self.assertNotIn("hunter2", cleaned)
        self.assertIn("[REDACTED]", cleaned)
        self.assertNotIn("\n", cleaned)

    def test_json_f64_rejects_bool_nan_inf(self):
        self.assertEqual(_http.json_f64("12.5"), 12.5)
        self.assertIsNone(_http.json_f64(True))
        self.assertIsNone(_http.json_f64(float("nan")))
        self.assertIsNone(_http.json_f64("inf"))
        self.assertIsNone(_http.json_f64("   "))

    def test_parse_reset_seconds_supports_sec_ms_iso_and_utc_space(self):
        now = int(datetime(2026, 9, 21, 22, 59, 59, tzinfo=timezone.utc).timestamp())
        self.assertEqual(_http.parse_reset_seconds(now + 120, now), 120)
        self.assertEqual(_http.parse_reset_seconds((now + 120) * 1000, now), 120)
        self.assertEqual(_http.parse_reset_seconds("2026-09-21T23:59:59Z", now), 3600)
        self.assertEqual(_http.parse_reset_seconds("2026-09-21 23:59:59", now), 3600)
        self.assertEqual(_http.parse_reset_seconds(0, now), 0)

    def test_read_limited_bytes_rejects_oversized_body(self):
        resp = Mock()
        resp.read.return_value = b"x" * 11
        with self.assertRaises(ValueError):
            _http.read_limited_bytes(resp, 10)

    def test_build_opener_is_local(self):
        op1 = _http.build_opener("http://127.0.0.1:7890")
        op2 = _http.build_opener("")
        self.assertIsNot(op1, op2)


class PlatformAlignmentTests(unittest.TestCase):
    def test_deepseek_filters_empty_wallets_when_another_currency_is_positive(self):
        payload = {
            "is_available": True,
            "balance_infos": [
                {"currency": "CNY", "granted_balance": "0", "topped_up_balance": "0"},
                {"currency": "USD", "granted_balance": "0", "topped_up_balance": "12.34"},
            ],
        }
        with patch("src.platforms.deepseek.http_get_json", return_value=payload):
            res = deepseek.fetch_balance("sk-test")
        self.assertEqual(list(res["all_balances"].keys()), ["USD"])
        self.assertAlmostEqual(res["all_balances"]["USD"]["total_balance"], 12.34)

    def test_mimo_balance_and_token_plan(self):
        bal_body = {
            "is_available": False,
            "balance_infos": [
                {"currency": "CNY", "total_available": "0.00"},
                {
                    "currency": "USD",
                    "cash_balance": "10.50",
                    "gift_balance": "2.00",
                    "frozen_balance": "1.25",
                    "total_available": "12.50",
                },
            ],
        }
        with patch("src.platforms.mimo.http_get_json", return_value=bal_body):
            res = mimo.fetch_mimo_balance("sk-test")
        self.assertEqual(list(res["all_balances"].keys()), ["USD"])
        self.assertAlmostEqual(res["all_balances"]["USD"]["total_balance"], 11.25)

        now = int(datetime(2026, 9, 21, 22, 59, 59, tzinfo=timezone.utc).timestamp())
        plan_body = {
            "period": {"end_at": "2026-09-21 23:59:59"},
            "quota": {"total_credits": 1000, "used_credits": 250},
        }
        quota = mimo._parse_quota(plan_body, now=now)
        self.assertAlmostEqual(quota["total"]["usage_percent"], 25.0)
        self.assertEqual(quota["total"]["used"], 250.0)
        self.assertEqual(quota["total"]["cap"], 1000.0)
        self.assertEqual(quota["total"]["reset_in_sec"], 3600)

        with patch("src.platforms.mimo.http_get_json", side_effect=_http_err(401)):
            with self.assertRaisesRegex(ValueError, "tp-"):
                mimo.fetch_mimo_quota("sk-wrong")
        with patch("src.platforms.mimo.http_get_json", side_effect=_http_err(403)):
            with self.assertRaisesRegex(ValueError, "403"):
                mimo.fetch_mimo_balance("sk-blocked")

    def test_glm_unit_classification_bare_key_fallback_and_payg_balance(self):
        # unit=6 weekly placed before unit=3 5h; CREDIT_LIMIT + missing code with success=True
        body = {
            "success": True,
            "data": {
                "limits": [
                    {"type": "credit_limit", "unit": 6, "percentage": 30.0},
                    {"type": "Tokens_Limit", "unit": 3, "percentage": 10.0},
                    {"type": "time_limit", "percentage": 5.0},
                ]
            },
        }
        quota = glm._parse_quota(body, now=0)
        self.assertEqual(quota["5h"]["usage_percent"], 10.0)
        self.assertEqual(quota["weekly"]["usage_percent"], 30.0)
        self.assertEqual(quota["monthly"]["usage_percent"], 5.0)

        # Missing resetTime sorts before timed entries
        body_missing = {
            "code": 200,
            "data": {
                "limits": [
                    {"type": "TOKENS_LIMIT", "percentage": 25.0, "nextResetTime": 2_000_000_000_000},
                    {"type": "TOKENS_LIMIT", "percentage": 0.0},
                ]
            },
        }
        q2 = glm._parse_quota(body_missing, now=0)
        self.assertEqual(q2["5h"]["usage_percent"], 0.0)
        self.assertEqual(q2["weekly"]["usage_percent"], 25.0)

        # Bare key first, Bearer retry on 401
        with patch("src.platforms.glm.http_get_json", side_effect=[_http_err(401), body]) as mock_get:
            glm.fetch_glm_quota("raw-glm-key", platform_key="glm_coding_cn")
        self.assertEqual(mock_get.call_args_list[0].kwargs["headers"]["Authorization"], "raw-glm-key")
        self.assertEqual(mock_get.call_args_list[1].kwargs["headers"]["Authorization"], "Bearer raw-glm-key")

        # No coding plan hint
        with self.assertRaisesRegex(ValueError, "GLM Balance"):
            glm._check_envelope({"code": 500, "success": False, "msg": "当前用户不存在coding plan"})

        # Pay-as-you-go balance prefers availableBalance
        bal = glm._parse_balance(
            {"code": 200, "success": True, "data": {"balance": "120", "availableBalance": "95.25"}},
            "CNY",
        )
        self.assertEqual(bal["all_balances"]["CNY"]["total_balance"], 95.25)

    def test_minimax_skips_media_models_and_weekly_status_3_and_prefers_api_host(self):
        only_media = {"model_remains": [{"model_name": "video", "current_interval_remaining_percent": 50}]}
        with self.assertRaises(ValueError):
            minimax._parse_quota(only_media, now=0)

        no_weekly = {
            "model_remains": [{
                "model_name": "general",
                "current_interval_remaining_percent": 80.0,
                "current_weekly_remaining_percent": 100.0,
                "current_weekly_status": 3,
            }]
        }
        q1 = minimax._parse_quota(no_weekly, now=0)
        self.assertIn("5h", q1)
        self.assertNotIn("weekly", q1)

        exhausted = {
            "model_remains": [{
                "model_name": "general",
                "current_interval_remaining_percent": 80.0,
                "current_weekly_remaining_percent": 0.0,
                "current_weekly_status": 2,
            }]
        }
        q2 = minimax._parse_quota(exhausted, now=0)
        self.assertEqual(q2["weekly"]["usage_percent"], 100.0)

        with patch("src.platforms.minimax.http_get_json", return_value=no_weekly) as mock_get:
            minimax.fetch_minimax_quota("minimax_coding_cn", "key")
        self.assertTrue(mock_get.call_args.args[0].startswith("https://api.minimaxi.com"))

        self.assertIsNone(minimax.parse_minimax_status_page("<html>unrelated</html>"))

    def test_opencode_public_fallback_chain_and_zero_reset_dropped(self):
        now = int(datetime(2026, 8, 26, 13, 12, 3, tzinfo=timezone.utc).timestamp())
        public = {
            "usage": {
                "rolling": {"percent": 0, "resetsAt": "2026-08-26T18:12:03Z"},
                "weekly": {"percent": "42.5", "resetsAt": "2026-08-26T14:12:03Z"},
            }
        }
        parsed = opencode._parse_usage_response(public, now=now)
        self.assertEqual(parsed["rolling"]["reset_in_sec"], 0)
        self.assertEqual(parsed["weekly"]["usage_percent"], 42.5)
        self.assertEqual(parsed["weekly"]["reset_in_sec"], 3600)

        with patch(
            "src.platforms.opencode.http_get_json",
            side_effect=[ValueError("console down"), _http_err(404), public],
        ) as mock_get:
            opencode.fetch_opencode_quota("key")
        self.assertEqual(mock_get.call_args_list[1].args[0], opencode.USAGE_URLS[0])
        self.assertEqual(mock_get.call_args_list[2].args[0], opencode.USAGE_URLS[1])

    def test_openrouter_403_falls_back_to_key_endpoint(self):
        key_payload = {"data": {"usage": 3.5, "limit": 10.0, "limit_remaining": 6.5}}
        with patch("src.platforms.openrouter.http_get_json", side_effect=[_http_err(403), key_payload]):
            res = openrouter.fetch_openrouter_balance("sk-or-test")
        self.assertEqual(res["all_balances"]["USD"]["total_balance"], 6.5)
        self.assertEqual(res["all_balances"]["USD"]["topped_up_balance"], 10.0)

        with self.assertRaisesRegex(ValueError, "management key"):
            openrouter._parse_key_balance({"data": {"usage": 1.0, "limit": None, "limit_remaining": None}})

    def test_kimi_coding_prefers_legacy_counters_and_fills_monthly_code(self):
        now = int(datetime(2030, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp())
        body = {
            "limits": [{"detail": {"limit": "100", "remaining": "77", "resetTime": "2030-01-01T05:00:00Z"}}],
            "usages": {
                "limit_5h": {"used_ratio": 0.9},
                "limit_month_total": {"used_ratio": 0.4, "reset_time": "2030-02-01T00:00:00Z"},
                "limit_month_code": {"used_ratio": 0.35, "reset_time": "2030-02-01T00:00:00Z"},
            },
        }
        quota = kimi._parse_coding_quota(body, now=now)
        self.assertAlmostEqual(quota["5h"]["usage_percent"], 23.0)
        self.assertNotIn("weekly", quota)
        self.assertAlmostEqual(quota["monthly"]["usage_percent"], 40.0)
        self.assertAlmostEqual(quota["monthly_code"]["usage_percent"], 35.0)

    def test_stepfun_plan_coding_and_token_families(self):
        now = 1_735_689_600
        coding = {
            "schema_version": 1,
            "plan": {"family": "coding"},
            "quota": {
                "windows": [
                    {"id": "five_hour", "limited": True, "used_percent": 12.0, "resets_at_ms": (now + 3600) * 1000},
                    {"id": "weekly", "limited": True, "used_percent": 65.5, "resets_at_ms": (now + 7200) * 1000},
                ]
            },
        }
        q_coding = stepfun._parse_plan_quota(coding, now=now)
        self.assertEqual(q_coding["5h"]["usage_percent"], 12.0)
        self.assertEqual(q_coding["weekly"]["usage_percent"], 65.5)

        token = {
            "schema_version": 1,
            "plan": {"family": "token", "subscription": {"expires_at_ms": (now + 86400) * 1000}},
            "quota": {
                "credit_buckets": [
                    {"type": "subscription", "total": "1000", "remaining": "400"},
                    {"type": "topup", "total": "500", "remaining": "350"},
                ]
            },
        }
        q_token = stepfun._parse_plan_quota(token, now=now)
        self.assertAlmostEqual(q_token["total"]["usage_percent"], 60.0)
        self.assertEqual(q_token["total"]["used"], 600.0)
        self.assertEqual(q_token["total"]["cap"], 1000.0)
        self.assertEqual(q_token["total"]["reset_in_sec"], 86400)

        with self.assertRaisesRegex(ValueError, "expired"):
            stepfun._parse_plan_quota(
                {"schema_version": 1, "plan": {"family": "none"}, "quota": {"reason": "expired"}},
                now=now,
            )

    def test_codearts_includes_used_and_cap(self):
        data = {
            "code": 0,
            "data": {
                "metrics": [
                    {
                        "name": "usageTotalPackageCredit",
                        "package_credit_amount": 2100,
                        "package_credit_remain": 674,
                    }
                ]
            },
        }
        quota = codearts._parse_usage(data)
        self.assertEqual(quota["total"]["used"], 1426.0)
        self.assertEqual(quota["total"]["cap"], 2100.0)

    def test_registry_has_23_selectable_entries_and_primary_window(self):
        selectable = registry.get_selectable_platforms()
        self.assertEqual(len(selectable), 23)
        self.assertIsNotNone(registry.get_platform("command_code_goat"))
        self.assertTrue(registry.get_platform("command_code_goat").hidden_in_picker)
        self.assertEqual(registry.get_platform("codearts").primary_window(), "total")
        self.assertEqual(registry.get_platform("kimi_coding_cn").primary_window(), "monthly")
        self.assertEqual(registry.get_platform("minimax_token_cn").primary_window(), "weekly")
        self.assertEqual(registry.get_platform("mimo_token_plan").primary_window(), "total")
        self.assertEqual(registry.default_currency("glm_payg_global"), "USD")
        self.assertEqual(registry.default_currency("mimo"), "CNY")

    def test_key_test_routes_new_platforms(self):
        with patch("src.platforms.mimo.fetch_mimo_balance",
                   return_value={"all_balances": {"CNY": {"total_balance": 12.34}}}):
            ok, msg = key_test.test_key("mimo", "payg", "sk-demo")
        self.assertTrue(ok)
        self.assertIn("12.34", msg)

        with patch("src.platforms.kimi.fetch_kimi_coding_quota",
                   return_value={"monthly_code": {"percent_remaining": 65.0}}):
            ok, msg = key_test.test_key("kimi_coding_cn", "package", "sk-demo")
        self.assertTrue(ok)
        self.assertEqual(msg, "65%")
