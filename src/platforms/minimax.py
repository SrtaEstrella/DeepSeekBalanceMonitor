"""MiniMax quota client — fetches Token Plan / Coding Plan usage and status page.

Coding Plan prefers `api.` hosts with `www.` fallback; Token Plan prefers `www.`
with `api.` fallback. Only 5h rolling and weekly windows exist.
"""
import re
import ssl
import time
import urllib.error
from datetime import datetime, timezone

from src.core.paths import log
from src.platforms._http import (
    clean_header_token,
    http_get_json,
    http_get_text,
    json_f64,
    parse_reset_seconds,
    read_limited_bytes,
    sanitize_message,
    HTML_BODY_LIMIT,
    JSON_BODY_LIMIT,
)

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Gecko/20100101 Firefox/148.0"

_API_HOST_CN = "https://api.minimaxi.com"
_API_HOST_GLOBAL = "https://api.minimax.io"
_WEB_HOST_CN = "https://www.minimaxi.com"
_WEB_HOST_GLOBAL = "https://www.minimax.io"
_TOKEN_PATH = "/v1/token_plan/remains"
_CODING_PATH = "/v1/api/openplatform/coding_plan/remains"
_MEDIA_MODELS = {"video", "speech", "music", "image"}

_MINIMAX_ENDPOINTS = {
    "minimax_token_cn":      ([_WEB_HOST_CN, _API_HOST_CN], _TOKEN_PATH),
    "minimax_token_global":  ([_WEB_HOST_GLOBAL, _API_HOST_GLOBAL], _TOKEN_PATH),
    "minimax_coding_cn":     ([_API_HOST_CN, _WEB_HOST_CN], _CODING_PATH),
    "minimax_coding_global": ([_API_HOST_GLOBAL, _WEB_HOST_GLOBAL], _CODING_PATH),
}


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def _parse_model_remains(remains_list, now: int | None = None) -> dict:
    """Prefer `general`, otherwise skip non-coding media models."""
    chosen = None
    for item in remains_list:
        if not isinstance(item, dict):
            continue
        name = str(item.get("model_name") or "").lower()
        if name == "general":
            chosen = item
            break
    if chosen is None:
        for item in remains_list:
            if not isinstance(item, dict):
                continue
            name = str(item.get("model_name") or "").lower()
            if name not in _MEDIA_MODELS:
                chosen = item
                break
    if chosen is None:
        raise ValueError("MiniMax API returned no general coding quota entry.")

    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())
    result = {}

    h5_pct = json_f64(chosen.get("current_interval_remaining_percent"))
    if h5_pct is not None:
        h5_rem = max(0.0, min(100.0, h5_pct))
        result["5h"] = {
            "usage_percent": max(0.0, 100.0 - h5_rem),
            "percent_remaining": h5_rem,
            "reset_in_sec": parse_reset_seconds(chosen.get("end_time"), now),
        }

    # current_weekly_status == 3 means no weekly cap; 2 means exhausted and stays.
    wk_status_raw = chosen.get("current_weekly_status")
    wk_status = None
    if isinstance(wk_status_raw, int) and not isinstance(wk_status_raw, bool):
        wk_status = wk_status_raw
    elif isinstance(wk_status_raw, str):
        try:
            wk_status = int(wk_status_raw.strip())
        except ValueError:
            wk_status = None
    if wk_status != 3:
        wk_pct = json_f64(chosen.get("current_weekly_remaining_percent"))
        if wk_pct is not None:
            wk_rem = max(0.0, min(100.0, wk_pct))
            result["weekly"] = {
                "usage_percent": max(0.0, 100.0 - wk_rem),
                "percent_remaining": wk_rem,
                "reset_in_sec": parse_reset_seconds(chosen.get("weekly_end_time"), now),
            }

    if not result:
        raise ValueError("MiniMax API returned no usage windows.")
    return result


def _parse_quota(data: dict, now: int | None = None) -> dict:
    if not isinstance(data, dict):
        raise ValueError("MiniMax API returned an unreadable payload.")
    base_resp = data.get("base_resp") if isinstance(data.get("base_resp"), dict) else {}
    sc_raw = base_resp.get("status_code", 0)
    try:
        status_code = int(sc_raw) if sc_raw is not None else 0
    except (TypeError, ValueError):
        status_code = 0
    if status_code != 0:
        msg = sanitize_message(str(base_resp.get("status_msg") or "no reason given"))
        raise ValueError(f"MiniMax API error {status_code}: {msg}")

    nested = data.get("data") if isinstance(data.get("data"), dict) else {}
    remains = nested.get("model_remains")
    if remains is None:
        remains = data.get("model_remains")
    if not isinstance(remains, list) or not remains:
        raise ValueError("MiniMax API returned no usage windows.")
    return _parse_model_remains(remains, now)


def fetch_minimax_quota(platform_key: str, api_key: str, http_proxy: str = "") -> dict:
    """Fetch MiniMax quota windows with host fallback and transient retry."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for MiniMax")
    endpoint = _MINIMAX_ENDPOINTS.get(platform_key)
    if not endpoint:
        raise ValueError(f"Unknown MiniMax platform: {platform_key}")
    hosts, path = endpoint
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Connection": "close",
    }

    last_err = "MiniMax request failed"
    for idx, host in enumerate(hosts):
        url = host + path
        try_fallback = False
        for attempt in range(3):
            try:
                data = http_get_json(url, headers=headers, timeout=10, proxy_url=http_proxy)
                return _parse_quota(data)
            except ValueError:
                raise  # API-level errors are not transient
            except urllib.error.HTTPError as e:
                if e.code == 404 and idx + 1 < len(hosts):
                    last_err = f"MiniMax API error: HTTP {e.code}"
                    try_fallback = True
                    break
                if e.code == 401:
                    raise ValueError("Invalid API key (401)")
                if e.code in (403, 404):
                    raise ValueError(f"MiniMax API error: HTTP {e.code}: {_read_http_error(e)}")
                last_err = f"MiniMax API error: HTTP {e.code}: {_read_http_error(e)}"
                if attempt < 2:
                    time.sleep(1.0)
            except (urllib.error.URLError, ssl.SSLError, ConnectionError, TimeoutError) as e:
                last_err = f"MiniMax request failed: {sanitize_message(str(e))}"
                if idx + 1 < len(hosts):
                    try_fallback = True
                    break
                if attempt < 2:
                    time.sleep(1.0)
        if not try_fallback:
            break
    raise ValueError(last_err)


def parse_minimax_status_page(html: str) -> dict | None:
    """Parse status.minimax.io HTML. Returns None when unrecognizable (never silent healthy)."""
    if not html:
        return None
    full = " ".join(html.split("\n"))
    llm_match = re.search(
        r"Large Language Models.*?(Operational|Degraded|Partial Outage|Major Outage|Under Maintenance)",
        full,
        re.IGNORECASE,
    )
    if llm_match:
        status_text = llm_match.group(1).strip().lower()
        if "operational" in status_text:
            return {"indicator": "none", "api_operational": True}
        if "degraded" in status_text:
            return {"indicator": "minor", "api_operational": False}
        if "partial" in status_text or "major" in status_text:
            return {"indicator": "major", "api_operational": False}
        if "maintenance" in status_text:
            return {"indicator": "maintenance", "api_operational": False}
        if "outage" in status_text:
            return {"indicator": "critical", "api_operational": False}

    if "all systems operational" in full.lower():
        return {"indicator": "none", "api_operational": True}
    return None


def fetch_minimax_service_status(http_proxy: str = ""):
    """Fetch MiniMax service status from status.minimax.io. Returns None on failure/unknown."""
    try:
        html = http_get_text(
            "https://status.minimax.io/",
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            timeout=5,
            proxy_url=http_proxy,
            max_bytes=HTML_BODY_LIMIT,
        )
        return parse_minimax_status_page(html)
    except Exception as e:
        log(f"MiniMax status fetch failed: {sanitize_message(str(e))}")
        return None
