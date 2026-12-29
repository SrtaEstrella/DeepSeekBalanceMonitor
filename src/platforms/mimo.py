"""Xiaomi MiMo pay-as-you-go balance and Token Plan quota client.

Pay-as-you-go (`sk-...`) and Token Plan (`tp-...`) live on separate hosts
and do not accept each other's keys.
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

BALANCE_URL = "https://api.xiaomimimo.com/v1/platform/balance"
TOKEN_PLAN_URL = "https://token-plan-cn.xiaomimimo.com/v1/platform/token_plan"


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def _parse_balance(body: dict) -> dict:
    """Parse `balance_infos[]`; available balance is `total_available - frozen_balance`."""
    if not isinstance(body, dict):
        raise ValueError("Unexpected MiMo balance response shape.")
    infos = body.get("balance_infos")
    if not isinstance(infos, list):
        raise ValueError("Unexpected MiMo balance response shape.")

    balances = {}
    for info in infos:
        if not isinstance(info, dict):
            continue
        total_available = json_f64(info.get("total_available"))
        if total_available is None:
            continue
        frozen = json_f64(info.get("frozen_balance")) or 0.0
        cash = json_f64(info.get("cash_balance")) or 0.0
        gift = json_f64(info.get("gift_balance")) or 0.0
        currency = str(info.get("currency") or "CNY")
        balances[currency] = {
            "total_balance": max(0.0, total_available - frozen),
            "granted_balance": max(0.0, gift),
            "topped_up_balance": max(0.0, cash),
        }

    if not balances:
        raise ValueError("Unexpected MiMo balance response shape.")
    if any(b["total_balance"] > 0.0 for b in balances.values()):
        balances = {k: v for k, v in balances.items() if v["total_balance"] > 0.0}
    return {
        "is_available": any(b["total_balance"] > 0.0 for b in balances.values()),
        "all_balances": balances,
    }


def _parse_quota(body: dict, now: int | None = None) -> dict:
    """Parse `/v1/platform/token_plan` into the single `"total"` credit pool."""
    if not isinstance(body, dict):
        raise ValueError("No Token Plan credits on this account.")
    quota_obj = body.get("quota")
    if not isinstance(quota_obj, dict):
        raise ValueError("No Token Plan credits on this account.")
    total = json_f64(quota_obj.get("total_credits"))
    if total is None or total <= 0.0:
        raise ValueError("No Token Plan credits on this account.")

    used = json_f64(quota_obj.get("used_credits"))
    if used is None:
        remaining = json_f64(quota_obj.get("remaining_credits"))
        if remaining is None:
            raise ValueError("No Token Plan credits on this account.")
        used = total - remaining

    used = max(0.0, min(total, used))
    pct = max(0.0, min(100.0, used / total * 100.0))
    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())
    period = body.get("period")
    reset_in_sec = (
        parse_reset_seconds(period.get("end_at"), now)
        if isinstance(period, dict) and period.get("end_at") is not None
        else 0
    )
    return {
        "total": {
            "usage_percent": pct,
            "percent_remaining": max(0.0, 100.0 - pct),
            "reset_in_sec": reset_in_sec,
            "used": used,
            "cap": total,
            "exact": True,
        }
    }


def fetch_mimo_balance(api_key: str, http_proxy: str = "") -> dict:
    """Fetch Xiaomi MiMo pay-as-you-go balance (`sk-...` key)."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for Xiaomi MiMo.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    try:
        data = http_get_json(BALANCE_URL, headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Authentication failed (HTTP 401): use the pay-as-you-go API key (sk-...).")
        if e.code == 403:
            raise ValueError("MiMo rejected this API key: region not supported or blocked by risk control (HTTP 403).")
        raise ValueError(f"MiMo API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"MiMo request failed: {sanitize_message(str(e))}")
    return _parse_balance(data)


def fetch_mimo_quota(api_key: str, http_proxy: str = "") -> dict:
    """Fetch Xiaomi MiMo Token Plan credit pool (`tp-...` key)."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for Xiaomi MiMo Token Plan.")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    try:
        data = http_get_json(TOKEN_PLAN_URL, headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Authentication failed (HTTP 401): use the Token Plan API key (tp-...).")
        if e.code == 403:
            raise ValueError("MiMo rejected this API key: region not supported or blocked by risk control (HTTP 403).")
        raise ValueError(f"MiMo Token Plan API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"MiMo Token Plan request failed: {sanitize_message(str(e))}")
    return _parse_quota(data)
