"""Overview page — compact 2-column grid with summary header and multi-window bars."""
import tkinter as tk
from tkinter import ttk

from src.core.config import T, load_config
from src.platforms.registry import get_platform
from src.ui.icons import get_icon

_WINDOW_LABELS = {
    "5h": "win_5h",
    "weekly": "win_weekly",
    "monthly": "win_monthly",
    "monthly_code": "win_monthly_code",
    "total": "win_total",
    "basic": "win_basic",
    "on_demand": "win_on_demand",
    "bonus": "win_bonus",
}


class OverviewFrame(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        self._build()

    def _build(self):
        lang = self.app.lang
        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, 2))
        ttk.Label(bar, text=T("tab_overview", lang),
                  font=("Segoe UI", 12, "bold")).pack(side="left")
        refresh_icon = get_icon("refresh", 14, "#37474f")
        ttk.Button(
            bar,
            text=T("refresh_btn", lang),
            image=refresh_icon,
            compound="left" if refresh_icon else "none",
            command=self._manual_refresh,
        ).pack(side="right")

        self.totals = ttk.Label(self, text="", font=("Segoe UI", 10, "bold"))
        self.totals.pack(anchor="w", pady=(2, 1))
        ttk.Label(self, text=T("overview_hint", lang),
                  foreground="#777", font=("Segoe UI", 8)).pack(anchor="w", pady=(0, 6))

        holder = ttk.Frame(self)
        holder.pack(fill="both", expand=True)
        self.scroll = tk.Canvas(holder, highlightthickness=0)
        vsb = ttk.Scrollbar(holder, orient="vertical", command=self.scroll.yview)
        self.scroll.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        self.scroll.pack(side="left", fill="both", expand=True)
        self.inner = ttk.Frame(self.scroll)
        self.inner.columnconfigure(0, weight=1, uniform="ovcard")
        self.inner.columnconfigure(1, weight=1, uniform="ovcard")
        self._window = self.scroll.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>",
                        lambda _e: self.scroll.configure(scrollregion=self.scroll.bbox("all")))
        self.scroll.bind("<Configure>",
                         lambda e: self.scroll.itemconfigure(self._window, width=e.width))
        self.refresh()

    def _manual_refresh(self):
        trigger = getattr(self.app, "_trigger_check", None)
        if trigger:
            trigger()
        self.refresh()

    def refresh(self, follow_preferred=False):
        for widget in self.inner.winfo_children():
            widget.destroy()

        lang = self.app.lang
        cfg = load_config()
        apis = list(cfg.get("apis") or [])
        preferred_id = cfg.get("preferred_api_id", "")
        with self.app._lock:
            cache = {aid: dict(entry) for aid, entry in self.app._api_cache.items()}

        totals = {}
        rows = []
        for api in apis:
            aid = api.get("id") or ""
            entry = cache.get(aid) or {}
            name = api.get("name") or api.get("platform") or aid
            platform = api.get("platform", "")
            meta = get_platform(platform)
            display = meta.display_name if meta else platform
            kind = api.get("mode", "payg")
            risk = 0
            reading = ""
            note = ""
            pkg_bars = []

            if kind == "package":
                pkg = entry.get("package_data") or {}
                main = (
                    pkg.get("total")
                    or pkg.get("monthly")
                    or pkg.get("monthly_code")
                    or pkg.get("weekly")
                    or pkg.get("5h")
                    or pkg.get("rolling")
                )
                for wkey in (meta.package_windows if meta else ["5h", "weekly", "monthly"]):
                    wdata = pkg.get(wkey) or (pkg.get("rolling") if wkey == "5h" else None)
                    if not wdata:
                        continue
                    used_pct = max(0.0, min(100.0, float(wdata.get("usage_percent", 0.0))))
                    pkg_bars.append((wkey, used_pct))
                if entry.get("error"):
                    risk = 3
                    note = entry["error"]
                elif main:
                    remaining = float(main.get("percent_remaining", 100 - main.get("usage_percent", 0)))
                    reading = f"{remaining:.1f}%"
                    line = self._line(api, "threshold_package_percent", aid == preferred_id)
                    if line > 0 and remaining < line:
                        risk = 2
                        note = T("overview_low", lang, line=f"{line:g}%")
                else:
                    note = T("overview_no_data", lang)
            else:
                balances = entry.get("balances") or {}
                code = "CNY" if "CNY" in balances else next(iter(balances), None)
                bal = balances.get(code) if code else None
                if bal:
                    reading = f"{bal['total_balance']:,.2f} {code}"
                    totals[code] = totals.get(code, 0.0) + bal["total_balance"]
                    line = self._line(api, "threshold_yuan", aid == preferred_id)
                    if line > 0 and bal["total_balance"] < line:
                        risk = 2
                        note = T("overview_low", lang, line=f"{line:,.2f} {code}")
                elif entry.get("error"):
                    risk = 3
                    note = entry["error"]
                else:
                    note = T("overview_no_data", lang)
                budget = float(api.get("monthly_budget") or 0.0)
                if budget > 0:
                    from src.core.storage import get_month_spend
                    spent = get_month_spend(aid)
                    if spent and spent[1] >= budget:
                        risk = max(risk, 2)
                        note = T("overview_budget", lang,
                                 spent=f"{spent[1]:,.2f}", budget=f"{budget:,.2f}")

            rows.append((risk, name, display, kind, reading, note, aid, pkg_bars))

        if totals:
            self.totals.configure(text="   ".join(
                f"{T('overview_total', lang)} {code}: {value:,.2f}"
                for code, value in sorted(totals.items())))
        else:
            self.totals.configure(text=T("overview_empty_totals", lang))

        if not apis:
            ttk.Label(self.inner, text=T("overview_empty", lang),
                      foreground="#888").grid(row=0, column=0, columnspan=2, sticky="w", pady=12)
            return

        for idx, item in enumerate(sorted(rows, key=lambda r: -r[0])):
            r, c = divmod(idx, 2)
            padx = (0, 5) if c == 0 else (5, 0)
            self._card(*item, r, c, padx)

    @staticmethod
    def _line(api: dict, global_key: str, preferred: bool) -> float:
        try:
            own = float(api.get("alert_threshold") or 0.0)
        except (TypeError, ValueError):
            own = 0.0
        if own > 0:
            return own
        if not preferred:
            return 0.0
        try:
            return float(load_config().get(global_key, 0.0))
        except (TypeError, ValueError):
            return 0.0

    def _card(self, risk, name, display, kind, reading, note, api_id, pkg_bars, row, col, padx):
        lang = self.app.lang
        color = "#b3261e" if risk >= 3 else ("#c77700" if risk == 2 else "#2e7d32")
        card = tk.Frame(self.inner, bd=1, relief="solid", padx=8, pady=6)
        card.grid(row=row, column=col, sticky="nsew", padx=padx, pady=(0, 6))

        head = tk.Frame(card)
        head.pack(fill="x")
        tk.Label(head, text=name, font=("Segoe UI", 10, "bold"), anchor="w").pack(side="left")
        tk.Label(head, text=reading or "—", foreground=color,
                 font=("Segoe UI", 10, "bold")).pack(side="right")

        sub = tk.Frame(card)
        sub.pack(fill="x", pady=(1, 2))
        badge_key = "mode_package_badge" if kind == "package" else "mode_payg_badge"
        tk.Label(sub, text=f"{display} · {T(badge_key, lang)}", foreground="#777",
                 font=("Segoe UI", 8)).pack(side="left")

        for wkey, used_pct in pkg_bars[:4]:
            prow = tk.Frame(card)
            prow.pack(fill="x", pady=(1, 0))
            prow.columnconfigure(1, weight=1)
            tk.Label(prow, text=T(_WINDOW_LABELS.get(wkey, wkey), lang),
                     width=7, anchor="w", font=("Segoe UI", 7), foreground="#555").grid(row=0, column=0, sticky="w")
            bar = tk.Canvas(prow, height=5, highlightthickness=0, bg="#e0e0e0")
            bar.grid(row=0, column=1, sticky="ew", padx=4)
            bar_color = "#d93025" if used_pct >= 80 else ("#e6a23c" if used_pct >= 40 else "#2e7d32")
            bar.bind("<Configure>", lambda e, c=bar, p=used_pct, bc=bar_color: (
                c.delete("all"),
                c.create_rectangle(0, 0, int(max(1, e.width) * p / 100.0), 5, fill=bc, outline=""),
            ))
            tk.Label(prow, text=f"{used_pct:.0f}%", width=4, anchor="e",
                     font=("Segoe UI", 7), foreground="#555").grid(row=0, column=2, sticky="e")

        status_text = note or T("overview_ok", lang)
        tk.Label(card, text=status_text, foreground=color if note else "#888",
                 anchor="w", font=("Segoe UI", 8)).pack(fill="x", pady=(3, 0))

        # The whole card is the link to the account on the Manage page.
        def _bind(widget):
            widget.bind("<Button-1>", lambda _e, aid=api_id: self._open(aid))
            for child in widget.winfo_children():
                _bind(child)

        try:
            _bind(card)
        except Exception:
            pass

    def _open(self, api_id: str):
        mw = getattr(self.app, "_main_window", None)
        if mw is None or not hasattr(mw, "show"):
            return
        mw.show("manage")

        def _select():
            manage = getattr(mw, "_tabs", {}).get("manage")
            if manage is not None and hasattr(manage, "select_api"):
                manage.select_api(api_id)
        try:
            mw._win.after(80, _select)
        except Exception:
            pass
