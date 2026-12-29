"""
Application state - holds balances, config, timer, and helper methods.
"""
import os
import sys
import threading
from datetime import datetime

from src.core.config import load_config, T, log, APP_ID


class AppState:
    def __init__(self):
        self.config = load_config()
        self.icon = None
        self.balances = {}
        self.last_check = None
        self.error = None
        self.service_status = None
        self._timer = None
        self.running = True
        self._lock = threading.Lock()
        self._settings_open = False
        self._settings_window = None
        self._history_open = False
        self._history_window = None
        self._main_window = None
        self._tk_root = None
        self._alert_suppressed = False
        self._api_was_operational = True
        self.demo_mode = False
        self.package_data = None  # latest package quota for preferred API
        self._alert_suppressed_pkg = False
        self._check_generation = 0  # incremented on API switch to discard stale results
        self._api_cache = {}  # {api_id: {"balances": {...}, "package_data": {...}, "service_status": {...}, "error": str}}
        self._poll_cb = None  # auto-poll entry callback, registered by the tray app
        self.checking = False  # a poll in flight (the widget payload's field)
        # Per-account alert state (Rust v2.4 semantics): a line already
        # reported stays reported until the reading comes back above it; a
        # budget is reported once per calendar month; a failure episode is
        # announced once, not on every retry.
        self._account_alert_suppressed = set()
        self._budget_alerted = {}
        self._failure_alerted = set()
        # api_id -> (retry_at, consecutive failures). A failing account is
        # asked less often; a manual refresh clears the gates.
        self._backoff = {}
        self.snapshot_revision = 0

    def bump_revision(self) -> int:
        with self._lock:
            self.snapshot_revision += 1
            return self.snapshot_revision

    @property
    def lang(self):
        return self.config.get("language", "zh")

    def get_preferred_balance(self):
        for c, b in self.balances.items():
            return {**b, "currency": c}
        return None

    def balance_tooltip(self):
        """Every account's own reading, one line each.

        Two keys of one provider used to read the same here; naming the account
        is what tells them apart (Rust v2.4's tray tooltip). The preferred
        package line keeps the old refinement, and when nothing has been read
        yet the original single-account wording is still what shows.
        """
        lines = []
        with self._lock:
            cache = {aid: dict(entry) for aid, entry in self._api_cache.items()}
            preferred_id = self.config.get("preferred_api_id", "")
        for api in self.config.get("apis") or []:
            aid = api.get("id") or ""
            entry = cache.get(aid) or {}
            name = api.get("name") or api.get("platform") or aid
            if api.get("mode", "payg") == "package":
                pkg = entry.get("package_data") or {}
                mp = pkg.get("total") or pkg.get("monthly") or pkg.get("weekly") or pkg.get("5h") or pkg.get("rolling")
                if not mp:
                    continue
                rm = mp.get("percent_remaining", 100 - mp.get("usage_percent", 0))
                if aid == preferred_id:
                    bp = api.get("billing_period") or "monthly"
                    if bp in ("weekly", "monthly", "total"):
                        try:
                            from src.core.storage import get_refined_remaining
                            r = get_refined_remaining(aid, target=bp)
                            if r is not None:
                                rm = r
                        except Exception:
                            pass
                lines.append(f"{name}: {rm:.1f}%")
            else:
                balances = entry.get("balances") or {}
                code = "CNY" if "CNY" in balances else next(iter(balances), None)
                bal = balances.get(code) if code else None
                if bal:
                    lines.append(f"{name}: {bal['total_balance']:,.2f} {code}")
        if lines:
            return "\n".join(lines)

        # Nothing cached yet — keep the original single-account wording.
        with self._lock:
            pd = self.package_data
            if pd:
                mp = pd.get("total") or pd.get("monthly") or pd.get("weekly") or pd.get("5h") or pd.get("rolling")
                if mp:
                    rm = mp.get("percent_remaining", 100 - mp.get("usage_percent", 0))
                    pref_id = self.config.get("preferred_api_id", "")
                    api = next((a for a in (self.config.get("apis") or [])
                                if a.get("id") == pref_id), None)
                    bp = (api or {}).get("billing_period") or "monthly"
                    if bp in ("weekly", "monthly", "total"):
                        try:
                            from src.core.storage import get_refined_remaining
                            r = get_refined_remaining(pref_id, target=bp)
                            if r is not None:
                                rm = r
                        except Exception:
                            pass
                    return f"{T('total_balance', self.lang)} {rm:.1f}%"
            if self.error:
                return T("tooltip_error", self.lang, error=self.error)
            b = self.get_preferred_balance()
            if b:
                return T("tooltip_balance", self.lang,
                         total=f"{b['total_balance']:,.2f}",
                         code=b["currency"])
            return T("tooltip_checking", self.lang)

    def _preferred_api(self):
        pref_id = self.config.get("preferred_api_id", "")
        return next((a for a in (self.config.get("apis") or [])
                     if a.get("id") == pref_id), None)

    def _preferred_line(self, default_key: str) -> float:
        """The preferred account's own line, falling back to the global one.

        An account-level line is an override, so a preferred account that sets
        one no longer compares against the global threshold. Zero means the
        account has no line of its own and the existing setting applies.
        """
        api = self._preferred_api() or {}
        try:
            own = float(api.get("alert_threshold") or 0.0)
        except (TypeError, ValueError):
            own = 0.0
        if own > 0:
            return own
        return float(self.config.get(default_key, 0.0))

    def is_low_balance(self):
        with self._lock:
            # package mode: check remaining % using billing_period
            pd = self.package_data
            if pd:
                mp = pd.get("total") or pd.get("monthly") or pd.get("weekly") or pd.get("5h") or pd.get("rolling")
                if mp:
                    remaining_pct = mp.get("percent_remaining", 100 - mp.get("usage_percent", 0))
                    threshold = self._preferred_line("threshold_package_percent")
                    return remaining_pct < threshold
            # payg mode: check total balance
            b = self.get_preferred_balance()
            if b is None:
                return False
            t = self._preferred_line("threshold_yuan")
            return b["total_balance"] < t

    def should_alert(self):
        """Return True if a low-balance notification should fire this cycle."""
        with self._lock:
            mode = self.config.get("alert_mode", "always")
            if mode == "never":
                self._alert_suppressed = False
                return False
            # The preferred account's own switch turns its notifications off
            # without changing what the icon shows.
            preferred = self._preferred_api()
            if preferred is not None and not preferred.get("alert_enabled", True):
                self._alert_suppressed = False
                return False
            b = self.get_preferred_balance()
            if b is None:
                return False
            t = self._preferred_line("threshold_yuan")
            low = b["total_balance"] < t
            if not low:
                self._alert_suppressed = False
                return False
            if mode == "always":
                return True
            if self._alert_suppressed:
                return False
            self._alert_suppressed = True
            return True

    def quiet_now(self, now=None) -> bool:
        """Whether notifications are suppressed right now.

        The window is in clock hours and may cross midnight (23 → 7). The
        caller skips the whole judgement while this is true, so a pending
        reading is not consumed and the state is judged again after the
        window ends.
        """
        if not self.config.get("quiet_hours_enabled", False):
            return False
        from datetime import datetime
        try:
            start = int(self.config.get("quiet_hours_start", 23))
            end = int(self.config.get("quiet_hours_end", 7))
        except (TypeError, ValueError):
            return False
        if start == end:
            return False
        hour = (now or datetime.now()).hour
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def backoff_ready(self, api_id: str) -> bool:
        with self._lock:
            entry = self._backoff.get(api_id)
            return entry is None or datetime.now() >= entry[0]

    def record_fetch(self, api_id: str, ok: bool) -> int:
        """Records one fetch result; returns the consecutive failure count.

        A failing account is asked less often — the poll interval doubled per
        failure, capped at an hour — so one broken key does not keep hammering
        the provider on every cycle. A success clears the gate and the count.
        """
        from datetime import datetime, timedelta
        with self._lock:
            if ok:
                self._backoff.pop(api_id, None)
                self._failure_alerted.discard(api_id)
                return 0
            previous = self._backoff.get(api_id)
            failures = (previous[1] if previous else 0) + 1
            interval = max(1, int(self.config.get("interval_minutes", 10)))
            seconds = min(3600, interval * 60 * (2 ** min(failures - 1, 6)))
            self._backoff[api_id] = (datetime.now() + timedelta(seconds=seconds), failures)
            return failures

    def clear_backoff(self) -> None:
        """A manual refresh clears the gates so the user can force a try."""
        with self._lock:
            self._backoff.clear()

    def failure_alert_due(self, api_id: str, failures: int) -> bool:
        if failures < 3:
            return False
        with self._lock:
            if api_id in self._failure_alerted:
                return False
            self._failure_alerted.add(api_id)
            return True

    def account_alerts(self) -> list:
        """Messages for the per-account alert lines and the monthly budgets.

        The preferred account keeps the existing global-line judgement, so its
        own `alert_threshold` is not judged here; a `monthly_budget`, however,
        is per account and is judged for every payg account, the preferred one
        included. Returns `(title, message)` pairs, already translated.
        """
        from datetime import datetime
        from src.core.storage import get_month_spend

        apis = list(self.config.get("apis") or [])
        preferred_id = self.config.get("preferred_api_id", "")
        mode = self.config.get("alert_mode", "once")
        with self._lock:
            cache = {aid: dict(entry) for aid, entry in self._api_cache.items()}

        messages = []
        for api in apis:
            aid = api.get("id") or ""
            if not aid:
                continue
            if not api.get("alert_enabled", True):
                continue
            name = api.get("name") or api.get("platform") or aid
            data = cache.get(aid) or {}
            kind = api.get("mode", "payg")

            try:
                line = float(api.get("alert_threshold") or 0.0)
            except (TypeError, ValueError):
                line = 0.0
            # The preferred account's line is the global one, not its own
            # `alert_threshold`; the monthly budget below applies to it too.
            if aid != preferred_id and line > 0 and mode != "never":
                low = False
                title = body = ""
                if kind == "package":
                    pkg = data.get("package_data") or {}
                    mp = pkg.get("total") or pkg.get("monthly") or pkg.get("monthly_code") or pkg.get("weekly") or pkg.get("5h") or pkg.get("rolling")
                    if mp:
                        remaining = mp.get("percent_remaining", 100 - mp.get("usage_percent", 0))
                        if remaining < line:
                            low = True
                            title = T("quota_low_account_title", self.lang, name=name)
                            body = T("quota_low_account_msg", self.lang,
                                     remaining=f"{remaining:.1f}", threshold=f"{line:.1f}")
                else:
                    balances = data.get("balances") or {}
                    code = "CNY" if "CNY" in balances else next(iter(balances), None)
                    bal = balances.get(code) if code else None
                    if bal and bal["total_balance"] < line:
                        low = True
                        title = T("low_bal_account_title", self.lang, name=name)
                        body = T("low_bal_account_msg", self.lang,
                                 balance=f"{bal['total_balance']:,.2f} {code}",
                                 threshold=f"{line:,.2f} {code}")
                if low:
                    if mode == "always":
                        messages.append((title, body))
                    else:
                        with self._lock:
                            if aid not in self._account_alert_suppressed:
                                self._account_alert_suppressed.add(aid)
                                messages.append((title, body))
                else:
                    with self._lock:
                        self._account_alert_suppressed.discard(aid)

            try:
                budget = float(api.get("monthly_budget") or 0.0)
            except (TypeError, ValueError):
                budget = 0.0
            if budget > 0 and kind == "payg":
                spent = get_month_spend(aid)
                if spent and spent[1] >= budget:
                    month = datetime.now().strftime("%Y-%m")
                    with self._lock:
                        if self._budget_alerted.get(aid) != month:
                            self._budget_alerted[aid] = month
                            messages.append((
                                T("budget_alert_title", self.lang, name=name),
                                T("budget_alert_msg", self.lang,
                                  spent=f"{spent[1]:,.2f} {spent[0]}",
                                  budget=f"{budget:,.2f} {spent[0]}"),
                            ))
        return messages

    def is_daily_spend_fast(self):
        """True when today's consumption crosses the configured daily-spend line.
        Resets naturally at midnight (aggregation window = today)."""
        from src.core.storage import get_today_spend
        with self._lock:
            pref_id = self.config.get("preferred_api_id", "")
            apis = self.config.get("apis") or []
            api = next((a for a in apis if a.get("id") == pref_id), None)
            mode = (api or {}).get("mode", "payg")
            # billing_period is user-set at API creation — take it verbatim
            bp = (api or {}).get("billing_period")
            try:
                if mode == "package":
                    line = float(self.config.get("daily_spend_line_percent", 10))
                    spent = get_today_spend(pref_id, "package", bp)
                    fast = spent >= line > 0
                else:
                    line = float(self.config.get("daily_spend_line_yuan", 20))
                    spent = get_today_spend(pref_id, "payg")
                    fast = spent >= line > 0
            except Exception as e:
                log(f"daily-spend check failed: {e}")
                return False
            # one-shot alert state (same pattern as low-balance suppression)
            if getattr(self, "_spend_was_fast", False) != fast:
                self._spend_was_fast = fast
                self._spend_alert_fired = False
            return fast

    def should_spend_alert(self):
        """One-shot alert on entering the daily-spend-fast state."""
        if not self.config.get("daily_spend_alert_enabled", False):
            return False
        preferred = self._preferred_api()
        if preferred is not None and not preferred.get("alert_enabled", True):
            return False
        if not self.is_daily_spend_fast():
            return False
        with self._lock:
            if getattr(self, "_spend_alert_fired", False):
                return False
            self._spend_alert_fired = True
            return True

    def check_api_status_alert(self):
        """Return "degraded", "recovered", or None on first status change.
        Fires once per transition — only when the API operational flag flips."""
        with self._lock:
            st = self.service_status
            if st is None:
                return None
            now_ok = st.get("api_operational", True)
            was_ok = self._api_was_operational
            self._api_was_operational = now_ok
            if was_ok and not now_ok:
                return "degraded"
            if not was_ok and now_ok:
                return "recovered"
            return None

    @staticmethod
    def _deepseek_peak_phase(now=None):
        """Return "peak" or "valley" for DeepSeek peak/off-peak pricing.
        Beijing time (GMT+8) Mon–Fri 09:00–12:00 & 14:00–18:00 = peak;
        weekends and all other hours = valley (half price)."""
        from datetime import datetime, timezone, timedelta as _td
        tz = timezone(_td(hours=8))
        n = now or datetime.now(tz)
        if n.tzinfo is None:
            pass
        weekday = n.weekday()  # Mon=0 .. Sun=6
        if weekday >= 5:
            return "valley"
        hm = n.hour * 60 + n.minute
        if (9 * 60 <= hm < 12 * 60) or (14 * 60 <= hm < 18 * 60):
            return "peak"
        return "valley"

    def check_peak_valley_transition(self):
        """Return "peak", "valley", or None when the DeepSeek pricing phase flips."""
        with self._lock:
            phase = self._deepseek_peak_phase()
            prev = getattr(self, "_pv_phase", None)
            self._pv_phase = phase
            if prev is None or prev == phase:
                return None
            return phase

    def schedule_next_check(self, cb, interval_sec):
        with self._lock:
            if self._timer:
                self._timer.cancel()
            if not self.running:
                return
            self._timer = threading.Timer(interval_sec, cb)
            self._timer.daemon = True
            self._timer.start()

    def cancel_timer(self):
        with self._lock:
            if self._timer:
                self._timer.cancel()
                self._timer = None

    def restart_polling(self, interval_sec=None):
        """Cancel any armed wait and immediately re-arm the automatic poll.

        The automatic loop is a self-chaining timer: every cycle re-arms the
        next one at its end. Cancelling the timer outside a cycle (settings
        save) leaves the loop with no pending event — nothing fires until the
        user triggers a manual check — so cancellation and re-arming must stay
        together. interval_sec defaults to the configured interval_minutes."""
        with self._lock:
            if not self.running:
                return
            if self._timer:
                self._timer.cancel()
                self._timer = None
            cb = getattr(self, "_poll_cb", None)
            if cb is None:
                from src.tray_app import do_balance_check
                cb = lambda a=self: do_balance_check(a)
            if interval_sec is None:
                interval_sec = int(self.config.get("interval_minutes", 10)) * 60
            self._timer = threading.Timer(interval_sec, cb)
            self._timer.daemon = True
            self._timer.start()


_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_auto_start_state():
    if sys.platform == "darwin":
        plist_path = os.path.expanduser(f"~/Library/LaunchAgents/{APP_ID}.plist")
        return os.path.exists(plist_path)
    if sys.platform != "win32":
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY,
                           0, winreg.KEY_READ) as key:
            value, _ = winreg.QueryValueEx(key, APP_ID)
            exe_path = sys.executable
            return value == exe_path
    except (FileNotFoundError, OSError):
        return False


def set_auto_start(enable):
    if sys.platform == "darwin":
        plist_dir = os.path.expanduser("~/Library/LaunchAgents")
        plist_path = os.path.join(plist_dir, f"{APP_ID}.plist")
        if enable:
            if not os.path.exists(plist_dir):
                os.makedirs(plist_dir, exist_ok=True)
            # Use the .app bundle path if frozen, otherwise use python path
            if getattr(sys, 'frozen', False):
                # sys.executable is inside Contents/MacOS/
                app_path = os.path.abspath(os.path.join(os.path.dirname(sys.executable), "../../.."))
                args_str = f"        <string>/usr/bin/open</string>\n        <string>-W</string>\n        <string>-n</string>\n        <string>{app_path}</string>"
            else:
                args_str = f"        <string>{sys.executable}</string>\n        <string>{os.path.abspath(sys.argv[0])}</string>"

            plist_content = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{APP_ID}</string>
    <key>ProgramArguments</key>
    <array>
{args_str}
    </array>
    <key>RunAtLoad</key>
    <true/>
</dict>
</plist>"""
            try:
                with open(plist_path, "w") as f:
                    f.write(plist_content)
                log(f"Auto-start enabled (macOS): {plist_path}")
            except Exception as e:
                log(f"Failed to enable auto-start: {e}")
        else:
            if os.path.exists(plist_path):
                try:
                    os.remove(plist_path)
                    log("Auto-start disabled (macOS)")
                except Exception as e:
                    log(f"Failed to disable auto-start: {e}")
        return

    if sys.platform != "win32":
        return
    exe_path = sys.executable
    try:
        import winreg
        if enable:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY,
                               0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, exe_path)
            log(f"Auto-start enabled: {exe_path}")
        else:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY,
                               0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, APP_ID)
            log("Auto-start disabled")
    except FileNotFoundError:
        if enable:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                winreg.SetValueEx(key, APP_ID, 0, winreg.REG_SZ, exe_path)
            log(f"Auto-start enabled (key created): {exe_path}")
    except OSError:
        pass
