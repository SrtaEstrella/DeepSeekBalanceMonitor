"""OpenRouter balance client — USD payg.

Prefers `/api/v1/credits` (Management Key). When a regular inference key
receives `403 Forbidden`, falls back to `/api/v1/key` to read that key's
remaining cap when one is configured.
"""
import urllib.error

from src.platforms._http import (
    clean_header_token,
    http_get_json,
    json_f64,
    read_limited_bytes,
    sanitize_message,
    JSON_BODY_LIMIT,
)

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
API_BASE = "https://openrouter.ai/api/v1"


def _read_http_error(err: urllib.error.HTTPError) -> str:
    try:
        raw = read_limited_bytes(err, JSON_BODY_LIMIT).decode("utf-8", "replace")
    except Exception:
        raw = ""
    return sanitize_message(raw)


def _parse_credits_balance(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("OpenRouter API returned an unexpected payload")
    d = data.get("data") if isinstance(data.get("data"), dict) else data
    total = json_f64(d.get("total_credits"))
    used = json_f64(d.get("total_usage"))
    if total is None or used is None:
        raise ValueError("Missing or invalid OpenRouter credit amounts.")
    remaining = max(0.0, total - used)
    return {
        "is_available": remaining > 0.0,
        "all_balances": {
            "USD": {
                "total_balance": remaining,
                "topped_up_balance": max(0.0, total),
                "granted_balance": 0.0,
            }
        },
    }


def _parse_key_balance(body: dict) -> dict:
    if not isinstance(body, dict):
        raise ValueError("Missing OpenRouter key data.")
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    if json_f64(data.get("usage")) is None:
        raise ValueError("Missing or invalid OpenRouter key usage.")

    raw_limit = data.get("limit")
    raw_remaining = data.get("limit_remaining")
    limit = None if raw_limit is None else json_f64(raw_limit)
    remaining = None if raw_remaining is None else json_f64(raw_remaining)
    if raw_limit is not None and limit is None:
        raise ValueError("Invalid OpenRouter key limit.")
    if raw_remaining is not None and remaining is None:
        raise ValueError("Invalid OpenRouter key limit_remaining.")
    if (limit is None) != (remaining is None):
        raise ValueError("Inconsistent OpenRouter key limit fields.")
    if limit is None or remaining is None:
        raise ValueError(
            "OpenRouter inference key has no credit limit set; set a limit or use a management key."
        )

    bal = max(0.0, remaining)
    return {
        "is_available": bal > 0.0,
        "all_balances": {
            "USD": {
                "total_balance": bal,
                "topped_up_balance": max(0.0, limit),
                "granted_balance": 0.0,
            }
        },
    }


def _fetch_key_balance(headers: dict, http_proxy: str = "") -> dict:
    try:
        data = http_get_json(API_BASE + "/key", headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ValueError("OpenRouter rejected the key; check the key or use a management key.")
        raise ValueError(f"OpenRouter key API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"OpenRouter key request failed: {sanitize_message(str(e))}")
    return _parse_key_balance(data)


def fetch_openrouter_balance(api_key: str, platform_key: str = "openrouter",
                             http_proxy: str = "") -> dict:
    """Fetch OpenRouter balance via /credits, falling back to /key on HTTP 403."""
    token = clean_header_token(api_key)
    if not token:
        raise ValueError("No API key provided for OpenRouter")
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }
    try:
        data = http_get_json(API_BASE + "/credits", headers=headers, timeout=10, proxy_url=http_proxy)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ValueError("OpenRouter rejected the API key (401 Unauthorized).")
        if e.code == 403:
            return _fetch_key_balance(headers, http_proxy=http_proxy)
        raise ValueError(f"OpenRouter API error HTTP {e.code}: {_read_http_error(e)}")
    except Exception as e:
        raise ValueError(f"OpenRouter request failed: {sanitize_message(str(e))}")
    return _parse_credits_balance(data)
