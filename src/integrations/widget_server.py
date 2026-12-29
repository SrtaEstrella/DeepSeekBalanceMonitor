"""Local widget interface — the dsmon2-widget contract on 127.0.0.1:18964.

Aligned with docs/INTERFACES.md §1 (Rust 2.x v2.5.1):
  - `widget_order` ordering via `config.widget_accounts`
  - 36-day heatmap (`HEATMAP_DAYS = 36`)
  - `window_monthly_code` support
  - top-level `today_spend` picks the first account that has one
  - loopback-only Host validation, 8 KiB request bound, 5 s /check cooldown,
    and serialized payload cache keyed by `(days, revision, lang, order)`
"""
import json
import threading
import time
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from src.core.config import log, widget_accounts
from src.core.secure_settings import read_api_key_for_id
from src.core.storage import (
    get_balance_series,
    get_consumption_rate,
    get_package_daily_usage,
    get_refined_remaining,
    get_today_total_spend,
)
from src.platforms.registry import get_platform

PORT = 18964
PAYLOAD_VERSION = 3
PROVIDER = {"name": "deepseek-balance-monitor", "version": "2.5.1"}

DAYS = (1, 7, 30)
DEFAULT_DAYS = 7
HEATMAP_DAYS = 36
MAX_SERIES_POINTS = 240
MAX_REQUEST_BYTES = 8 * 1024
MAX_HEADER_LINES = 64
CHECK_COOLDOWN_SECS = 5.0
CACHE_TTL_SECS = 2.0

_WINDOW_KEYS = {
    "5h": ("5h", "rolling"),
    "weekly": ("weekly",),
    "monthly": ("monthly",),
    "monthly_code": ("monthly_code",),
    "total": ("total",),
    "basic": ("basic",),
    "on_demand": ("on_demand",),
    "bonus": ("bonus",),
}
_WINDOW_LABEL_KEYS = {
    "5h": "window_5h",
    "weekly": "window_weekly",
    "monthly": "window_monthly",
    "monthly_code": "window_monthly_code",
    "total": "window_total",
    "basic": "window_basic",
    "on_demand": "window_on_demand",
    "bonus": "window_bonus",
}


def _parse_days(query: str) -> int:
    values = parse_qs(query).get("days")
    if not values:
        return DEFAULT_DAYS
    try:
        days = int(values[0])
    except (TypeError, ValueError):
        return DEFAULT_DAYS
    return days if days in DAYS else DEFAULT_DAYS


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return True
    value = host.strip().lower()
    if value.startswith("[::1]"):
        return True
    bare = value.split(":", 1)[0]
    return bare in ("127.0.0.1", "localhost")


def _display_name(platform: str) -> str:
    meta = get_platform(platform)
    return meta.display_name if meta else platform


def _balance_entries(balances: dict) -> list:
    entries = []
    for currency, balance in balances.items():
        entries.append({
            "currency": currency,
            "total_balance": balance.get("total_balance", 0.0),
            "topped_up_balance": balance.get("topped_up_balance", 0.0),
            "granted_balance": balance.get("granted_balance", 0.0),
        })
    return entries


def _rate_entry(api_id: str) -> dict | None:
    try:
        result = get_consumption_rate(days=7, api_id=api_id)
    except Exception as e:
        log(f"Widget rate lookup failed: {e}")
        return None
    if not result:
        return None
    hourly_rate, busy_hours, currency = result
    return {
        "hourly_rate": hourly_rate,
        "busy_hours_left": busy_hours,
        "currency": currency,
    }


def _series(api_id: str, days: int) -> list:
    rows = get_balance_series(api_id, days)
    points = []
    for timestamp, total in rows:
        try:
            moment = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
        except (TypeError, ValueError):
            continue
        points.append({"t": int(moment.timestamp()), "v": total})
    return _thinned(points)


def _thinned(points: list) -> list:
    if len(points) <= MAX_SERIES_POINTS:
        return points
    step = -(-len(points) // MAX_SERIES_POINTS)  # ceil
    last = len(points) - 1
    return [point for index, point in enumerate(points) if index % step == 0 or index == last]


def _windows(api_id: str, platform: str, package_data: dict) -> list:
    meta = get_platform(platform)
    names = meta.package_windows if meta else ["5h", "weekly", "monthly"]
    windows = []
    for name in names:
        data = None
        for key in _WINDOW_KEYS.get(name, (name,)):
            data = package_data.get(key)
            if data:
                break
        if not data:
            continue
        remaining = data.get("percent_remaining", 100 - data.get("usage_percent", 0))
        if not data.get("exact") and name in ("weekly", "monthly", "total"):
            refined = get_refined_remaining(api_id, target=name)
            if refined is not None:
                remaining = refined
        usage = max(0.0, min(100.0, 100.0 - remaining))
        windows.append({
            "name_key": _WINDOW_LABEL_KEYS.get(name, name),
            "usage_percent": round(usage, 2),
            "reset_in_sec": int(data.get("reset_in_sec") or 0),
        })
    return windows


def _daily(api_id: str, platform: str = "") -> list:
    usage = []
    for day, used in get_package_daily_usage(api_id, HEATMAP_DAYS, platform=platform):
        try:
            weekday = date.fromisoformat(day).weekday()  # 0 = Monday
        except ValueError:
            weekday = 0
        usage.append({"date": day, "used": used, "weekday": weekday})
    return usage


def _platform_status(platform: str, status: dict | None) -> str | None:
    if platform != "deepseek" and not platform.startswith("minimax_"):
        return None
    if not status:
        return None
    return status.get("indicator")


def _platform_entry(app, api: dict, cache: dict, days: int) -> dict:
    platform = api.get("platform", "")
    api_id = api.get("id") or ""
    entry = {
        "key": platform,
        "account_id": api_id,
        "account_name": api.get("name") or _display_name(platform),
        "display": _display_name(platform),
        "kind": api.get("mode", "payg"),
        "balances": [],
        "rate": None,
        "windows": [],
        "series": [],
        "daily": [],
        "today_spend": None,
    }
    data = cache.get(api_id, {})

    if entry["kind"] == "package":
        entry["windows"] = _windows(api_id, platform, data.get("package_data") or {})
        entry["daily"] = _daily(api_id, platform)
    else:
        entry["balances"] = _balance_entries(data.get("balances") or {})
        entry["rate"] = _rate_entry(api_id)
        entry["series"] = _series(api_id, days)
        spent = get_today_total_spend(api_id)
        if spent:
            entry["today_spend"] = {
                "platform": platform,
                "account_id": api_id,
                "currency": spent[0],
                "amount": spent[1],
            }

    status = _platform_status(platform, data.get("service_status"))
    if status:
        entry["service_status"] = status
    return entry


def build_payload(app, days: int = DEFAULT_DAYS) -> dict:
    """Build the v3 widget payload ordered by `widget_order` then `apis`."""
    if days not in DAYS:
        days = DEFAULT_DAYS

    with app._lock:
        last_check = app.last_check
        checking = getattr(app, "checking", False)
        cache = dict(app._api_cache)

    apis = [
        api for api in widget_accounts(app.config)
        if read_api_key_for_id(api.get("id") or "")
    ]
    platforms = [_platform_entry(app, api, cache, days) for api in apis]

    # Top-level indicator prefers the configured preferred account, else first status.
    preferred_id = app.config.get("preferred_api_id") or ""
    preferred = next((api for api in apis if api.get("id") == preferred_id), None)
    status = None
    if preferred:
        status = _platform_status(
            preferred.get("platform", ""),
            (cache.get(preferred_id) or {}).get("service_status"),
        )
    if not status:
        status = next((p.get("service_status") for p in platforms if p.get("service_status")), None)

    # Top-level compatibility field: first account carrying a `today_spend`.
    today_spend = next((p["today_spend"] for p in platforms if p.get("today_spend")), None)

    now = datetime.now()
    return {
        "version": PAYLOAD_VERSION,
        "provider": PROVIDER,
        "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
        "lang": app.lang,
        "checking": checking,
        "service_status": status or "unknown",
        "last_check_at": last_check.strftime("%Y-%m-%d %H:%M:%S") if last_check else None,
        "last_check_sec": int((now - last_check).total_seconds()) if last_check else None,
        "today_spend": today_spend,
        "platforms": platforms,
    }


def _make_server(app, port: int = PORT) -> ThreadingHTTPServer:
    state_lock = threading.Lock()
    payload_cache: dict[tuple, tuple[float, bytes]] = {}
    last_check_trigger = [0.0]

    def _cached_body(days: int) -> bytes:
        with app._lock:
            rev = getattr(app, "snapshot_revision", 0)
            lang = app.lang
            order = tuple(app.config.get("widget_order") or [])
        key = (days, rev, lang, order)
        now_mono = time.monotonic()
        with state_lock:
            hit = payload_cache.get(key)
            if hit is not None and (now_mono - hit[0]) < CACHE_TTL_SECS:
                return hit[1]
        data = json.dumps(build_payload(app, days), ensure_ascii=False).encode("utf-8")
        with state_lock:
            payload_cache.clear()
            payload_cache[key] = (now_mono, data)
        return data

    class _Handler(BaseHTTPRequestHandler):
        def _respond_bytes(self, data: bytes):
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

        def _respond_status(self, code: int):
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()

        def _validate_request(self) -> int | None:
            if len(self.path.encode("utf-8", "ignore")) > MAX_REQUEST_BYTES:
                return 400
            if len(self.headers) > MAX_HEADER_LINES:
                return 431
            total_bytes = len(self.requestline.encode("latin-1", "ignore"))
            for k, v in self.headers.items():
                total_bytes += len(k) + len(v) + 4
                if total_bytes > MAX_REQUEST_BYTES:
                    return 431
            if not _is_loopback_host(self.headers.get("Host")):
                return 403
            return None

        def do_GET(self):
            err = self._validate_request()
            if err is not None:
                self._respond_status(err)
                return
            parsed = urlparse(self.path)
            if parsed.path not in ("/widget-status", "/check"):
                self._respond_status(404)
                return
            if parsed.path == "/check":
                now_mono = time.monotonic()
                fire = False
                with state_lock:
                    if (now_mono - last_check_trigger[0]) >= CHECK_COOLDOWN_SECS:
                        last_check_trigger[0] = now_mono
                        fire = True
                if fire:
                    trigger = getattr(app, "_trigger_check", None)
                    if trigger:
                        trigger()
            self._respond_bytes(_cached_body(_parse_days(parsed.query)))

        def _method_not_allowed(self):
            self._respond_status(405)

        do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = do_OPTIONS = _method_not_allowed

        def log_message(self, *args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), _Handler)


def start_widget_server(app) -> None:
    def _serve():
        try:
            server = _make_server(app)
        except OSError as e:
            log(f"Widget interface unavailable on 127.0.0.1:{PORT}: {e}")
            return
        log(f"Widget interface listening on 127.0.0.1:{PORT}")
        server.serve_forever()

    threading.Thread(target=_serve, daemon=True).start()
