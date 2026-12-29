"""Overview page — compact 2-column grid merging PAYG balances and plan subscriptions.

Follows upstream Python v2.4.2's design decision to fold Subscriptions into Overview:
  - 2-column equal-width grid; an odd trailing card stays in column 0 (never stretches full-width).
  - Cards anchor to the top (`sticky="new"`) so compact PAYG cards and taller plan cards align cleanly.
  - PAYG cards show balance, platform/mode badge, and alert/monthly-budget status.
  - Plan cards combine returned quota windows (refined progress bar, adaptive countdown,
    today's spend, remaining credits/USD), per-account manual monthly reset day (`billing_day`),
    and an embedded Canvas billing-cycle bar chart ("This cycle" / "All cycles").
"""
import tkinter as tk
from tkinter import ttk

from src.core.config import T, load_config, update_api
from src.core.storage import (
    get_month_spend,
    get_package_cycle_usages,
    get_refined_remaining,
    get_today_spend,
    resolve_billing_day,
)
from src.platforms._http import format_reset_short
from src.platforms.registry import get_platform
from src.ui.icons import get_icon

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


def _bar_color(remaining: float) -> str:
    if remaining <= 20:
        return "#d93025"
    if remaining <= 60:
        return "#e6a23c"
    return "#2e7d32"


def _fmt_value(value: float, unit: str) -> str:
    if unit == "credits":
        return f"{value:,.1f}"
    if unit == "usd":
        return f"${value:,.2f}"
    return f"{value:.2f}%"


def _fmt_short_date(iso_date: str) -> str:
    parts = (iso_date or "").split("-")
    if len(parts) == 3:
        return f"{parts[1]}/{parts[2]}"
    return iso_date


class OverviewFrame(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, padding=10)
        self.app = app
        self._chart_mode: dict[str, str] = {}    # api_id -> "days" | "cycles"
        self._cycle_offset: dict[str, int] = {}  # api_id -> index offset from latest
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
            image=refresh_icon or "",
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

    def _on_billing_day_change(self, api_id: str, raw_value: str):
        text = (raw_value or "").strip()
        if not text:
            bd = None
        else:
            try:
                bd = max(1, min(31, int(text)))
            except ValueError:
                return
        update_api(api_id, billing_day=bd)
        try:
            self.app.config = load_config()
            if hasattr(self.app, "bump_revision"):
                self.app.bump_revision()
        except Exception:
            pass
        self._cycle_offset[api_id] = 0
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
                    spent = get_month_spend(aid)
                    if spent and spent[1] >= budget:
                        risk = max(risk, 2)
                        note = T("overview_budget", lang,
                                 spent=f"{spent[1]:,.2f}", budget=f"{budget:,.2f}")

            rows.append({
                "risk": risk,
                "name": name,
                "display": display,
                "kind": kind,
                "reading": reading,
                "note": note,
                "aid": aid,
                "api": api,
                "entry": entry,
            })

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

        # 2-column grid: odd trailing card stays in column 0 (half width); sticky="new" keeps heights natural.
        for idx, item in enumerate(sorted(rows, key=lambda r: -r["risk"])):
            r, c = divmod(idx, 2)
            padx = (0, 5) if c == 0 else (5, 0)
            self._card(item, r, c, padx)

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

    def _card(self, item: dict, row: int, col: int, padx: tuple):
        lang = self.app.lang
        risk = item["risk"]
        kind = item["kind"]
        api = item["api"]
        entry = item["entry"]
        api_id = item["aid"]
        color = "#b3261e" if risk >= 3 else ("#c77700" if risk == 2 else "#2e7d32")
        interactive_widgets: set[tk.Widget] = set()

        card = tk.Frame(self.inner, bd=1, relief="solid", padx=8, pady=6)
        card.grid(row=row, column=col, sticky="new", padx=padx, pady=(0, 8))

        head = tk.Frame(card)
        head.pack(fill="x")
        tk.Label(head, text=item["name"], font=("Segoe UI", 10, "bold"), anchor="w").pack(side="left")

        if kind == "package":
            platform = api.get("platform", "")
            pkg = entry.get("package_data") or {}
            effective_day = resolve_billing_day(api, pkg)
            bd_box = tk.Frame(head)
            bd_box.pack(side="right")
            interactive_widgets.add(bd_box)
            bd_lbl = tk.Label(bd_box, text=T("billing_day_label", lang), foreground="#666",
                              font=("Segoe UI", 8))
            bd_lbl.pack(side="left", padx=(0, 3))
            bd_var = tk.StringVar(value=str(api.get("billing_day") or effective_day))
            spin = ttk.Spinbox(bd_box, from_=1, to=31, width=3, textvariable=bd_var,
                               command=lambda a=api_id, v=bd_var: self._on_billing_day_change(a, v.get()))
            spin.pack(side="left")
            spin.bind("<Return>", lambda _e, a=api_id, v=bd_var: self._on_billing_day_change(a, v.get()))
            spin.bind("<FocusOut>", lambda _e, a=api_id, v=bd_var: self._on_billing_day_change(a, v.get()))
            interactive_widgets.update((bd_lbl, spin))
        else:
            tk.Label(head, text=item["reading"] or "—", foreground=color,
                     font=("Segoe UI", 10, "bold")).pack(side="right")

        sub = tk.Frame(card)
        sub.pack(fill="x", pady=(1, 2))
        badge_key = "mode_package_badge" if kind == "package" else "mode_payg_badge"
        tk.Label(sub, text=f"{item['display']} · {T(badge_key, lang)}", foreground="#777",
                 font=("Segoe UI", 8)).pack(side="left")

        if kind == "package":
            self._package_body(card, api, entry, effective_day, lang, interactive_widgets)
            if item["note"]:
                tk.Label(card, text=item["note"], foreground=color, anchor="w",
                         wraplength=340, font=("Segoe UI", 8)).pack(fill="x", pady=(3, 0))
        else:
            status_text = item["note"] or T("overview_ok", lang)
            tk.Label(card, text=status_text, foreground=color if item["note"] else "#888",
                     anchor="w", font=("Segoe UI", 8)).pack(fill="x", pady=(3, 0))

        # Whole card navigates to the account on Manage, except interactive controls.
        def _bind(widget):
            if widget in interactive_widgets or isinstance(
                widget, (ttk.Spinbox, tk.Spinbox, ttk.Button, tk.Button, ttk.Entry, tk.Entry)
            ):
                return
            widget.bind("<Button-1>", lambda _e, aid=api_id: self._open(aid))
            for child in widget.winfo_children():
                _bind(child)

        try:
            _bind(card)
        except Exception:
            pass

    def _package_body(self, card: tk.Frame, api: dict, entry: dict,
                      effective_day: int, lang: str, interactive_widgets: set):
        aid = api.get("id") or ""
        platform = api.get("platform", "")
        meta = get_platform(platform)
        windows = meta.package_windows if meta else ["5h", "weekly", "monthly"]
        pkg = entry.get("package_data") or {}

        if pkg and not entry.get("error"):
            # Show ONLY windows actually returned by upstream.
            for wkey in windows:
                data = None
                for key in _WINDOW_KEYS.get(wkey, (wkey,)):
                    data = pkg.get(key)
                    if data:
                        break
                if not data:
                    continue
                remaining = float(data.get("percent_remaining", 100 - data.get("usage_percent", 0)))
                precise = bool(data.get("exact"))
                if not precise and wkey in ("weekly", "monthly", "total"):
                    refined = get_refined_remaining(aid, target=wkey)
                    if refined is not None:
                        remaining = refined
                        precise = True
                used_pct = max(0.0, min(100.0, 100.0 - remaining))
                bar_col = _bar_color(remaining)
                pct_str = f"{used_pct:.2f}%" if abs(used_pct - round(used_pct)) >= 0.005 else f"{used_pct:.0f}%"
                reset_sec = int(data.get("reset_in_sec") or 0)
                reset_str = format_reset_short(reset_sec, lang) if reset_sec > 0 else ""

                line = tk.Frame(card)
                line.pack(fill="x", pady=(2, 0))
                line.columnconfigure(1, weight=1)
                tk.Label(line, text=T(_WINDOW_LABELS.get(wkey, wkey), lang),
                         width=8, anchor="w", font=("Segoe UI", 8)).grid(row=0, column=0, sticky="w")
                bar = tk.Canvas(line, height=7, highlightthickness=0, bg="#e0e0e0")
                bar.grid(row=0, column=1, sticky="ew", padx=6)
                bar.bind("<Configure>",
                         lambda e, c=bar, p=used_pct, col_hex=bar_col: self._draw_bar(c, e.width, p, col_hex))
                tk.Label(line, text=pct_str, width=7, anchor="e",
                         foreground=bar_col, font=("Segoe UI", 8, "bold")).grid(row=0, column=2, sticky="e")
                # Natural text width prevents left-side clipping of long countdowns (e.g. "13d 23h 30m").
                if reset_str:
                    tk.Label(line, text=reset_str, anchor="e", foreground="#777",
                             font=("Segoe UI", 8)).grid(row=0, column=3, sticky="e", padx=(6, 0))

                meta_bits = []
                spend = get_today_spend(aid, mode="package", billing_period=wkey, platform=platform)
                if spend > 0:
                    meta_bits.append(T("subscriptions_today", lang, value=f"{spend:.2f}%"))
                cap = data.get("cap")
                used_amt = data.get("used")
                if cap and used_amt is not None:
                    remain_amt = max(0.0, float(cap) - float(used_amt))
                    if platform in ("command_code", "command_code_goat", "opencode_go"):
                        meta_bits.append(T("remaining_credits", lang,
                                           remain=f"${remain_amt:,.2f}", cap=f"${float(cap):,.2f}"))
                    else:
                        meta_bits.append(T("remaining_credits", lang,
                                           remain=f"{remain_amt:,.0f}", cap=f"{float(cap):,.0f}"))
                if meta_bits:
                    tk.Label(card, text="  ·  ".join(meta_bits), foreground="#777",
                             anchor="w", font=("Segoe UI", 7)).pack(fill="x", padx=(2, 0))

        ttk.Separator(card, orient="horizontal").pack(fill="x", pady=(6, 4))
        self._cycle_chart(card, aid, platform, effective_day, lang, interactive_widgets)

    @staticmethod
    def _draw_bar(canvas: tk.Canvas, width: int, used_pct: float, color: str):
        canvas.delete("all")
        w = max(1, width)
        fill_w = max(0, min(w, int(w * used_pct / 100.0)))
        if fill_w > 0:
            canvas.create_rectangle(0, 0, fill_w, 7, fill=color, outline="")

    def _cycle_chart(self, parent: tk.Widget, api_id: str, platform: str,
                     billing_day: int, lang: str, interactive_widgets: set):
        res = get_package_cycle_usages(api_id, platform=platform, billing_day=billing_day, days=180)
        cycles = res.get("cycles") or []
        unit = res.get("unit", "percent")
        mode = self._chart_mode.get(api_id, "days")

        bar_head = tk.Frame(parent)
        bar_head.pack(fill="x", pady=(0, 3))

        if not cycles:
            tk.Label(bar_head, text=T("cycle_empty", lang), foreground="#888",
                     font=("Segoe UI", 8)).pack(side="left")
            return

        offset = max(0, min(len(cycles) - 1, self._cycle_offset.get(api_id, 0)))
        self._cycle_offset[api_id] = offset
        selected = cycles[len(cycles) - 1 - offset]

        if mode == "days":
            range_lbl = f"{_fmt_short_date(selected['start'])}–{_fmt_short_date(selected['end'])}"
            total_lbl = T("cycle_total", lang, value=_fmt_value(selected["total"], unit))
            summary = f"{range_lbl} · {total_lbl}"
        else:
            grand = sum(c["total"] for c in cycles)
            summary = T("cycle_total", lang, value=_fmt_value(grand, unit))

        tk.Label(bar_head, text=summary, foreground="#666", font=("Segoe UI", 8)).pack(side="left")

        def _toggle():
            self._chart_mode[api_id] = "cycles" if mode == "days" else "days"
            self.refresh()

        def _shift(delta: int):
            self._cycle_offset[api_id] = max(0, min(len(cycles) - 1, offset + delta))
            self.refresh()

        mode_text = T("cycle_view_all", lang) if mode == "days" else T("cycle_view_days", lang)
        mode_btn = ttk.Button(bar_head, text=mode_text, width=7, command=_toggle)
        mode_btn.pack(side="right")
        interactive_widgets.add(mode_btn)
        if mode == "days" and len(cycles) > 1:
            next_btn = ttk.Button(bar_head, text=">", width=2,
                                  state="normal" if offset > 0 else "disabled",
                                  command=lambda: _shift(-1))
            next_btn.pack(side="right", padx=(0, 2))
            prev_btn = ttk.Button(bar_head, text="<", width=2,
                                  state="normal" if offset < len(cycles) - 1 else "disabled",
                                  command=lambda: _shift(1))
            prev_btn.pack(side="right", padx=(0, 2))
            interactive_widgets.update((next_btn, prev_btn))

        canvas = tk.Canvas(parent, height=74, highlightthickness=0, bg="#f6f7f9")
        canvas.pack(fill="x")
        if mode == "days":
            items = [(_fmt_short_date(d["date"]), float(d["used"])) for d in selected["days"]]
        else:
            items = [(_fmt_short_date(c["start"]), float(c["total"])) for c in cycles]

        canvas.bind(
            "<Configure>",
            lambda e, c=canvas, data=items, u=unit: self._draw_bars(c, e.width, data, u),
        )

    @staticmethod
    def _draw_bars(canvas: tk.Canvas, width: int, items: list[tuple[str, float]], unit: str):
        canvas.delete("all")
        if not items or width < 20:
            return
        max_val = max((v for _, v in items), default=0.0)
        if max_val <= 0:
            canvas.create_text(width // 2, 37, text="0", fill="#999", font=("Segoe UI", 8))
            return
        top_pad = 14
        bot_pad = 16
        chart_h = 74 - top_pad - bot_pad
        n = len(items)
        step = max(2.0, (width - 8) / n)
        bar_w = max(2.0, step * 0.72)

        canvas.create_text(width - 4, 7, text=f"max {_fmt_value(max_val, unit)}",
                           anchor="e", fill="#888", font=("Segoe UI", 7))
        for idx, (_lbl, val) in enumerate(items):
            x0 = 4 + idx * step + (step - bar_w) / 2
            x1 = x0 + bar_w
            bh = int(chart_h * (val / max_val)) if val > 0 else 0
            y0 = top_pad + chart_h - bh
            if bh > 0:
                canvas.create_rectangle(x0, y0, x1, top_pad + chart_h, fill="#26a69a", outline="")
        if n == 1:
            canvas.create_text(width // 2, 74 - 7, text=items[0][0], fill="#777", font=("Segoe UI", 7))
        else:
            canvas.create_text(6, 74 - 7, text=items[0][0], anchor="w", fill="#777", font=("Segoe UI", 7))
            if n >= 3:
                mid = n // 2
                canvas.create_text(width // 2, 74 - 7, text=items[mid][0], fill="#777", font=("Segoe UI", 7))
            canvas.create_text(width - 6, 74 - 7, text=items[-1][0], anchor="e", fill="#777", font=("Segoe UI", 7))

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
