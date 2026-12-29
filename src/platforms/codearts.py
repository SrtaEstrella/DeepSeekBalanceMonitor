"""Huawei Cloud CodeArts credit buckets.

The CodeArts gateway uses Huawei's ``SDK-HMAC-SHA256`` signature with a
permanent AK/SK pair. This client implements only the signed
``GET /snap-manager/v1/statistics/plugin`` call, so no local proxy, environment
variable or web login is involved.
"""
import hashlib
import hmac
from datetime import datetime, timezone

from src.platforms._http import (
    clean_header_token,
    http_get_json,
    json_f64,
    sanitize_message,
)

HOST = "snap-access.cn-north-4.myhuaweicloud.com"
PATH = "/snap-manager/v1/statistics/plugin"
URL = "https://" + HOST + PATH

# Metric name in the answer -> window name in the quota map.
METRICS = {
    "usageTotalPackageCredit": "total",
    "usageBasicPackageCredit": "basic",
    "usageOnDemandPackageCredit": "on_demand",
    "usageBonusPackageCredit": "bonus",
}


def split_credentials(raw: str) -> tuple[str, str]:
    """Split a stored AK/SK secret (two lines or ``AK:SK``)."""
    text = (raw or "").strip()
    if "\n" in text:
        ak, sk = text.split("\n", 1)
    elif ":" in text:
        ak, sk = text.split(":", 1)
    else:
        raise ValueError("CodeArts needs an AK and an SK (two lines, or AK:SK).")
    ak, sk = clean_header_token(ak), clean_header_token(sk)
    if not ak or not sk:
        raise ValueError("CodeArts needs both an AK and an SK.")
    return ak, sk


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac_hex(key: bytes, data: bytes) -> str:
    return hmac.new(key, data, hashlib.sha256).hexdigest()


def _canonical_request(headers: dict[str, str], payload_hash: str) -> str:
    names = ";".join(sorted(headers))
    lines = "\n".join(f"{name}:{headers[name]}" for name in sorted(headers))
    return f"GET\n{PATH}/\n\n{lines}\n\n{names}\n{payload_hash}"


def _signed_headers(ak: str, sk: str, date: str, payload_hash: str) -> dict[str, str]:
    headers = {
        "agent-type": "PromptCenter",
        "content-type": "application/json",
        "host": HOST,
        "x-language": "zh-cn",
        "x-sdk-content-sha256": payload_hash,
        "x-sdk-date": date,
    }
    signed_names = ";".join(sorted(headers))
    canonical_hash = _sha256_hex(_canonical_request(headers, payload_hash).encode())
    string_to_sign = f"SDK-HMAC-SHA256\n{date}\n{canonical_hash}"
    signature = _hmac_hex(sk.encode(), string_to_sign.encode())
    headers["authorization"] = (
        f"SDK-HMAC-SHA256 Access={ak},SignedHeaders={signed_names},Signature={signature}"
    )
    return headers


def _number(value) -> float:
    parsed = json_f64(value)
    return parsed if parsed is not None else 0.0


def _parse_usage(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("CodeArts usage response is unreadable")
    code = data.get("code")
    try:
        code_value = int(code) if code is not None else 0
    except (TypeError, ValueError):
        code_value = 0
    if code_value != 0:
        message = data.get("message") or data.get("msg") or "request rejected"
        raise ValueError(f"CodeArts API error: {message} (code {code_value})")

    root = data.get("data") if isinstance(data.get("data"), dict) else data
    metrics = root.get("metrics") if isinstance(root, dict) else None
    if not isinstance(metrics, list):
        raise ValueError("CodeArts usage response has no metrics.")

    quota = {}
    for metric in metrics:
        if not isinstance(metric, dict):
            continue
        name = metric.get("name")
        window = METRICS.get(name)
        if not window:
            continue
        if metric.get("show") is False:
            continue
        limit = _number(metric.get("package_credit_amount"))
        if limit <= 0:
            continue
        remain = metric.get("package_credit_remain")
        used = metric.get("package_credit_used")
        if used is None:
            used = max(0.0, limit - _number(remain))
        used = max(0.0, min(limit, _number(used)))
        percent = used / limit * 100.0
        quota[window] = {
            "usage_percent": percent,
            "percent_remaining": max(0.0, 100.0 - percent),
            "reset_in_sec": 0,
            "used": used,
            "cap": limit,
            "exact": True,
        }

    if not quota:
        raise ValueError("CodeArts returned no credit buckets for this account.")
    return quota


def fetch_codearts_quota(credentials: str, http_proxy: str = "") -> dict:
    """Read the account's CodeArts credit buckets."""
    ak, sk = split_credentials(credentials)
    date = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    signed = _signed_headers(ak, sk, date, _sha256_hex(b""))
    # urllib sets Host itself; signing it is enough.
    headers = {name: value for name, value in signed.items() if name != "host"}
    try:
        data = http_get_json(URL, headers=headers, timeout=15, proxy_url=http_proxy)
    except Exception as e:
        raise ValueError(f"CodeArts request failed: {sanitize_message(str(e))}")
    return _parse_usage(data)
