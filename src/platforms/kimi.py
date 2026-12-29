"""Kimi (Moonshot AI) balance and Kimi For Coding quota client (CN and Global).

Balance:
  CN:     GET https://api.moonshot.cn/v1/users/me/balance   (CNY)
  Global: GET https://api.moonshot.ai/v1/users/me/balance   (USD)

Coding Plan:
  CN:     GET https://api.kimi.com/coding/v1/usages
  Global: GET https://api.kimi.ai/coding/v1/usages
"""
import urllib.error
from datetime import datetime, timezone

from src.platforms._http import (
    clean_header_token,
    http_get_json,
    json_f64,
    parse_reset_seconds,
    read_limited_bytes,
    sanitize_message,
    JSON_BODY_LIMIT,
)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"

_KIMI_ENDPOINTS = {
    "kimi_token_cn":     ("https://api.moonshot.cn", "CNY"),
    "kimi_token_global": ("https://api.moonshot.ai", "USD"),
}
_KIMI_CODING_ENDPOINTS = {
    "kimi_coding_cn":     "https://api.kimi.com/coding/v1/usages",
    "kimi_coding_global": "https://api.kimi.ai/coding/v1/usages",
}


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def fetch_kimi_balance(api_key: str, platform_key: str = "kimi_token_cn",
                       http_proxy: str = "") -> dict:
    """Fetch Kimi balance via the official users/me/balance endpoint."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for Kimi")
    endpoint = _KIMI_ENDPOINTS.get(platform_key)
    if not endpoint:
        raise ValueError(f"Unknown Kimi platform: {platform_key}")
    base_url, currency = endpoint
    url = base_url + "/v1/users/me/balance"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    try:
        data = http_get_json(url, headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError(f"Invalid API key ({e.code}); a key is bound to its region")
        raise ValueError(f"Kimi API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"Kimi request failed: {sanitize_message(str(e))}")

    if not isinstance(data, dict):
        raise ValueError("Kimi returned an unexpected payload")
    code = data.get("code")
    status = data.get("status", False)
    payload = data.get("data")
    if code != 0 or not status or not isinstance(payload, dict):
        reason = data.get("scode") or data.get("message") or "unknown"
        raise ValueError(f"Kimi API error {code}: {sanitize_message(str(reason))}")

    available = max(0.0, json_f64(payload.get("available_balance")) or 0.0)
    voucher = max(0.0, json_f64(payload.get("voucher_balance")) or 0.0)
    cash = max(0.0, json_f64(payload.get("cash_balance")) or 0.0)
    return {
        "is_available": available > 0.0,
        "all_balances": {
            currency: {
                "total_balance": available,
                "granted_balance": voucher,
                "topped_up_balance": cash,
            }
        },
    }


def _counter_window(entry: dict, now: int) -> dict:
    limit = json_f64(entry.get("limit"))
    if limit is None:
        limit = 1.0
    remaining = json_f64(entry.get("remaining"))
    if remaining is None:
        remaining = 0.0
    used = max(0.0, limit - remaining)
    pct = max(0.0, min(100.0, (used / limit) * 100.0)) if limit > 0.0 else 0.0
    return {
        "usage_percent": pct,
        "percent_remaining": max(0.0, 100.0 - pct),
        "reset_in_sec": parse_reset_seconds(entry.get("resetTime"), now),
    }


def _parse_coding_quota(body: dict, now: int | None = None) -> dict:
    """Parse Kimi For Coding `/coding/v1/usages`, preferring legacy counter windows."""
    if not isinstance(body, dict):
        raise ValueError("Kimi For Coding API returned an unexpected payload.")
    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    quota = {}
    limits = body.get("limits")
    if isinstance(limits, list):
        for item in limits:
            if isinstance(item, dict) and isinstance(item.get("detail"), dict):
                quota["5h"] = _counter_window(item["detail"], now)
                break

    usage = body.get("usage")
    if isinstance(usage, dict):
        quota["weekly"] = _counter_window(usage, now)

    usages = body.get("usages")
    if isinstance(usages, dict):
        for field, name in (
            ("limit_5h", "5h"),
            ("limit_7d", "weekly"),
            ("limit_month_total", "monthly"),
            ("limit_month_code", "monthly_code"),
        ):
            if name in quota:
                continue
            entry = usages.get(field)
            if not isinstance(entry, dict):
                continue
            ratio = json_f64(entry.get("used_ratio"))
            if ratio is None or ratio < 0.0:
                continue
            pct = max(0.0, min(100.0, ratio * 100.0))
            quota[name] = {
                "usage_percent": pct,
                "percent_remaining": max(0.0, 100.0 - pct),
                "reset_in_sec": parse_reset_seconds(entry.get("reset_time"), now),
            }

    if not quota:
        raise ValueError("Kimi For Coding API returned no usage windows.")
    return quota


def fetch_kimi_coding_quota(api_key: str, platform_key: str = "kimi_coding_cn",
                            http_proxy: str = "") -> dict:
    """Fetch Kimi For Coding subscription quota windows."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for Kimi For Coding")
    url = _KIMI_CODING_ENDPOINTS.get(platform_key)
    if not url:
        raise ValueError(f"Unknown Kimi For Coding platform: {platform_key}")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        body = http_get_json(url, headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError(f"Invalid Kimi For Coding key ({e.code}); keys are bound to CN/Global region")
        raise ValueError(f"Kimi For Coding API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"Kimi For Coding request failed: {sanitize_message(str(e))}")
    return _parse_coding_quota(body)
