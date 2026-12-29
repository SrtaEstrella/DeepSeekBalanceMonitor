"""Shared HTTP, security redaction, and parsing helpers for platform clients."""
import json
import math
import re
import socket
import urllib.request
from datetime import datetime, timezone

socket.setdefaulttimeout(15)

JSON_BODY_LIMIT = 1024 * 1024       # 1 MiB
HTML_BODY_LIMIT = 4 * 1024 * 1024   # 4 MiB

_SECRET_KEYS = (
    "authorization",
    "x-api-key",
    "access_token",
    "refresh_token",
    "auth_token",
    "secret_key",
    "api_key",
    "api-key",
    "api key",
    "apikey",
    "password",
    "passwd",
    "token",
    "secret",
)
_SECRET_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    + "|".join(re.escape(k) for k in _SECRET_KEYS)
    + r")[\"']?\s*[:=]\s*("
    + r"\"(?:\\.|[^\"])*\"|'(?:\\.|[^'])*'"
    + r"|(?:Bearer|Basic|Token)\s+[^\s,;)\]}\"']+"
    + r"|[^\s,;)\]}\"']+"
    + r")",
    re.IGNORECASE,
)
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE)
_TOKEN_PREFIX_RE = re.compile(r"\b(?:sk|tp)-[A-Za-z0-9_-]{6,}")


def clean_header_token(token: str) -> str:
    """Strip surrounding whitespace and ASCII control characters from a header value."""
    if not token:
        return ""
    return "".join(ch for ch in token.strip() if ord(ch) >= 32 and ord(ch) != 127)


def sanitize_message(text: str, max_len: int = 120) -> str:
    """Redact credentials, collapse whitespace, and cap error message length."""
    if text is None:
        return "unknown"
    raw = str(text)

    def _replace_named(match: re.Match) -> str:
        name = match.group(1)
        val = match.group(2)
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            return f"{name}={val[0]}[REDACTED]{val[-1]}"
        return f"{name}=[REDACTED]"

    redacted = _SECRET_KEY_RE.sub(_replace_named, raw)
    redacted = _BEARER_RE.sub("Bearer [REDACTED]", redacted)
    redacted = _TOKEN_PREFIX_RE.sub("[REDACTED]", redacted)
    cleaned = " ".join(redacted.split())
    if not cleaned:
        return "unknown"
    return cleaned[:max_len]


def json_f64(value) -> float | None:
    """Parse a finite float from int/float/numeric string, rejecting bool/NaN/Inf."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        num = float(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            num = float(text)
        except ValueError:
            return None
    else:
        return None
    return num if math.isfinite(num) else None


def parse_reset_seconds(value, now: int | None = None) -> int:
    """Parse seconds remaining from an epoch (sec or ms) or ISO 8601 / UTC datetime string."""
    if value is None or isinstance(value, bool):
        return 0
    if now is None:
        now = int(datetime.now(timezone.utc).timestamp())

    num = json_f64(value)
    if num is not None:
        if num <= 0:
            return 0
        # Values >= 1e11 are millisecond timestamps (year > 5138 in seconds).
        sec = num / 1000.0 if num >= 100_000_000_000.0 else num
        return max(0, int(sec - now))

    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0
        try:
            dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            try:
                dt = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                return 0
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int(dt.timestamp() - now))

    return 0


def build_opener(proxy_url: str = "") -> urllib.request.OpenerDirector:
    """Build a request-local opener so concurrent polls never fight over global state."""
    proxy = (proxy_url or "").strip()
    if proxy:
        handler = urllib.request.ProxyHandler({"http": proxy, "https": proxy})
    else:
        handler = urllib.request.ProxyHandler({})
    return urllib.request.build_opener(handler)


def install_proxy(proxy_url: str):
    """Install a global HTTP/HTTPS opener (kept for backwards compatibility)."""
    urllib.request.install_opener(build_opener(proxy_url))


def read_limited_bytes(resp, limit: int = JSON_BODY_LIMIT) -> bytes:
    """Read up to `limit` bytes from a response, raising ValueError if exceeded."""
    data = resp.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"response body exceeded {limit} bytes")
    return data


def http_get_text(
    url: str,
    headers: dict | None = None,
    timeout: int = 15,
    proxy_url: str = "",
    max_bytes: int = JSON_BODY_LIMIT,
) -> str:
    """GET a text endpoint using a request-local opener and bounded body size."""
    req = urllib.request.Request(url, headers=headers or {})
    opener = build_opener(proxy_url)
    with opener.open(req, timeout=timeout) as resp:
        return read_limited_bytes(resp, max_bytes).decode("utf-8", "replace")


def http_get_json(
    url: str,
    headers: dict | None = None,
    timeout: int = 15,
    proxy_url: str = "",
    max_bytes: int = JSON_BODY_LIMIT,
) -> dict:
    """GET a JSON endpoint. Returns parsed dict; raises HTTPError on 4xx/5xx,
    URLError on network failure, ValueError on oversized/invalid body."""
    text = http_get_text(
        url,
        headers=headers,
        timeout=timeout,
        proxy_url=proxy_url,
        max_bytes=max_bytes,
    )
    return json.loads(text)


def format_reset_short(sec: int, lang: str = "zh") -> str:
    """Compact reset countdown, e.g. `3天2小时重置` / `2d5h`."""
    if sec <= 0:
        return "—"
    d = sec // 86400
    h = (sec % 86400) // 3600
    m = (sec % 3600) // 60
    if lang == "zh":
        if d > 0:
            return f"{d}天{h}小时重置"
        if h > 0:
            return f"{h}小时{m}分重置"
        return f"{m}分钟后重置"
    else:
        if d > 0:
            return f"{d}d{h}h"
        if h > 0:
            return f"{h}h{m}m"
        return f"{m}m"
