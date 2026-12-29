"""
Balance history storage — SQLite-backed, for spend-rate / trend analysis.
"""
import csv
import os
import sqlite3
from datetime import date, datetime, timedelta

from src.core.paths import DB_FILE, CONFIG_DIR, LOG_FILE, log
from src.core.config import load_config
from src.platforms.registry import billing_col as BILLING_COL_MAP_REF
from src.platforms.registry import get_platform, PRIMARY_WINDOW_ORDER

SCHEMA_VERSION = 2
DEDUP_WINDOW_SECONDS = 120


def _ensure_balance_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS balance_history (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp       TEXT    NOT NULL,
            currency        TEXT    NOT NULL,
            total           REAL    NOT NULL,
            topped          REAL    NOT NULL,
            granted         REAL    NOT NULL,
            service_status  TEXT,
            api_id          TEXT
        )
    """)
    for col in ("service_status TEXT", "api_id TEXT"):
        try:
            conn.execute(f"ALTER TABLE balance_history ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    for ddl in (
        "CREATE INDEX IF NOT EXISTS idx_balance_api_ts ON balance_history(api_id, timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_balance_ts ON balance_history(timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_balance_currency_ts ON balance_history(currency, timestamp)",
    ):
        try:
            conn.execute(ddl)
        except sqlite3.OperationalError:
            pass
    try:
        cur = conn.execute("SELECT COUNT(*) FROM balance_history WHERE api_id IS NULL OR api_id=''")
        cnt = cur.fetchone()[0]
        if cnt > 0:
            cfg = load_config()
            pref = cfg.get("preferred_api_id") or (cfg.get("apis") or [{}])[0].get("id") if cfg.get("apis") else None
            if pref:
                conn.execute("UPDATE balance_history SET api_id=? WHERE api_id IS NULL OR api_id=''", (pref,))
    except Exception:
        pass
    try:
        conn.execute(
            "UPDATE balance_history SET "
            "total = MAX(0, topped) + MAX(0, granted), "
            "topped = MAX(0, topped), "
            "granted = MAX(0, granted) "
            "WHERE topped < 0 OR granted < 0"
        )
    except Exception:
        pass


def _ensure_package_schema(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS package_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            api_id TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            h5_percent REAL,
            h5_reset INTEGER,
            weekly_percent REAL,
            weekly_reset INTEGER,
            monthly_percent REAL,
            monthly_reset INTEGER,
            monthly_code_percent REAL,
            monthly_code_reset INTEGER,
            primary_used REAL,
            primary_cap REAL,
            service_status TEXT
        )
    """)
    for col in (
        "service_status TEXT",
        "monthly_code_percent REAL",
        "monthly_code_reset INTEGER",
        "primary_used REAL",
        "primary_cap REAL",
    ):
        try:
            conn.execute(f"ALTER TABLE package_history ADD COLUMN {col}")
        except sqlite3.OperationalError:
            pass
    for ddl in (
        "CREATE INDEX IF NOT EXISTS idx_package_api_ts ON package_history(api_id, timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_package_ts ON package_history(timestamp)",
    ):
        try:
            conn.execute(ddl)
        except sqlite3.OperationalError:
            pass


def _connect():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE))
    # WAL keeps the readers (the widget server, the history window, the macOS
    # app) off the writer's lock. Python's sqlite3 defaults to a 5 s timeout.
    conn.execute("PRAGMA journal_mode=WAL")
    ver = conn.execute("PRAGMA user_version").fetchone()[0]
    if ver < SCHEMA_VERSION:
        _ensure_balance_schema(conn)
        _ensure_package_schema(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    else:
        # Keep normalizing any negative buckets written externally (e.g. by older builds).
        cur = conn.execute(
            "UPDATE balance_history SET "
            "total = MAX(0, topped) + MAX(0, granted), "
            "topped = MAX(0, topped), "
            "granted = MAX(0, granted) "
            "WHERE topped < 0 OR granted < 0"
        )
        if cur.rowcount:
            conn.commit()
    return conn


def _is_duplicate_reading(conn: sqlite3.Connection, table: str, where_sql: str,
                          params: tuple, ts: str) -> bool:
    """Return True if the newest row is identical in timestamp or within 120 s."""
    try:
        cur = conn.execute(
            f"SELECT timestamp FROM {table} WHERE {where_sql} ORDER BY timestamp DESC LIMIT 1",
            params,
        )
        row = cur.fetchone()
        if not row or not row[0]:
            return False
        if row[0] == ts:
            return True
        last_dt = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
        now_dt = datetime.strptime(ts, "%Y-%m-%d %H:%M:%S")
        return abs((now_dt - last_dt).total_seconds()) < DEDUP_WINDOW_SECONDS
    except Exception:
        return False


def save_balance_record(currency: str, total: float, topped: float, granted: float,
                        service_status: str | None = None, api_id: str | None = None,
                        timestamp: str | None = None) -> bool:
    """Insert one balance record, skipping duplicates within the 120 s window."""
    try:
        conn = _connect()
        ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if not api_id:
            cfg = load_config()
            api_id = cfg.get("preferred_api_id", "")
        aid = api_id or ""
        if _is_duplicate_reading(
            conn, "balance_history", "api_id=? AND currency=?", (aid, currency), ts
        ):
            conn.close()
            return False
        conn.execute(
            "INSERT INTO balance_history (timestamp, currency, total, topped, granted, service_status, api_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (ts, currency, total, topped, granted, service_status, aid),
        )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        log(f"Failed to save balance record: {e}")
        return False


def get_refined_remaining_series(api_id: str, target: str = "monthly",
                                 days: int = 30) -> tuple:
    """Refined REMAINING% (100 - usage) at every observation in a window —
    the interpolation extends to historical data, not just the latest point.

    Model works on the usage series (positive deltas = consumption) and
    returns REMAINING for display consistency. The API's integer used% is
    ROUNDED (true usage within obs±0.5), so every point keeps the estimate
    inside (obs-0.5, obs+0.5] of ITS OWN observation — the refined remaining
    stays within raw 100-obs ± 0.5 and is always consistent with the
    observed rounded integer; the exact position is placed by real 5h-window
    spend converted via the platform's window pool ratio (d_usd*100/tpool,
    causal). The model is monotone within a billing period (remaining never
    increases while the quota is open); a fresh period re-anchors at the
    rounded midpoint (remaining = 100-obs).

    Internally it warms up over a longer window (90 days) so the front of
    the requested range already carries established rate/prefix (no
    artificial .5 plateaus); only points within the requested `days` are
    returned.

    Returns (timestamps, remaining_vals). Platforms with `precise_windows`
    return their recorded values untouched (no interpolation is applied).
    """
    from datetime import datetime, timedelta
    try:
        from src.core.config import load_config
        api = next((a for a in (load_config().get("apis") or [])
                    if a.get("id") == api_id), None)
        from src.platforms.registry import get_platform
        pmeta = get_platform((api or {}).get("platform", "")) if api else None
        precise = bool(pmeta and getattr(pmeta, "precise_windows", False))
        pools = (pmeta.window_pools if pmeta else None) or {}
        fpool = pools.get("5h")
        col_map = {"5h": "h5_percent", "weekly": "weekly_percent", "monthly": "monthly_percent",
                   "total": "monthly_percent", "basic": "h5_percent",
                   "on_demand": "weekly_percent"}
        tcol = col_map.get(target, "monthly_percent")
        if precise:
            # The API already reports exact percentages; return the recorded
            # series as-is instead of running the interpolation below.
            conn = _connect_package()
            cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
            cur = conn.execute(
                f"SELECT timestamp, {tcol} FROM package_history "
                f"WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
                (api_id or "", cutoff))
            rows = cur.fetchall()
            conn.close()
            ts_out = [ts for ts, obs in rows if obs is not None]
            v_out = [round(max(0.0, min(100.0, 100.0 - obs)), 2)
                     for _ts, obs in rows if obs is not None]
            return ts_out, v_out
        if not fpool or not pools.get(target):
            return [], []
        model_days = max(90, days)   # warm-up window for rate/prefix
        conn = _connect_package()
        cutoff = (datetime.now() - timedelta(days=model_days)).strftime("%Y-%m-%d %H:%M:%S")
        out_cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            f"SELECT timestamp, h5_percent, {tcol} FROM package_history "
            f"WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", cutoff))
        rows = cur.fetchall()
        conn.close()
        if len(rows) < 4:
            return [], []

        tidx = 2

        def _dt(a, b):
            try:
                from datetime import datetime as dt
                return (dt.strptime(b, "%Y-%m-%d %H:%M:%S") -
                        dt.strptime(a, "%Y-%m-%d %H:%M:%S")).total_seconds() / 3600.0
            except Exception:
                return 0.0

        tpool = pools.get(target)
        ts_out, v_out = [], []
        # CAUSAL refinement: every point uses only data up to its own
        # timestamp (prefix accumulated per target period; rate from the most
        # recent segments BEFORE the point). New online rows never change
        # historical values.
        u_cont = None        # continuous usage estimate (never quantized)
        # Band margin: the API's integer used% is ROUNDED (usage within
        # obs±0.5), so the continuous estimate may only move inside
        # (obs-0.5, obs+0.5) — remaining stays within raw 100-obs ± 0.5.
        # margin trims the band by 0.06 so 1-decimal display never rounds
        # across a half boundary (x.5 ambiguity) while keeping every refined
        # value consistent with the observed rounded integer.
        disp_margin = 0.06
        for i, r in enumerate(rows):
            ts, h5, obs = r[0], r[1], r[2]
            if obs is None:
                continue
            if i > 0:
                p_obs = rows[i-1][tidx]
                if p_obs is not None and obs < p_obs:
                    # period reset: usage dropped -> re-anchor at the rounded
                    # value's midpoint (remaining = 100-obs exactly)
                    u_cont = obs
                    continue
                a5, b5 = rows[i-1][1], h5
                d_usd = 0.0
                if a5 is not None and b5 is not None and b5 > a5:
                    d_usd = (b5 - a5) / 100.0 * fpool
                if u_cont is None:
                    u_cont = obs
                # only REAL 5h spend in this interval advances the estimate
                # (consumption is intermittent — never smear a rate over
                # every row, which overshoots the observed total). The KNOWN
                # pool ratio converts $ -> target-window usage % (exact and
                # causal — no empirical spend/rise ratio that a 5h window
                # reset can bias).
                if d_usd > 0:
                    u_cont += d_usd * 100.0 / tpool
                # band clamp (ROUND semantics): u_cont stays inside
                # (obs-0.5, obs+0.5). The lower bound rescues the estimate
                # when the coarse observation stepped up (the API saw a new
                # rounded integer, so usage must be within its band); the
                # upper bound keeps the line from claiming more consumption
                # than the observed rounded integer allows. Refined
                # remaining therefore always stays within raw 100-obs ± 0.5,
                # with the exact position placed by real 5h consumption.
                u_cont = min(max(u_cont, obs - 0.5 + disp_margin),
                             obs + 0.5 - disp_margin)
            else:
                u_cont = obs
            if ts < out_cutoff:
                continue      # only the requested range is surfaced
            ts_out.append(ts)
            # REMAINING = 100 - continuous usage (smooth line)
            v_out.append(round(max(0.0, min(100.0, 100 - u_cont)), 2))
        return ts_out, v_out
    except Exception as e:
        log(f"Refined remaining series failed: {e}")
        return [], []


def get_refined_remaining(api_id: str, target: str = "monthly") -> float | None:
    """Latest refined remaining% — thin wrapper over the causal series
    (last point). Platforms with `precise_windows` return their exact recorded
    remaining value instead."""
    try:
        ts, vs = get_refined_remaining_series(api_id, target=target, days=90)
        return vs[-1] if vs else None
    except Exception as e:
        log(f"Refined remaining failed: {e}")
        return None


def get_refined_daily_consumption(api_id: str, days: int = 30,
                                  target: str = "monthly") -> tuple:
    """Model coarse-window daily consumption with finer-window shape.

    OCGo windows quantize usage to whole percent steps; a 5h rolling window
    samples ~10min and therefore carries far finer consumption structure than
    weekly (1% steps) or monthly (same). This refines the TARGET window's
    daily totals by distributing its observed rise with the SHAPE of a finer
    window's positive deltas (relative weights).

    Correctness rules:
      1) reset edges (target-window usage DROPS) split the series into
         periods; each period is anchored independently, so a quota reset
         never lets pre-reset consumption contaminate the post-reset shape,
         and vice versa.
      2) per-period anchoring: the modeled sum inside a period equals that
         period's observed target rise → rounding the modeled daily values
         back to integers reproduces the coarse observation (self-consistent).
      Fallback: L1 5h shape (>=2 segments) -> L2 weekly shape -> L3 raw steps.

    Returns (dates[days], vals[days], source) source='5h'|'weekly'|'raw'.
    """
    from collections import defaultdict
    from datetime import datetime, timedelta
    try:
        col_map = {"5h": "h5_percent", "weekly": "weekly_percent", "monthly": "monthly_percent",
                   "total": "monthly_percent", "basic": "h5_percent",
                   "on_demand": "weekly_percent"}
        tcol = col_map.get(target, "monthly_percent")
        conn = _connect_package()
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            "SELECT timestamp, h5_percent, weekly_percent, monthly_percent "
            "FROM package_history WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", cutoff))
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        log(f"Refined consumption query failed: {e}")
        rows = []

    tidx = {"h5": 1, "weekly": 2, "monthly": 3,
            "total": 3, "basic": 1, "on_demand": 2}[target]

    def _periods(rows, tidx):
        """Split rows into target-window periods cut at usage DROP edges
        (quota resets). Returns list of row-slices."""
        per = []
        start = 0
        for i in range(1, len(rows)):
            a, b = rows[i-1][tidx], rows[i][tidx]
            if a is not None and b is not None and b < a:
                per.append(rows[start:i])
                start = i
        per.append(rows[start:])
        return per

    def _weight_and_count(col_idx, rows):
        w = defaultdict(float)
        n = 0
        for i in range(1, len(rows)):
            a, b = rows[i-1][col_idx], rows[i][col_idx]
            if a is None or b is None:
                continue
            d = b - a
            if d <= 0:
                continue
            n += 1
            w[rows[i][0][:10]] += d
        return w, n

    def _rise(col_idx, rows):
        t = 0.0
        for i in range(1, len(rows)):
            a, b = rows[i-1][col_idx], rows[i][col_idx]
            if a is not None and b is not None and b > a:
                t += b - a
        return t

    # pick the shape source once for the whole series
    w5, n5 = _weight_and_count(1, rows)
    ww, nw = _weight_and_count(2, rows)
    if n5 >= 2:
        source, s_idx = "5h", 1
    elif nw >= 2:
        source, s_idx = "weekly", 2
    else:
        source, s_idx = "raw", None

    daily = defaultdict(float)
    if source == "raw":
        for i in range(1, len(rows)):
            a, b = rows[i-1][3], rows[i][3]
            if a is not None and b is not None and b > a:
                daily[rows[i][0][:10]] += b - a
    else:
        # per-period anchoring: each reset-bounded period anchors independently
        for period in _periods(rows, tidx):
            w, n = _weight_and_count(s_idx, period)
            rise = _rise(tidx, period)
            tot = sum(w.values())
            if rise > 0 and tot > 0:
                for k, v in w.items():
                    daily[k] += v / tot * rise

    dates = []
    vals = []
    d0 = datetime.now() - timedelta(days=days - 1)
    for i in range(days):
        day = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
        dates.append(day[5:10])
        vals.append(round(daily.get(day, 0.0), 2))
    return dates, vals, source


def get_refined_hourly_distribution(api_id: str, days: int = 7) -> tuple:
    """Hourly consumption distribution refined by the finest window's shape.

    Bins positive deltas (consumption segments) of the 5h window by hour of
    day; falls back to weekly deltas when 5h is sparse. No anchoring needed —
    this is a shape distribution, expressed in the source window's percent
    units. Returns (labels[24], vals[24], source)."""
    from collections import defaultdict
    from datetime import datetime, timedelta
    try:
        conn = _connect_package()
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            "SELECT timestamp, h5_percent, weekly_percent "
            "FROM package_history WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", cutoff))
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        log(f"Refined hourly query failed: {e}")
        rows = []

    def _hour_weights(rows, col_idx, pool_usd):
        """Hour-of-day consumption (percent of the source pool), time-prorated
        across hour boundaries: a segment (t0->t1, d%) is split by the minutes
        it occupies in each hour, so the distribution is continuous
        (fractional), never integer buckets."""
        h = defaultdict(float)
        n = 0
        for i in range(1, len(rows)):
            a, b = rows[i-1][col_idx], rows[i][col_idx]
            if a is None or b is None:
                continue
            d = b - a
            if d <= 0:
                continue
            n += 1
            d_usd = d / 100.0 * pool_usd
            try:
                t0 = datetime.strptime(rows[i-1][0], "%Y-%m-%d %H:%M:%S")
                t1 = datetime.strptime(rows[i][0], "%Y-%m-%d %H:%M:%S")
            except Exception:
                h[int(rows[i][0][11:13])] += d_usd
                continue
            span = (t1 - t0).total_seconds()
            if span <= 0:
                h[int(t1.hour)] += d_usd
                continue
            cur = t0
            while cur < t1:
                nxt = min(t1, (cur.replace(minute=0, second=0, microsecond=0)
                               + timedelta(hours=1)))
                frac = (nxt - cur).total_seconds() / span
                h[cur.hour] += d_usd * frac
                cur = nxt
        return h, n

    h5, n5 = _hour_weights(rows, 1, 12.0)
    hw, nw = _hour_weights(rows, 2, 30.0)
    if n5 >= 2:
        h, source = h5, "5h"
    elif nw >= 2:
        h, source = hw, "weekly"
    else:
        h, source = {}, "raw"
    labels = [f"{x:02d}:00" for x in range(24)]
    vals = [round(h.get(x, 0.0), 2) for x in range(24)]
    return labels, vals, source


def _pick_package_column(conn: sqlite3.Connection, api_id: str, cutoff: str,
                         platform: str = "", preferred_window: str | None = None) -> tuple[str, str]:
    """Choose the first window key/column that has recorded history rows."""
    candidates = []
    if preferred_window:
        candidates.append(preferred_window)
    meta = get_platform(platform) if platform else None
    if meta:
        primary = meta.primary_window()
        if primary and primary not in candidates:
            candidates.append(primary)
    for win in PRIMARY_WINDOW_ORDER:
        if win not in candidates:
            candidates.append(win)

    for win in candidates:
        col = BILLING_COL_MAP_REF(win)
        try:
            row = conn.execute(
                f"SELECT 1 FROM package_history WHERE api_id=? AND timestamp>=? AND {col} IS NOT NULL LIMIT 1",
                (api_id or "", cutoff),
            ).fetchone()
            if row:
                return win, col
        except sqlite3.OperationalError:
            continue
    fallback = candidates[0] if candidates else "monthly"
    return fallback, BILLING_COL_MAP_REF(fallback)


def get_today_spend(api_id: str, mode: str = "payg", billing_period: str | None = None,
                    platform: str = "") -> float:
    """Single-day consumption for today, in preferred currency (`total`) or percent-points."""
    try:
        cutoff = datetime.now().strftime("%Y-%m-%d 00:00:00")
        if mode == "package":
            conn = _connect_package()
            _win, col = _pick_package_column(conn, api_id, cutoff, platform=platform,
                                             preferred_window=billing_period)
            cur = conn.execute(
                f"SELECT timestamp, {col} FROM package_history "
                f"WHERE api_id=? AND timestamp >= ? AND {col} IS NOT NULL ORDER BY timestamp ASC",
                (api_id or "", cutoff))
            rows = cur.fetchall()
            conn.close()
            spend = 0.0
            for i in range(1, len(rows)):
                rise = (rows[i][1] or 0) - (rows[i - 1][1] or 0)
                if rise > 0:
                    spend += rise
        else:
            conn = _connect()
            cur = conn.execute(
                "SELECT currency, total FROM balance_history "
                "WHERE api_id=? AND timestamp >= ? ORDER BY timestamp ASC",
                (api_id or "", cutoff))
            rows = cur.fetchall()
            conn.close()
            if not rows:
                return 0.0
            # Filter to preferred currency (CNY if present, else first seen).
            currencies = {r[0] for r in rows}
            target_cur = "CNY" if "CNY" in currencies else rows[0][0]
            series = [r[1] for r in rows if r[0] == target_cur]
            spend = 0.0
            for i in range(1, len(series)):
                drop = series[i - 1] - series[i]
                if drop > 0:
                    spend += drop
        return round(spend, 2)
    except Exception as e:
        log(f"Failed to compute today spend: {e}")
        return 0.0


# ─── Widget payload queries (the dsmon2-widget contract, INTERFACES §1) ───

def get_balance_series(api_id: str, days: int) -> list:
    """Ascending (timestamp, total) pairs within `days`, for the widget curve."""
    try:
        conn = _connect()
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        cur = conn.execute(
            "SELECT timestamp, currency, total FROM balance_history "
            "WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", cutoff),
        )
        rows = cur.fetchall()
        conn.close()
        if not rows:
            return []
        currencies = {r[1] for r in rows}
        target_cur = "CNY" if "CNY" in currencies else rows[0][1]
        return [(r[0], r[2]) for r in rows if r[1] == target_cur]
    except Exception as e:
        log(f"Failed to read balance series: {e}")
        return []


def get_package_daily_usage(api_id: str, days: int = 36, platform: str = "",
                            preferred_window: str | None = None) -> list:
    """Per-day consumption aggregated by positive reading deltas (matches Rust `daily_usage`)."""
    try:
        conn = _connect_package()
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
        _win, col = _pick_package_column(
            conn, api_id, cutoff, platform=platform, preferred_window=preferred_window
        )
        cur = conn.execute(
            f"SELECT timestamp, {col} FROM package_history "
            f"WHERE api_id=? AND timestamp>=? AND {col} IS NOT NULL "
            "ORDER BY timestamp ASC",
            (api_id or "", cutoff),
        )
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        log(f"Failed to read package daily usage: {e}")
        return []

    day_totals: dict[str, float] = {}
    previous = None
    for ts, used in rows:
        if not ts or used is None:
            continue
        day = ts[:10]
        if previous is not None:
            rise = float(used) - float(previous)
            if rise > 0.0:
                day_totals[day] = day_totals.get(day, 0.0) + rise
        previous = float(used)

    return [(day, round(total, 2)) for day, total in sorted(day_totals.items()) if total > 0.0]


def _date_in_month(year: int, month: int, day: int) -> date:
    if month == 12:
        next_first = date(year + 1, 1, 1)
    else:
        next_first = date(year, month + 1, 1)
    last_day = (next_first - timedelta(days=1)).day
    return date(year, month, min(day, last_day))


def _cycle_start(today: date, billing_day: int) -> date:
    bd = max(1, min(31, int(billing_day or 1)))
    candidate = _date_in_month(today.year, today.month, bd)
    if candidate <= today:
        return candidate
    if today.month == 1:
        return _date_in_month(today.year - 1, 12, bd)
    return _date_in_month(today.year, today.month - 1, bd)


def _next_cycle_start(start: date, billing_day: int) -> date:
    bd = max(1, min(31, int(billing_day or 1)))
    if start.month == 12:
        return _date_in_month(start.year + 1, 1, bd)
    return _date_in_month(start.year, start.month + 1, bd)


def resolve_billing_day(api_cfg: dict | None, package_data: dict | None,
                        today: date | None = None) -> int:
    """Resolve account billing day: explicit 1..31 -> monthly/total reset -> 1."""
    if today is None:
        today = date.today()
    raw = (api_cfg or {}).get("billing_day")
    if raw not in (None, ""):
        try:
            return max(1, min(31, int(raw)))
        except (TypeError, ValueError):
            pass
    pkg = package_data or {}
    for key in ("monthly", "total", "monthly_code"):
        win = pkg.get(key)
        if isinstance(win, dict):
            sec = int(win.get("reset_in_sec") or 0)
            if sec > 0:
                return (today + timedelta(seconds=sec)).day
    return 1


def get_package_cycle_usages(api_id: str, platform: str = "", billing_day: int = 1,
                             days: int = 180, today: date | None = None) -> dict:
    """Split package usage history into billing cycles with zero-filled idle days."""
    if today is None:
        today = date.today()
    bd = max(1, min(31, int(billing_day or 1)))
    cutoff = (datetime.combine(today, datetime.min.time()) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    unit = "percent"
    win_name = "monthly"
    rows = []

    try:
        conn = _connect_package()
        win_name, col = _pick_package_column(conn, api_id, cutoff, platform=platform)
        use_primary = False
        try:
            has_primary = conn.execute(
                "SELECT 1 FROM package_history WHERE api_id=? AND timestamp>=? AND primary_used IS NOT NULL LIMIT 1",
                (api_id or "", cutoff),
            ).fetchone()
            use_primary = bool(has_primary)
        except sqlite3.OperationalError:
            use_primary = False

        if use_primary:
            cur = conn.execute(
                "SELECT timestamp, primary_used FROM package_history "
                "WHERE api_id=? AND timestamp>=? AND primary_used IS NOT NULL ORDER BY timestamp ASC",
                (api_id or "", cutoff),
            )
            rows = cur.fetchall()
            if platform in ("command_code", "command_code_goat", "opencode_go"):
                unit = "usd"
            else:
                unit = "credits"
        else:
            cur = conn.execute(
                f"SELECT timestamp, {col} FROM package_history "
                f"WHERE api_id=? AND timestamp>=? AND {col} IS NOT NULL ORDER BY timestamp ASC",
                (api_id or "", cutoff),
            )
            rows = cur.fetchall()
            unit = "percent"
        conn.close()
    except Exception as e:
        log(f"Failed to read package cycle usages: {e}")
        return {"window": win_name, "unit": unit, "cycles": []}

    if len(rows) < 2:
        return {"window": win_name, "unit": unit, "cycles": []}

    daily_map: dict[date, float] = {}
    seen_cycles: set[date] = set()
    previous = None
    for ts, val in rows:
        if not ts or val is None:
            continue
        try:
            d = date.fromisoformat(ts[:10])
        except ValueError:
            continue
        fval = float(val)
        if previous is not None:
            rise = fval - previous
            if rise > 0.0:
                daily_map[d] = daily_map.get(d, 0.0) + rise
        previous = fval
        if d <= today:
            seen_cycles.add(_cycle_start(d, bd))

    if not seen_cycles:
        return {"window": win_name, "unit": unit, "cycles": []}

    current_start = _cycle_start(today, bd)
    cursor = min(seen_cycles)
    cycles = []
    steps = 0
    while cursor <= current_start and steps < 24:
        steps += 1
        if cursor in seen_cycles or cursor == current_start:
            end = _next_cycle_start(cursor, bd) - timedelta(days=1)
            visible_end = min(end, today)
            if visible_end >= cursor:
                days_out = []
                total = 0.0
                day = cursor
                while day <= visible_end:
                    used = daily_map.get(day, 0.0)
                    total += used
                    days_out.append({"date": day.isoformat(), "used": round(used, 2)})
                    day += timedelta(days=1)
                cycles.append({
                    "start": cursor.isoformat(),
                    "end": end.isoformat(),
                    "total": round(total, 2),
                    "days": days_out,
                })
        nxt = _next_cycle_start(cursor, bd)
        if nxt <= cursor:
            break
        cursor = nxt

    return {"window": win_name, "unit": unit, "cycles": cycles}


def get_today_total_spend(api_id: str) -> tuple | None:
    """Today's consumption from the `total` column: the day's positive drops
    added up. Returns (currency, amount) or None when there is nothing to
    compare — the reading the 2.x build reports as `today_spend`."""
    try:
        conn = _connect()
        midnight = datetime.now().strftime("%Y-%m-%d 00:00:00")
        cur = conn.execute(
            "SELECT currency, total FROM balance_history "
            "WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", midnight),
        )
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        log(f"Failed to compute today's total spend: {e}")
        return None

    if len(rows) < 2 or rows[0][0] != rows[-1][0]:
        return None
    spend = 0.0
    for i in range(1, len(rows)):
        drop = rows[i - 1][1] - rows[i][1]
        if drop > 0:
            spend += drop
    if spend <= 0:
        return None
    return rows[-1][0], round(spend, 2)


def get_month_spend(api_id: str) -> tuple | None:
    """This calendar month's consumption from the `total` column.

    Same rule as `get_today_total_spend` (positive drops added up, no negative
    bucket), over the month-to-date window. Returns (currency, amount) or None
    when the month has no comparable readings yet.
    """
    try:
        conn = _connect()
        first = datetime.now().strftime("%Y-%m-01 00:00:00")
        cur = conn.execute(
            "SELECT currency, total FROM balance_history "
            "WHERE api_id=? AND timestamp>=? ORDER BY timestamp ASC",
            (api_id or "", first),
        )
        rows = cur.fetchall()
        conn.close()
    except Exception as e:
        log(f"Failed to compute this month's spend: {e}")
        return None

    if len(rows) < 2 or rows[0][0] != rows[-1][0]:
        return None
    spend = 0.0
    for i in range(1, len(rows)):
        drop = rows[i - 1][1] - rows[i][1]
        if drop > 0:
            spend += drop
    return rows[-1][0], round(spend, 2)


def get_history_page(limit: int = 100, offset: int = 0, api_id: str | None = None):
    """Return one page of balance records, newest first. Filter by api_id if given."""
    try:
        conn = _connect()
        if api_id:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id "
                "FROM balance_history WHERE api_id=? "
                "ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (api_id, limit, offset),
            )
        else:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id "
                "FROM balance_history "
                "ORDER BY timestamp DESC LIMIT ? OFFSET ?",
                (limit, offset),
            )
        rows = [
            {"timestamp": r[0], "currency": r[1], "total": r[2],
             "topped": r[3], "granted": r[4], "service_status": r[5], "api_id": r[6] if len(r) > 6 else ""}
            for r in cur.fetchall()
        ]
        conn.close()
        return rows
    except Exception as e:
        log(f"Failed to read history page: {e}")
        return []


def get_history_by_date(date_str: str, api_id: str | None = None):
    """Return all balance records for a specific date (YYYY-MM-DD). Filter by api_id if given."""
    try:
        conn = _connect()
        if api_id:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id "
                "FROM balance_history WHERE timestamp LIKE ? AND api_id=? ORDER BY timestamp ASC",
                (f"{date_str}%", api_id),
            )
        else:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id "
                "FROM balance_history WHERE timestamp LIKE ? ORDER BY timestamp ASC",
                (f"{date_str}%",),
            )
        rows = [
            {"timestamp": r[0], "currency": r[1], "total": r[2],
             "topped": r[3], "granted": r[4], "service_status": r[5], "api_id": r[6] if len(r) > 6 else ""}
            for r in cur.fetchall()
        ]
        conn.close()
        return rows
    except Exception as e:
        log(f"Failed to read history by date: {e}")
        return []


def _resolve_export_path(path: str) -> str:
    """Expand `~` and environment variables before opening an export path.

    Which variable syntax is expanded follows the platform, because that is what
    `os.path.expandvars` provides: `%VAR%` on Windows (so a pasted
    `%USERPROFILE%\\balance.csv` works there) and `$VAR` elsewhere. Previously the
    literal string was opened as-is, which created a directory actually named
    "%USERPROFILE%" on Windows — the Rust builds fixed the same thing.
    """
    return os.path.expandvars(os.path.expanduser(path or ""))


def export_all_csv(path: str, api_id: str | None = None) -> int:
    """Export balance records to CSV. Filter by api_id if given."""
    try:
        conn = _connect()
        if api_id:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id FROM balance_history WHERE api_id=? ORDER BY timestamp ASC", (api_id,))
        else:
            cur = conn.execute(
                "SELECT timestamp, currency, total, topped, granted, service_status, api_id FROM balance_history ORDER BY timestamp ASC"
            )
        count = 0
        with open(_resolve_export_path(path), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["timestamp", "currency", "total", "topped", "granted", "service_status", "api_id"])
            for r in cur:
                w.writerow(r)
                count += 1
        conn.close()
        return count
    except Exception as e:
        log(f"Failed to export CSV: {e}")
        return 0


def export_package_csv(path: str, api_id: str | None = None) -> int:
    """Export package quota records to CSV. Filter by api_id if given."""
    try:
        conn = _connect_package()
        if api_id:
            cur = conn.execute(
                "SELECT timestamp, h5_percent, h5_reset, weekly_percent, weekly_reset, monthly_percent, monthly_reset, service_status FROM package_history WHERE api_id=? ORDER BY timestamp ASC", (api_id,))
        else:
            cur = conn.execute(
                "SELECT timestamp, h5_percent, h5_reset, weekly_percent, weekly_reset, monthly_percent, monthly_reset, service_status FROM package_history ORDER BY timestamp ASC"
            )
        count = 0
        with open(_resolve_export_path(path), "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["timestamp", "h5_used%", "h5_reset_sec", "weekly_used%", "weekly_reset_sec",
                        "monthly_used%", "monthly_reset_sec", "service_status"])
            for r in cur:
                w.writerow(r)
                count += 1
        conn.close()
        return count
    except Exception as e:
        log(f"Failed to export package CSV: {e}")
        return 0


def get_consumption_rate(days=7, api_id: str | None = None, billing_period: str | None = None):
    """Busy-hour weighted hourly consumption rate. Filter by api_id if given.
    Pass billing_period ("5h"/"weekly"/"monthly") for package-mode quota rate."""
    result = _get_consumption_rate_for_days(days, _interval_min=None, api_id=api_id, billing_period=billing_period)
    if result or days != 7:
        return result
    retention_days = load_config().get("retention_days", 180)
    fallback_days = max(days, retention_days)
    if fallback_days <= days:
        return result
    return _get_consumption_rate_for_days(fallback_days, _interval_min=None, api_id=api_id, billing_period=billing_period)


def _get_consumption_rate_for_days(days=7, _interval_min=None, api_id: str | None = None, billing_period: str | None = None):
    """Busy-hour slicing: split on top-ups, long idle gaps, and long flat periods.
    Only "busy" intervals contribute to the weighted hourly rate. Filter by api_id if given.
    The rate and the remaining-quota base both come from `total` (total_balance =
    topped_up + granted), so the granted (赠送) balance participates in the
    statistics; `topped` alone would ignore consumption drawn from it.
    If billing_period is set, read package_history usage%% instead (negated so that
    usage rises count as consumption and quota resets act as top-ups)."""
    try:
        if billing_period:
            col = BILLING_COL_MAP_REF(billing_period)
            conn = _connect_package()
            cur = conn.execute(
                f"SELECT timestamp, '{col}', {col} FROM package_history WHERE timestamp >= datetime('now', ?) AND api_id=? AND {col} IS NOT NULL ORDER BY timestamp ASC",
                (f"-{days} days", api_id or ""),
            )
            raw_rows = cur.fetchall()
            conn.close()
            if len(raw_rows) < 2:
                return None
            # convert usage%% to remaining%% (consumption = remaining dropping)
            # NOTE: percent values are integer-quantized (1%% steps), so busy-interval
            # slicing amplifies quantization noise into huge %/h rates. Use a robust
            # reset-safe estimate instead: sum of positive drops / total calendar hours.
            parsed = [(datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S"), r[1], 100.0 - (r[2] or 0)) for r in raw_rows]
            currency = "%"

            total_drop = 0.0
            for i in range(1, len(parsed)):
                d = parsed[i - 1][2] - parsed[i][2]
                if d > 0:
                    total_drop += d
            hours_total = (parsed[-1][0] - parsed[0][0]).total_seconds() / 3600
            if hours_total <= 0 or total_drop <= 0:
                return None
            avg_hourly = total_drop / hours_total
            latest_remaining = parsed[-1][2]
            busy_hours = max(0.0, latest_remaining) / avg_hourly
            return avg_hourly, busy_hours, currency

        conn = _connect()
        # Read `total` (total_balance = topped_up + granted), NOT `topped`.
        # Consumption can be drawn from the granted (赠送) bucket, so a
        # topped-only series stays flat — or negative — while the real usable
        # balance drops: the rate then reads 0 and the estimate base
        # (parsed[-1][2]) renders a meaningless negative "预计可用". Granted
        # arrivals are increases and get sliced as top-ups, same as a recharge.
        if api_id:
            cur = conn.execute(
                "SELECT timestamp, currency, total FROM balance_history WHERE timestamp >= datetime('now', ?) AND api_id=? ORDER BY timestamp ASC",
                (f"-{days} days", api_id),
            )
        else:
            cur = conn.execute(
                "SELECT timestamp, currency, total FROM balance_history WHERE timestamp >= datetime('now', ?) ORDER BY timestamp ASC",
                (f"-{days} days",),
            )
        rows = cur.fetchall()
        conn.close()
        if len(rows) < 2:
            return None

        currencies = {r[1] for r in rows}
        target_cur = "CNY" if "CNY" in currencies else rows[0][1]
        filtered = [r for r in rows if r[1] == target_cur]
        if len(filtered) < 2:
            return None
        parsed = [(datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S"), r[1], r[2]) for r in filtered]
        currency = target_cur
        if _interval_min is None:
            _interval_min = int(load_config().get("interval_minutes", 10))
        m_sec = max(30, 2 * _interval_min) * 60

        # Minimum length for a rate sample. Intervals shorter than half the
        # poll interval (never under a minute) come from extra or manual
        # checks, not from a real measurement span: extrapolating a small
        # balance delta over seconds yields an absurd hourly rate, and when
        # such an interval is the only one carrying a drop it owns the whole
        # weighted average. The previous floor was 0.01 h (36 s), which let a
        # single 46-second interval with a 0.08 drop report 6.26/h by itself.
        min_sample_h = max(60.0, 0.5 * _interval_min * 60) / 3600.0

        intervals = _slice_busy_intervals(parsed, m_sec)

        total_weight = 0.0
        weighted_sum = 0.0
        for sv, st, ev, et in intervals:
            if ev >= sv:
                continue
            delta_h = (et - st).total_seconds() / 3600
            if delta_h < min_sample_h:
                continue
            hourly_rate = (sv - ev) / delta_h
            weighted_sum += hourly_rate * delta_h
            total_weight += delta_h

        if total_weight == 0:
            return None
        avg_hourly = weighted_sum / total_weight
        if avg_hourly <= 0:
            return None
        # Clamp the remaining-quota base at 0: a non-positive balance (account
        # in arrears, e.g. total -0.23 before a grant arrives) would otherwise
        # yield a negative "预计可用" — meaningless as an hours-remaining figure.
        # Same convention as the package path above.
        busy_hours = max(0.0, parsed[-1][2]) / avg_hourly
        return avg_hourly, busy_hours, currency
    except Exception as e:
        log(f"Failed to compute consumption rate: {e}")
        return None


def _slice_busy_intervals(parsed, m_sec):
    """Pure function: split parsed [(ts,curr,val)] into busy intervals."""
    intervals = []
    seg_start_val = parsed[0][2]
    seg_start_ts = parsed[0][0]
    prev_val = seg_start_val
    prev_ts = seg_start_ts
    eq_start_idx = None

    def _flush_eq_as_interval(end_idx):
        """If the equal run ending at end_idx is long, flush segment before it."""
        nonlocal seg_start_val, seg_start_ts
        eq_dur = (parsed[end_idx][0] - parsed[eq_start_idx][0]).total_seconds()
        if eq_dur > m_sec and parsed[eq_start_idx][0] > seg_start_ts:
            intervals.append((seg_start_val, seg_start_ts,
                              parsed[eq_start_idx][2], parsed[eq_start_idx][0]))
            return True
        return False

    for i in range(1, len(parsed)):
        curr_ts, _, curr_val = parsed[i]
        gap_sec = (curr_ts - prev_ts).total_seconds()

        if curr_val > prev_val:  # Rule 1: top-up
            if eq_start_idx is not None:
                if _flush_eq_as_interval(i - 1):
                    seg_start_val = curr_val
                    seg_start_ts = curr_ts
                    prev_val = curr_val
                    prev_ts = curr_ts
                    eq_start_idx = None
                    continue
                eq_start_idx = None
            if prev_ts > seg_start_ts:
                intervals.append((seg_start_val, seg_start_ts, prev_val, prev_ts))
            seg_start_val = curr_val
            seg_start_ts = curr_ts

        elif curr_val < prev_val:  # consumption drop
            if gap_sec > m_sec:  # Rule 2: long idle gap
                if eq_start_idx is not None:
                    if _flush_eq_as_interval(i - 1):
                        seg_start_val = prev_val
                        seg_start_ts = prev_ts
                    eq_start_idx = None
                if prev_ts > seg_start_ts:
                    intervals.append((seg_start_val, seg_start_ts, prev_val, prev_ts))
                seg_start_val = curr_val
                seg_start_ts = curr_ts
            else:  # normal consumption, may follow short equal run
                if eq_start_idx is not None:
                    eq_dur = (prev_ts - parsed[eq_start_idx][0]).total_seconds()
                    if eq_dur > m_sec:  # Rule 3: long flat discard
                        if parsed[eq_start_idx][0] > seg_start_ts:
                            intervals.append((seg_start_val, seg_start_ts,
                                              parsed[eq_start_idx][2], parsed[eq_start_idx][0]))
                        seg_start_val = curr_val
                        seg_start_ts = curr_ts
                        prev_val = curr_val
                        prev_ts = curr_ts
                        eq_start_idx = None
                        continue
                    eq_start_idx = None
        else:  # curr_val == prev_val — Rule 3: track equal run
            if eq_start_idx is None:
                eq_start_idx = i - 1

        prev_val = curr_val
        prev_ts = curr_ts

    if eq_start_idx is not None:
        eq_dur = (parsed[-1][0] - parsed[eq_start_idx][0]).total_seconds()
        if eq_dur > m_sec:
            if parsed[eq_start_idx][0] > seg_start_ts:
                intervals.append((seg_start_val, seg_start_ts,
                                  parsed[eq_start_idx][2], parsed[eq_start_idx][0]))
            seg_start_ts = parsed[-1][0]

    if parsed[-1][0] > seg_start_ts:
        intervals.append((seg_start_val, seg_start_ts, prev_val, parsed[-1][0]))
    return intervals


def _connect_package():
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_FILE))
    conn.execute("PRAGMA journal_mode=WAL")
    ver = conn.execute("PRAGMA user_version").fetchone()[0]
    if ver < SCHEMA_VERSION:
        _ensure_balance_schema(conn)
        _ensure_package_schema(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    return conn


def save_package_record(
    api_id: str,
    h5_percent: float | None,
    h5_reset: int | None,
    weekly_percent: float | None,
    weekly_reset: int | None,
    monthly_percent: float | None,
    monthly_reset: int | None,
    service_status: str | None = None,
    monthly_code_percent: float | None = None,
    monthly_code_reset: int | None = None,
    primary_used: float | None = None,
    primary_cap: float | None = None,
    timestamp: str | None = None,
) -> bool:
    """Insert one package record, skipping duplicates within the 120 s window."""
    try:
        conn = _connect_package()
        ts = timestamp or datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if _is_duplicate_reading(conn, "package_history", "api_id=?", (api_id,), ts):
            conn.close()
            return False
        conn.execute(
            "INSERT INTO package_history ("
            "api_id, timestamp, h5_percent, h5_reset, weekly_percent, weekly_reset, "
            "monthly_percent, monthly_reset, monthly_code_percent, monthly_code_reset, "
            "primary_used, primary_cap, service_status"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                api_id,
                ts,
                h5_percent,
                h5_reset,
                weekly_percent,
                weekly_reset,
                monthly_percent,
                monthly_reset,
                monthly_code_percent,
                monthly_code_reset,
                primary_used,
                primary_cap,
                service_status,
            ),
        )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        log(f"Failed to save package record: {e}")
        return False

def get_package_history_page(limit: int = 100, offset: int = 0, api_id: str | None = None):
    try:
        conn = _connect_package()
        if api_id:
            cur = conn.execute("SELECT timestamp, h5_percent, h5_reset, weekly_percent, weekly_reset, monthly_percent, monthly_reset, service_status FROM package_history WHERE api_id=? ORDER BY timestamp DESC LIMIT ? OFFSET ?", (api_id, limit, offset))
        else:
            cur = conn.execute("SELECT timestamp, h5_percent, h5_reset, weekly_percent, weekly_reset, monthly_percent, monthly_reset, service_status FROM package_history ORDER BY timestamp DESC LIMIT ? OFFSET ?", (limit, offset))
        rows = [{"timestamp": r[0], "h5_percent": r[1], "h5_reset": r[2], "weekly_percent": r[3], "weekly_reset": r[4], "monthly_percent": r[5], "monthly_reset": r[6], "service_status": r[7] if len(r) > 7 else None} for r in cur.fetchall()]
        conn.close()
        return rows
    except Exception as e:
        log(f"Failed to read package history: {e}")
        return []

def prune_old_data(retention_days: int):
    """Delete balance records and log entries older than retention_days.
    Called once on startup."""
    try:
        conn = _connect()
        conn.execute(
            "DELETE FROM balance_history "
            "WHERE timestamp < datetime('now', ?)",
            (f"-{retention_days} days",),
        )
        conn.commit()
        conn.close()
        log(f"Pruned balance history older than {retention_days} days")
    except Exception as e:
        log(f"Failed to prune balance history: {e}")

    try:
        conn = _connect_package()
        conn.execute("DELETE FROM package_history WHERE timestamp < datetime('now', ?)", (f"-{retention_days} days",))
        conn.commit()
        conn.close()
        log(f"Pruned package history older than {retention_days} days")
    except Exception as e:
        log(f"Failed to prune package history: {e}")

    if not LOG_FILE.exists():
        return
    cutoff = datetime.now().timestamp() - retention_days * 86400
    lines = LOG_FILE.read_text(encoding="utf-8").splitlines()
    kept = []
    for line in lines:
        try:
            ts_str = line[1:20]
            ts = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S").timestamp()
            if ts >= cutoff:
                kept.append(line)
        except (ValueError, IndexError):
            kept.append(line)
    LOG_FILE.write_text("\n".join(kept) + "\n", encoding="utf-8")
    log(f"Pruned log entries older than {retention_days} days")
