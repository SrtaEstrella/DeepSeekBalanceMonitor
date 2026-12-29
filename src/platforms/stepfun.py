"""StepFun (阶跃星辰) balance and Step Plan usage client (CN and Global).

Balance:
  CN:     GET https://api.stepfun.com/v1/accounts   (CNY)
  Global: GET https://api.stepfun.ai/v1/accounts    (USD)

Step Plan:
  CN:     GET https://api.stepfun.com/step_plan/v1/usage
  Global: GET https://api.stepfun.ai/step_plan/v1/usage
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

_STEPFUN_ENDPOINTS = {
    "stepfun_token_cn":     ("https://api.stepfun.com", "CNY"),
    "stepfun_token_global": ("https://api.stepfun.ai",  "USD"),
}
_STEPFUN_PLAN_ENDPOINTS = {
    "stepfun_plan_cn":      "https://api.stepfun.com/step_plan/v1/usage",
    "stepfun_plan_global":  "https://api.stepfun.ai/step_plan/v1/usage",
}


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def fetch_stepfun_balance(api_key: str, platform_key: str = "stepfun_token_cn",
                          http_proxy: str = "") -> dict:
    """Fetch StepFun account balance via /v1/accounts."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for StepFun")
    endpoint = _STEPFUN_ENDPOINTS.get(platform_key)
    if not endpoint:
        raise ValueError(f"Unknown StepFun platform: {platform_key}")
    base_url, currency = endpoint
    url = base_url + "/v1/accounts"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    try:
        data = http_get_json(url, headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Invalid API key (401 Unauthorized)")
        if e.code == 403:
            raise ValueError("StepFun rejected the API key (403 Forbidden)")
        raise ValueError(f"StepFun API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"StepFun request failed: {sanitize_message(str(e))}")

    if not isinstance(data, dict):
        raise ValueError("Missing or invalid StepFun balance field.")
    balance_raw = json_f64(data.get("balance"))
    if balance_raw is None:
        raise ValueError("Missing or invalid StepFun balance field.")
    acct_type = data.get("type", "prepaid")
    balance = max(0.0, balance_raw)
    cash = max(0.0, json_f64(data.get("total_cash_balance")) or 0.0)
    voucher = max(0.0, json_f64(data.get("total_voucher_balance")) or 0.0)

    return {
        "is_available": balance > 0.0,
        "account_type": acct_type,
        "all_balances": {
            currency: {
                "total_balance": balance,
                "topped_up_balance": cash,
                "granted_balance": voucher,
            }
        },
    }


def _aggregate_buckets(buckets: list, target_type: str, fallback_exp_ms, now: int) -> dict | None:
    count = 0
    total = 0.0
    remaining = 0.0
    single_pct = None
    reset_ms = None

    for bucket in buckets:
        if not isinstance(bucket, dict) or bucket.get("type") != target_type:
            continue
        b_total = json_f64(bucket.get("total"))
        b_rem = json_f64(bucket.get("remaining"))
        if b_total is None or b_total < 0.0 or b_rem is None or b_rem < 0.0:
            continue
        count += 1
        total += b_total
        remaining += b_rem
        if count == 1:
            pct = json_f64(bucket.get("used_percent"))
            single_pct = pct if pct is not None and 0.0 <= pct <= 100.0 else None
        else:
            single_pct = None
        for key in ("resets_at_ms", "expires_at_ms"):
            raw = bucket.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
                reset_ms = raw if reset_ms is None else min(reset_ms, raw)
                break

    if count == 0:
        return None
    reset_in_sec = parse_reset_seconds(reset_ms if reset_ms is not None else fallback_exp_ms, now)
    if total > 0.0:
        used = max(0.0, min(total, total - remaining))
        pct = max(0.0, min(100.0, used / total * 100.0))
        return {
            "usage_percent": pct,
            "percent_remaining": max(0.0, 100.0 - pct),
            "reset_in_sec": reset_in_sec,
            "used": used,
            "cap": total,
            "exact": True,
        }
    pct = max(0.0, min(100.0, single_pct if single_pct is not None else 0.0))
    return {
        "usage_percent": pct,
        "percent_remaining": max(0.0, 100.0 - pct),
        "reset_in_sec": reset_in_sec,
        "exact": True,
    }


def _parse_plan_quota(body: dict, now: int | None = None) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Invalid Step Plan usage response: expected object.")
    version = body.get("schema_version")
    if version is not None and version != 1:
        raise ValueError(f"Unsupported Step Plan usage schema_version: {version}.")
    plan = body.get("plan")
    quota_obj = body.get("quota")
    if not isinstance(plan, dict):
        raise ValueError("Invalid Step Plan usage response: missing plan.")
    if not isinstance(quota_obj, dict):
        raise ValueError("Invalid Step Plan usage response: missing quota.")
    family = plan.get("family")
    if not isinstance(family, str) or not family:
        raise ValueError("Invalid Step Plan usage response: missing plan.family.")

    sub = plan.get("subscription") if isinstance(plan.get("subscription"), dict) else {}
    sub_exp_ms = sub.get("expires_at_ms")
    reason_raw = quota_obj.get("reason")
    reason = reason_raw.strip() if isinstance(reason_raw, str) and reason_raw.strip() else None

    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    quota = {}
    if family == "coding":
        windows = quota_obj.get("windows")
        if not isinstance(windows, list):
            raise ValueError("Invalid Step Plan usage response: missing quota.windows.")
        for win_id, name in (("five_hour", "5h"), ("weekly", "weekly")):
            for item in windows:
                if not isinstance(item, dict) or item.get("id") != win_id:
                    continue
                if item.get("limited") is not True:
                    continue
                pct = json_f64(item.get("used_percent"))
                if pct is None or not (0.0 <= pct <= 100.0):
                    continue
                quota[name] = {
                    "usage_percent": pct,
                    "percent_remaining": max(0.0, 100.0 - pct),
                    "reset_in_sec": parse_reset_seconds(item.get("resets_at_ms"), now),
                }
                break
    elif family == "token":
        buckets = quota_obj.get("credit_buckets")
        if not isinstance(buckets, list):
            buckets = []
        primary = _aggregate_buckets(buckets, "subscription", sub_exp_ms, now)
        if primary is None:
            primary = _aggregate_buckets(buckets, "topup", sub_exp_ms, now)
        if primary is None:
            raise ValueError(reason or "Step Plan token credit buckets unavailable.")
        quota["total"] = primary
    elif family == "none":
        raise ValueError(reason or "No active Step Plan subscription.")
    else:
        raise ValueError(f"Unsupported Step Plan family: {family}.")

    if not quota:
        raise ValueError("StepFun Step Plan returned no usage windows.")
    return quota


def fetch_stepfun_plan_quota(api_key: str, platform_key: str = "stepfun_plan_cn",
                             http_proxy: str = "") -> dict:
    """Fetch StepFun Step Plan usage windows (`coding` or `token` family)."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for StepFun Step Plan")
    url = _STEPFUN_PLAN_ENDPOINTS.get(platform_key)
    if not url:
        raise ValueError(f"Unknown StepFun Step Plan platform: {platform_key}")

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    try:
        body = http_get_json(url, headers=headers, timeout=12, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Authentication failed (HTTP 401). Please check your Step Plan key.")
        if e.code == 403:
            raise ValueError("Step Plan usage does not support this credential scope (HTTP 403).")
        if e.code == 404:
            raise ValueError("Step Plan usage API is not available on this platform yet (HTTP 404).")
        if e.code == 429:
            raise ValueError("Too many queries (HTTP 429). Please retry later.")
        raise ValueError(f"StepFun Step Plan API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"StepFun Step Plan request failed: {sanitize_message(str(e))}")
    return _parse_plan_quota(body)
