"""Opencode Go quota client.

Preferred: GET https://opencode.ai/console/api/go/status
  Returns exact micro-cent meters: access.meters.{fiveHour,week,month}
  with limitMicroCents, usedMicroCents and resetsAt.
Fallback: GET https://opencode.ai/inference/go/v1/usage
          (on 404, falls back to https://opencode.ai/zen/go/v1/usage)
  Returns {"usage": {"rolling": {"status","percent","resetsAt"}, "weekly": {...}, "monthly": {...}}}
  whose percentages are integers.
"""
import json
import urllib.error
from datetime import datetime, timezone

from src.platforms._http import (
    clean_header_token,
    format_reset_short,  # re-export
    http_get_json,
    http_get_text,
    json_f64,
    parse_reset_seconds,
    read_limited_bytes,
    sanitize_message,
    JSON_BODY_LIMIT,
)

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Gecko/20100101 Firefox/148.0"
CONSOLE_STATUS_URL = "https://opencode.ai/console/api/go/status"
USAGE_URLS = (
    "https://opencode.ai/inference/go/v1/usage",
    "https://opencode.ai/zen/go/v1/usage",
)
OFFICIAL_URL = USAGE_URLS[1]  # kept for backward reference
MICRO_CENTS_PER_DOLLAR = 100_000_000.0
CONSOLE_PRODUCTS = ("go", "go-plus", "go-teams")


def _parse_api_error(text: str) -> str | None:
    try:
        value = json.loads(text)
    except Exception:
        return None
    if not isinstance(value, dict):
        return None
    err = value.get("error")
    if isinstance(err, dict) and isinstance(err.get("message"), str):
        return sanitize_message(err["message"])
    return None


def _reset_seconds(resets_at) -> int:
    return parse_reset_seconds(resets_at)


def _parse_console_meter(meter, fallback_reset=None, rolling: bool = False,
                         now: int | None = None) -> dict | None:
    """One exact Console meter, in percent of its own micro-cent pool."""
    if not isinstance(meter, dict):
        return None
    limit_mc = json_f64(meter.get("limitMicroCents"))
    used_mc = json_f64(meter.get("usedMicroCents"))
    if limit_mc is None or used_mc is None or limit_mc <= 0.0:
        return None
    cap = limit_mc / MICRO_CENTS_PER_DOLLAR
    used = max(0.0, used_mc / MICRO_CENTS_PER_DOLLAR)
    up = max(0.0, min(100.0, used / cap * 100.0))
    if rolling and used <= 0.0:
        reset_sec = 0
    else:
        reset_sec = parse_reset_seconds(meter.get("resetsAt") or fallback_reset, now)
    return {
        "usage_percent": up,
        "percent_remaining": max(0.0, 100.0 - up),
        "reset_in_sec": reset_sec,
        "used": used,
        "cap": cap,
        "exact": True,
    }


def _parse_console_quota(data: dict, now: int | None = None) -> dict:
    """Parse the Console Go status payload."""
    if not isinstance(data, dict):
        raise ValueError("OpenCode Go console returned an unreadable response")
    product = data.get("product")
    if product is not None and product not in CONSOLE_PRODUCTS:
        raise ValueError(f"OpenCode Go console reported product {product}")
    access = data.get("access")
    if not isinstance(access, dict):
        raise ValueError("No active OpenCode Go subscription")
    meters = access.get("meters")
    if not isinstance(meters, dict):
        raise ValueError("OpenCode Go console returned no meters")
    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    quota = {}
    five = _parse_console_meter(meters.get("fiveHour"), rolling=True, now=now)
    if five is not None:
        quota["rolling"] = five
    weekly = _parse_console_meter(meters.get("week"), rolling=True, now=now)
    if weekly is not None:
        quota["weekly"] = weekly
    monthly = _parse_console_meter(meters.get("month"), access.get("endsAt"), rolling=False, now=now)
    if monthly is not None:
        quota["monthly"] = monthly

    if not quota:
        raise ValueError("OpenCode Go console returned no usage windows")
    return quota


def _parse_window(data: dict, key: str, now: int | None = None) -> dict | None:
    """Defensively parse one window from the public usage response."""
    w = data.get(key)
    if not isinstance(w, dict):
        return None
    raw_pct = w.get("percent")
    if raw_pct is None:
        raw_pct = w.get("usagePercent")
    up = json_f64(raw_pct)
    if up is None:
        return None
    up = max(0.0, min(100.0, up))
    # When percent is 0, upstream `resetsAt` is a placeholder (`now + duration`).
    if up > 0.0:
        reset_sec = parse_reset_seconds(w.get("resetsAt"), now)
        if not reset_sec:
            raw_sec = json_f64(w.get("resetInSec"))
            reset_sec = max(0, int(raw_sec)) if raw_sec is not None else 0
    else:
        reset_sec = 0
    return {
        "usage_percent": up,
        "percent_remaining": max(0.0, 100.0 - up),
        "reset_in_sec": reset_sec,
    }


def _parse_usage_response(data: dict, now: int | None = None) -> dict:
    if not isinstance(data, dict):
        raise ValueError("OpenCode Go API returned an unreadable response")
    usage_data = data.get("usage")
    if not isinstance(usage_data, dict):
        raise ValueError("No usage data returned from OpenCode Go API")
    if usage_data.get("type") == "error":
        err = usage_data.get("error")
        msg = err.get("message") if isinstance(err, dict) else "API error"
        raise ValueError(sanitize_message(str(msg)))

    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    quota = {}
    for src_key, dst_key in (("rolling", "rolling"), ("weekly", "weekly"), ("monthly", "monthly")):
        parsed = _parse_window(usage_data, src_key, now=now)
        if parsed is not None:
            quota[dst_key] = parsed
    if not quota:
        raise ValueError("No usage data returned from OpenCode Go API")
    return quota


def fetch_opencode_quota(api_key: str, http_proxy: str = "") -> dict:
    """Fetch OpenCode Go quota, preferring Console exact meters.

    Falls back to `/inference/go/v1/usage`, then `/zen/go/v1/usage` on 404.
    """
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for OpenCode Go")

    headers = {
        "Authorization": f"Bearer {token}",
        "x-api-key": token,
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    try:
        data = http_get_json(CONSOLE_STATUS_URL, headers=headers, timeout=10, proxy_url=http_proxy)
        return _parse_console_quota(data)
    except Exception:
        pass

    last_error = "OpenCode Go API returned no response."
    for idx, url in enumerate(USAGE_URLS):
        try:
            data = http_get_json(url, headers=headers, timeout=10, proxy_url=http_proxy)
            return _parse_usage_response(data)
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise ValueError("Invalid OpenCode Go API key (401 Unauthorized).")
            if e.code == 403:
                raise ValueError("OpenCode Go API key is valid but has no active Go subscription (403 Forbidden).")
            if e.code == 404 and idx + 1 < len(USAGE_URLS):
                last_error = f"OpenCode Go API error HTTP {e.code}"
                continue
            try:
                body = read_limited_bytes(e, JSON_BODY_LIMIT).decode("utf-8", "replace")
            except Exception:
                body = ""
            msg = _parse_api_error(body) or sanitize_message(body)
            raise ValueError(f"OpenCode Go API error HTTP {e.code}: {msg}")
        except ValueError:
            raise
        except Exception as e:
            last_error = f"OpenCode Go request failed: {sanitize_message(str(e))}"
            if idx + 1 < len(USAGE_URLS):
                continue
            raise ValueError(last_error)

    raise ValueError(last_error)
