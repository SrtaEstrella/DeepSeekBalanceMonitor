"""
Opencode Go quota client.

Preferred: GET https://opencode.ai/console/api/go/status
  Returns exact micro-cent meters: access.meters.{fiveHour,week,month}
  with limitMicroCents, usedMicroCents and resetsAt.
Fallback: GET https://opencode.ai/zen/go/v1/usage
  Returns {"usage": {"rolling": {"status","percent","resetsAt"}, "weekly": {...}, "monthly": {...}}}
  whose percentages are integers.
"""
from datetime import datetime, timezone
import urllib.error

from src.platforms._http import install_proxy as _install_proxy
from src.platforms._http import http_get_json, format_reset_short  # re-export

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Gecko/20100101 Firefox/148.0"
CONSOLE_STATUS_URL = "https://opencode.ai/console/api/go/status"
OFFICIAL_URL = "https://opencode.ai/zen/go/v1/usage"
CONSOLE_PRODUCTS = ("go", "go-plus", "go-teams")


def _reset_seconds(resets_at) -> int:
    if not resets_at:
        return 0
    try:
        reset_dt = datetime.fromisoformat(str(resets_at).replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        return max(0, int((reset_dt - now).total_seconds()))
    except Exception:
        return 0


def _parse_console_meter(meter, fallback_reset=None) -> dict | None:
    """One exact Console meter, in percent of its own micro-cent pool."""
    if not isinstance(meter, dict):
        return None
    try:
        limit = float(meter.get("limitMicroCents"))
        used = float(meter.get("usedMicroCents"))
        if limit <= 0:
            return None
        up = max(0.0, min(100.0, used / limit * 100.0))
        return {
            "usage_percent": up,
            "percent_remaining": max(0.0, 100.0 - up),
            "reset_in_sec": _reset_seconds(meter.get("resetsAt") or fallback_reset),
            "exact": True,
        }
    except (TypeError, ValueError):
        return None


def _parse_console_quota(data: dict) -> dict:
    """Parse the Console Go status payload.

    `access` is null when there is no active subscription; each missing meter
    is skipped. Raises ValueError when nothing usable remains.
    """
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
    quota = {
        "rolling": _parse_console_meter(meters.get("fiveHour")),
        "weekly": _parse_console_meter(meters.get("week")),
        "monthly": _parse_console_meter(meters.get("month"), access.get("endsAt")),
    }
    if not any(quota.values()):
        raise ValueError("OpenCode Go console returned no usage windows")
    return quota


def _parse_window(data: dict, key: str) -> dict | None:
    """Parse a usage window from the public response.
    Actual format: {"rolling": {"status": "ok", "percent": 4, "resetsAt": "ISO8601"}}
    """
    w = data.get(key)
    if not isinstance(w, dict):
        return None
    try:
        up = float(w.get("percent", w.get("usagePercent", 0)))
        reset_sec = _reset_seconds(w.get("resetsAt"))
        if not reset_sec:
            reset_sec = int(w.get("resetInSec", 0))
        up = max(0.0, min(100.0, up))   # shared contract §7.3: clamp to [0, 100]
        return {"usage_percent": up, "percent_remaining": max(0.0, 100.0 - up), "reset_in_sec": reset_sec}
    except Exception:
        return None


def fetch_opencode_quota(api_key: str, http_proxy: str = "") -> dict:
    """Fetch OpenCode Go quota, preferring the Console's exact meters.

    Falls back to the public usage endpoint and returns its integer
    percentages unchanged when the Console endpoint is unavailable.

    Returns:
        {"rolling": {"usage_percent", "percent_remaining", "reset_in_sec"},
         "weekly": ..., "monthly": ...}
    Raises ValueError on failure.
    """
    if not api_key or not api_key.strip():
        raise ValueError("No API key provided for OpenCode Go")

    _install_proxy(http_proxy or "")
    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "x-api-key": api_key.strip(),
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    try:
        data = http_get_json(CONSOLE_STATUS_URL, headers=headers, timeout=10)
        return _parse_console_quota(data)
    except Exception:
        pass

    try:
        data = http_get_json(OFFICIAL_URL, headers=headers, timeout=10)
        # wrap: actual response is {"usage": {...}}
        usage_data = data.get("usage", data)
        if isinstance(usage_data, dict) and usage_data.get("type") == "error":
            raise ValueError(usage_data.get("error", {}).get("message", "API error"))
        quota = {
            "rolling": _parse_window(usage_data, "rolling"),
            "weekly": _parse_window(usage_data, "weekly"),
            "monthly": _parse_window(usage_data, "monthly"),
        }
        if quota["rolling"] is None and quota["weekly"] is None and quota["monthly"] is None:
            raise ValueError("No usage data returned from OpenCode Go API")
        return quota
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("Invalid API key (401)")
        raise ValueError(f"OpenCode Go API error: HTTP {e.code}")
