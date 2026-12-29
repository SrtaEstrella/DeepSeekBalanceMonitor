"""Command Code (commandcode.ai) quota client — 4-step /alpha control-plane flow.

Endpoints:
  GET /alpha/whoami?limits=1         → org.id (optional)
  GET /alpha/billing/credits         → remaining credits + windowLimits
  GET /alpha/billing/subscriptions   → currentPeriodStart / currentPeriodEnd
  GET /alpha/usage/summary           → totalCost for the billing period
"""
import urllib.error
from datetime import datetime, timezone
from urllib.parse import quote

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
API_BASE = "https://api.commandcode.ai"


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def _get_json(path_and_query: str, headers: dict, http_proxy: str = "") -> dict:
    try:
        data = http_get_json(
            API_BASE + path_and_query,
            headers=headers,
            timeout=10,
            proxy_url=http_proxy,
        )
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Command Code authentication failed (401 Unauthorized).")
        raise ValueError(f"Command Code API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"Command Code request failed: {sanitize_message(str(e))}")
    if not isinstance(data, dict):
        raise ValueError("Command Code API returned an unexpected payload")
    return data


def _window_tier(window, now: int) -> dict | None:
    if not isinstance(window, dict):
        return None
    used = json_f64(window.get("used"))
    cap = json_f64(window.get("cap"))
    if used is None or cap is None or cap <= 0.0:
        return None
    used = max(0.0, used)
    pct = max(0.0, min(100.0, used / cap * 100.0))
    return {
        "usage_percent": pct,
        "percent_remaining": max(0.0, 100.0 - pct),
        "reset_in_sec": parse_reset_seconds(window.get("resetAt"), now),
        "used": used,
        "cap": cap,
        "exact": True,
    }


def _parse_quota(
    credits_body: dict,
    subscription_body: dict | None,
    summary_body: dict,
    now: int | None = None,
) -> dict:
    if not isinstance(credits_body, dict) or not isinstance(credits_body.get("credits"), dict):
        raise ValueError("Command Code response missing 'credits' field.")
    if not isinstance(summary_body, dict):
        raise ValueError("Command Code response missing 'totalCost' field.")
    total_spent_raw = json_f64(summary_body.get("totalCost"))
    if total_spent_raw is None:
        raise ValueError("Command Code response missing 'totalCost' field.")

    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    credits = credits_body["credits"]
    total_spent = max(0.0, total_spent_raw)
    monthly_remaining = max(0.0, json_f64(credits.get("monthlyCredits")) or 0.0)
    purchased_remaining = max(0.0, json_f64(credits.get("purchasedCredits")) or 0.0)
    free_remaining = max(0.0, json_f64(credits.get("freeCredits")) or 0.0)
    total_remaining = monthly_remaining + purchased_remaining + free_remaining
    total_pool = total_spent + total_remaining

    sub_data = (
        subscription_body.get("data")
        if isinstance(subscription_body, dict) and isinstance(subscription_body.get("data"), dict)
        else {}
    )
    monthly_reset = parse_reset_seconds(sub_data.get("currentPeriodEnd"), now)

    result = {}
    # Actual responses place `windowLimits` beside `credits`; fall back to nested shape.
    limits = credits_body.get("windowLimits")
    if not isinstance(limits, dict):
        limits = credits.get("windowLimits")
    if isinstance(limits, dict) and limits.get("limited") is True:
        five = _window_tier(limits.get("fiveHour"), now)
        if five is not None:
            result["5h"] = five
        weekly = _window_tier(limits.get("weekly"), now)
        if weekly is not None:
            result["weekly"] = weekly

    if total_pool > 0.0:
        pct = max(0.0, min(100.0, total_spent / total_pool * 100.0))
        result["monthly"] = {
            "usage_percent": pct,
            "percent_remaining": max(0.0, 100.0 - pct),
            "reset_in_sec": monthly_reset,
            "used": total_spent,
            "cap": total_pool,
            "exact": True,
        }
    else:
        # Expired subscription with zero balance reads 100% used.
        result["monthly"] = {
            "usage_percent": 100.0,
            "percent_remaining": 0.0,
            "reset_in_sec": monthly_reset,
            "exact": True,
        }
    return result


def fetch_command_code_quota(api_key: str, http_proxy: str = "") -> dict:
    """Fetch Command Code rolling and billing-period monthly quota."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for Command Code")
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }

    whoami = _get_json("/alpha/whoami?limits=1", headers, http_proxy)
    org = whoami.get("org") if isinstance(whoami.get("org"), dict) else {}
    org_id = org.get("id") if isinstance(org.get("id"), str) and org.get("id") else None
    org_query = f"?orgId={quote(org_id, safe='')}" if org_id else ""

    credits = _get_json(f"/alpha/billing/credits{org_query}", headers, http_proxy)
    subscription = _get_json(f"/alpha/billing/subscriptions{org_query}", headers, http_proxy)

    sub_data = subscription.get("data") if isinstance(subscription.get("data"), dict) else {}
    period_start = sub_data.get("currentPeriodStart")
    params = []
    if isinstance(period_start, str) and period_start:
        params.append(f"since={quote(period_start, safe='')}")
    if org_id:
        params.append(f"orgId={quote(org_id, safe='')}")
    summary_query = f"?{'&'.join(params)}" if params else ""
    summary = _get_json(f"/alpha/usage/summary{summary_query}", headers, http_proxy)

    return _parse_quota(credits, subscription, summary)
