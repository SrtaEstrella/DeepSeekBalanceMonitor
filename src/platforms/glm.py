"""GLM Coding Plan usage and pay-as-you-go balance client (CN and Global).

Coding Plan:
  GET /api/monitor/usage/quota/limit
  Each TOKENS_LIMIT / CREDIT_LIMIT entry carries a `unit` field (3 = 5h,
  6 = weekly). When `unit` is absent or unrecognized, entries without a
  `nextResetTime` fill `5h` first, then the remainder sort by reset time.
  TIME_LIMIT is the monthly MCP tool-call window.

Pay-as-you-go balance:
  GET /api/biz/account/query-customer-account-report
  Prefers `data.availableBalance`, falling back to `data.balance`.

Auth: sends bare key first with `Accept-Language: en-US,en`, retrying once
      with `Bearer <key>` on HTTP 401.
"""
import urllib.error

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

_GLM_ENDPOINTS = {
    "glm_coding_cn":     ("https://open.bigmodel.cn", "CNY"),
    "glm_coding_global": ("https://api.z.ai",         "USD"),
}
_GLM_BALANCE_ENDPOINTS = {
    "glm_payg_cn":       ("https://open.bigmodel.cn", "CNY"),
    "glm_payg_global":   ("https://api.z.ai",         "USD"),
}


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def _is_no_coding_plan_message(message: str) -> bool:
    lower = message.lower()
    compact = "".join(ch for ch in lower if not ch.isspace() and ch not in ("_", "-"))
    if "codingplan" not in compact:
        return False
    return any(
        kw in lower
        for kw in (
            "不存在",
            "没有",
            "未开通",
            "not exist",
            "not found",
            "not have",
            "doesn't have",
            "no coding plan",
            "not subscribed",
        )
    )


def _check_envelope(body: dict) -> None:
    if not isinstance(body, dict):
        raise ValueError("GLM API returned an unexpected payload")
    success = body.get("success") if isinstance(body.get("success"), bool) else None
    code_raw = body.get("code")
    code = None
    if isinstance(code_raw, int) and not isinstance(code_raw, bool):
        code = code_raw
    elif isinstance(code_raw, str):
        try:
            code = int(code_raw.strip())
        except ValueError:
            code = None

    if success is False:
        failed = True
    elif code is not None:
        failed = code not in (0, 200)
    elif success is True:
        failed = False
    else:
        failed = True

    if not failed:
        return

    msg = str(body.get("msg") or body.get("message") or "no reason given")
    code_label = code if code is not None else -1
    if _is_no_coding_plan_message(msg):
        raise ValueError(
            f"GLM API error {code_label}: {sanitize_message(msg)} "
            "(no Coding Plan subscription; use GLM Balance instead)"
        )
    raise ValueError(f"GLM API error {code_label}: {sanitize_message(msg)}")


def _fetch_glm_json(url: str, api_key: str, http_proxy: str = "") -> dict:
    key = clean_header_token(api_key)
    base_headers = {
        "Authorization": key,
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
        "Accept-Language": "en-US,en",
    }
    try:
        return http_get_json(url, headers=base_headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code != 401:
            if e.code == 403:
                raise ValueError("GLM access denied (403 Forbidden).")
            raise ValueError(f"GLM API error: HTTP {e.code}: {_read_http_error(e)}")
        bearer_headers = dict(base_headers)
        bearer_headers["Authorization"] = f"Bearer {key}"
        try:
            return http_get_json(url, headers=bearer_headers, timeout=10, proxy_url=http_proxy)
        except urllib.error.HTTPError as e2:
            if e2.code == 401:
                raise ValueError("GLM authentication failed (401 Unauthorized).")
            if e2.code == 403:
                raise ValueError("GLM access denied (403 Forbidden).")
            raise ValueError(f"GLM API error: HTTP {e2.code}: {_read_http_error(e2)}")
    except Exception as e:
        raise ValueError(f"GLM request failed: {sanitize_message(str(e))}")


def _parse_window(entry: dict, now: int | None = None) -> dict:
    pct = json_f64(entry.get("percentage"))
    if pct is None:
        pct = 0.0
    pct = max(0.0, min(100.0, pct))
    return {
        "usage_percent": pct,
        "percent_remaining": max(0.0, min(100.0, 100.0 - pct)),
        "reset_in_sec": parse_reset_seconds(entry.get("nextResetTime"), now),
    }


def _parse_quota(data: dict, now: int | None = None) -> dict:
    _check_envelope(data)
    d = data.get("data")
    limits = d.get("limits") if isinstance(d, dict) else None
    if not isinstance(limits, list) or not limits:
        raise ValueError("GLM API returned no usage windows.")

    five_hour = None
    weekly = None
    unclassified = []

    for item in limits:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or "").upper()
        if kind not in ("TOKENS_LIMIT", "CREDIT_LIMIT"):
            continue
        win = _parse_window(item, now)
        reset_raw = json_f64(item.get("nextResetTime"))
        reset_key = int(reset_raw) if reset_raw is not None else None
        unit = item.get("unit")
        if unit == 3 and five_hour is None:
            five_hour = win
        elif unit == 6 and weekly is None:
            weekly = win
        else:
            unclassified.append((reset_key, win))

    # Missing nextResetTime sorts first so an idle 5h window claims `5h`.
    unclassified.sort(key=lambda pair: (pair[0] is not None, pair[0] if pair[0] is not None else 0))
    fallback = iter(win for _, win in unclassified)

    result = {}
    h5_val = five_hour if five_hour is not None else next(fallback, None)
    wk_val = weekly if weekly is not None else next(fallback, None)
    if h5_val is not None:
        result["5h"] = h5_val
    if wk_val is not None:
        result["weekly"] = wk_val

    for item in limits:
        if isinstance(item, dict) and str(item.get("type") or "").upper() == "TIME_LIMIT":
            result["monthly"] = _parse_window(item, now)
            break

    if not result:
        raise ValueError("GLM API returned no usage windows.")
    return result


def _parse_balance(body: dict, currency: str) -> dict:
    _check_envelope(body)
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    available = json_f64(data.get("availableBalance"))
    if available is None:
        available = json_f64(data.get("balance"))
    if available is None:
        raise ValueError("GLM balance response missing availableBalance/balance.")
    clamped = max(0.0, available)
    return {
        "is_available": clamped > 0.0,
        "all_balances": {
            currency: {
                "total_balance": clamped,
                "granted_balance": 0.0,
                "topped_up_balance": clamped,
            }
        },
    }


def fetch_glm_quota(api_key: str, platform_key: str = "glm_coding_cn",
                    http_proxy: str = "") -> dict:
    """Fetch GLM Coding Plan quota windows."""
    if not clean_header_token(api_key):
        raise ValueError("No API key provided for GLM Coding Plan")
    endpoint = _GLM_ENDPOINTS.get(platform_key)
    if not endpoint:
        raise ValueError(f"Unknown GLM platform: {platform_key}")
    base_url, _currency = endpoint
    url = base_url + "/api/monitor/usage/quota/limit"
    data = _fetch_glm_json(url, api_key, http_proxy=http_proxy)
    return _parse_quota(data)


def fetch_glm_balance(api_key: str, platform_key: str = "glm_payg_cn",
                      http_proxy: str = "") -> dict:
    """Fetch GLM pay-as-you-go account balance."""
    if not clean_header_token(api_key):
        raise ValueError("No API key provided for GLM Balance")
    endpoint = _GLM_BALANCE_ENDPOINTS.get(platform_key)
    if not endpoint:
        raise ValueError(f"Unknown GLM balance platform: {platform_key}")
    base_url, currency = endpoint
    url = base_url + "/api/biz/account/query-customer-account-report"
    data = _fetch_glm_json(url, api_key, http_proxy=http_proxy)
    return _parse_balance(data, currency)
