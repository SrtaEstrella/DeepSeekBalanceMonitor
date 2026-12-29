"""API Management Frame — multi-platform account CRUD, setup guide, inline
credential validation, official console links, and desktop widget drag-reorder."""
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from src.core.config import (
    T,
    create_api,
    delete_api,
    get_apis,
    load_config,
    set_widget_order,
    update_api,
    widget_accounts,
)
from src.core.secure_settings import read_api_key_for_id
from src.platforms.registry import (
    BILLING_COL_MAP,
    default_billing_period_for,
    get_all_platforms,
    get_platform,
    get_selectable_platforms,
)
from src.ui.icons import get_icon


def reorder_ids(order: list[str], src_idx: int, dst_idx: int) -> list[str]:
    """Return a new list with the item at `src_idx` moved to `dst_idx`."""
    if not order or src_idx == dst_idx:
        return list(order)
    if not (0 <= src_idx < len(order)) or not (0 <= dst_idx < len(order)):
        return list(order)
    items = list(order)
    moved = items.pop(src_idx)
    items.insert(dst_idx, moved)
    return items


class ApiManagementFrame(ttk.Frame):
    def __init__(self, parent, app, on_change=None, on_select=None):
        super().__init__(parent, padding=10)
        self.app = app
        self.on_change = on_change
        self.on_select = on_select
        self._drag_state: dict = {"src": None, "row_tops": [], "order": []}
        self._build()

    def _build(self):
        lang = self.app.lang
        header = ttk.Frame(self)
        header.pack(fill="x", pady=(0, 6))
        ttk.Label(header, text=T("api_management", lang), font=("Segoe UI", 11, "bold")).pack(side="left")

        ico_edit = get_icon("edit", 13, "#37474f")
        ico_del = get_icon("close", 13, "#b3261e")
        ico_add = get_icon("plus", 13, "#1b5e20")
        ico_star = get_icon("star", 13, "#b26a00")
        ico_ext = get_icon("external", 13, "#1a5fb4")

        self._btn_edit = ttk.Button(
            header, text=T("edit_api", lang), image=ico_edit or "",
            compound="left" if ico_edit else "none", command=self._on_edit,
        )
        self._btn_edit.pack(side="right", padx=(4, 0))
        self._btn_delete = ttk.Button(
            header, text=T("delete_api", lang), image=ico_del or "",
            compound="left" if ico_del else "none", command=self._on_delete,
        )
        self._btn_delete.pack(side="right", padx=(4, 0))
        self._btn_console = ttk.Button(
            header, text=T("console_btn", lang), image=ico_ext or "",
            compound="left" if ico_ext else "none", command=self._on_open_console,
        )
        self._btn_console.pack(side="right", padx=(4, 0))
        self._btn_add = ttk.Button(
            header, text=T("add_api", lang), image=ico_add or "",
            compound="left" if ico_add else "none", command=self._on_add,
        )
        self._btn_add.pack(side="right", padx=(4, 0))
        self._btn_pref = ttk.Button(
            header, text=T("set_preferred_btn", lang), image=ico_star or "",
            compound="left" if ico_star else "none", command=self._on_set_preferred,
        )
        self._btn_pref.pack(side="right")

        self._btn_edit.configure(state="disabled")
        self._btn_delete.configure(state="disabled")
        self._btn_console.configure(state="disabled")

        # 3-step quick-setup guide (auto-shown only when no accounts exist)
        self._guide_frame = tk.LabelFrame(
            self, text=T("guide_title", lang), padx=10, pady=6,
            font=("Segoe UI", 9, "bold"), fg="#1a5fb4",
        )
        for key in ("guide_step_1", "guide_step_2", "guide_step_3"):
            tk.Label(self._guide_frame, text=T(key, lang), anchor="w",
                     font=("Segoe UI", 8), fg="#455a64").pack(fill="x", pady=1)

        # Accounts table
        tree_frame = ttk.Frame(self)
        tree_frame.pack(fill="both", expand=True)
        self._empty_label = tk.Label(tree_frame, text=T("no_apis", lang),
                                     font=("Microsoft YaHei UI", 10), fg="#999")
        tree_style = ttk.Style()
        tree_style.configure("Api.Treeview", rowheight=28, font=("Segoe UI", 9))
        self.tree = ttk.Treeview(
            tree_frame,
            columns=("name", "platform", "billing", "id"),
            show="headings",
            height=6,
            style="Api.Treeview",
        )
        self.tree.heading("name", text=T("api_name_label", lang).rstrip("：:"))
        self.tree.heading("platform", text=T("platform_label", lang).rstrip("：:"))
        self.tree.heading("billing", text=T("billing_period_label", lang).rstrip("：:"))
        self.tree.heading("id", text=T("api_id_label", lang).rstrip("：:"))
        self.tree.column("name", width=160, anchor="w")
        self.tree.column("platform", width=150, anchor="center")
        self.tree.column("billing", width=100, anchor="center")
        self.tree.column("id", width=90, anchor="center")
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.bind("<Double-1>", lambda _e: self._on_edit())
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        self.hint = tk.StringVar(value="")
        self._hint_label = ttk.Label(self, textvariable=self.hint, font=("Segoe UI", 8), foreground="#888")

        # Desktop widget card order panel (drag handle + up/down arrows)
        self._order_card = tk.LabelFrame(
            self, text=T("widget_order_title", lang), padx=8, pady=6,
            font=("Segoe UI", 9, "bold"),
        )
        self._order_card.pack(fill="x", pady=(8, 0))
        tk.Label(self._order_card, text=T("widget_order_hint", lang),
                 foreground="#777", font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=(0, 4))
        self._order_list_frame = tk.Frame(self._order_card)
        self._order_list_frame.pack(fill="x")

        self.refresh()

    def _bump_revision(self):
        if hasattr(self.app, "bump_revision"):
            try:
                self.app.bump_revision()
            except Exception:
                pass

    def _on_open_console(self):
        api_id = self._selected_id()
        if not api_id:
            return
        api = next((a for a in (self.app.config.get("apis") or []) if a.get("id") == api_id), None)
        meta = get_platform(api.get("platform", "")) if api else None
        if meta and meta.console_url:
            try:
                webbrowser.open(meta.console_url)
            except Exception:
                pass

    def select_api(self, api_id: str) -> bool:
        for item in self.tree.get_children():
            values = self.tree.item(item, "values")
            if len(values) >= 4 and values[3] == api_id:
                self.tree.selection_set(item)
                self.tree.focus(item)
                self.tree.see(item)
                return True
        return False

    def _selected_id(self):
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        return vals[3] if len(vals) >= 4 else (vals[2] if len(vals) >= 3 else None)

    def _on_select(self, _event=None):
        lang = self.app.lang
        selected = self._selected_id()
        state = "normal" if selected else "disabled"
        for btn in (self._btn_edit, self._btn_delete, self._btn_console):
            try:
                btn.configure(state=state)
            except Exception:
                pass
        cur_pref = (self.app.config or {}).get("preferred_api_id", "")
        is_pref = bool(selected) and selected == cur_pref
        try:
            self._btn_pref.configure(
                state="disabled" if is_pref else state,
                text=T("already_preferred", lang) if is_pref else T("set_preferred_btn", lang),
            )
        except Exception:
            pass
        if self.on_select:
            try:
                self.on_select(selected)
            except Exception:
                pass

    def _on_set_preferred(self):
        api_id = self._selected_id()
        if not api_id:
            return
        from src.core.paths import log as _log
        from src.tray_app import _apply_preferred_switch
        _apply_preferred_switch(self.app, api_id)
        self._bump_revision()
        _log(f"Preferred API set to {api_id} via manage tab")
        self.refresh()

    def _render_widget_order(self):
        for w in self._order_list_frame.winfo_children():
            w.destroy()

        lang = self.app.lang
        cfg = self.app.config or {}
        try:
            visible = [
                a for a in widget_accounts(cfg)
                if read_api_key_for_id(a.get("id") or "")
            ]
        except Exception:
            visible = widget_accounts(cfg)

        if not visible:
            tk.Label(self._order_list_frame, text=T("widget_order_empty", lang),
                     foreground="#888", font=("Segoe UI", 8), anchor="w").pack(fill="x", pady=2)
            return

        order_ids = [a["id"] for a in visible]
        ico_grip = get_icon("grip", 12, "#78909c")
        ico_up = get_icon("up", 10, "#455a64")
        ico_down = get_icon("down", 10, "#455a64")
        row_widgets: list[tk.Frame] = []

        def _commit(new_order: list[str]):
            try:
                saved = set_widget_order(new_order)
                self.app.config = load_config()
                self.app.config["widget_order"] = saved
            except Exception:
                self.app.config["widget_order"] = list(new_order)
            self._bump_revision()
            self._render_widget_order()

        def _start_drag(event, idx: int):
            self._drag_state["src"] = idx
            self._drag_state["order"] = list(order_ids)
            tops = []
            for rw in row_widgets:
                tops.append((rw.winfo_rooty(), rw.winfo_rooty() + max(1, rw.winfo_height())))
            self._drag_state["row_tops"] = tops
            row_widgets[idx].configure(bg="#e3f2fd")

        def _motion_drag(event):
            src = self._drag_state.get("src")
            if src is None:
                return
            y = event.y_root
            for i, (top, bot) in enumerate(self._drag_state.get("row_tops") or []):
                bg = "#bbdefb" if top <= y <= bot else ("#e3f2fd" if i == src else "#f8f9fa")
                try:
                    row_widgets[i].configure(bg=bg)
                except Exception:
                    pass

        def _end_drag(event):
            src = self._drag_state.get("src")
            order_copy = list(self._drag_state.get("order") or [])
            tops = self._drag_state.get("row_tops") or []
            self._drag_state["src"] = None
            if src is None or not order_copy:
                return
            dst = src
            y = event.y_root
            for i, (top, bot) in enumerate(tops):
                if top <= y <= bot:
                    dst = i
                    break
            else:
                if tops and y < tops[0][0]:
                    dst = 0
                elif tops and y > tops[-1][1]:
                    dst = len(tops) - 1
            if dst != src:
                _commit(reorder_ids(order_copy, src, dst))
            else:
                self._render_widget_order()

        for idx, api in enumerate(visible):
            aid = api["id"]
            plat = api.get("platform", "")
            meta = get_platform(plat)
            display = meta.display_name if meta else plat
            badge = T("mode_package_badge" if api.get("mode") == "package" else "mode_payg_badge", lang)

            row = tk.Frame(self._order_list_frame, bd=1, relief="solid", bg="#f8f9fa", pady=2, padx=4)
            row.pack(fill="x", pady=1)
            row_widgets.append(row)

            # Separate drag-handle area (left) from up/down buttons (right) so clicks never collide.
            grip = tk.Label(
                row,
                text="::" if ico_grip is None else "",
                image=ico_grip if ico_grip is not None else "",
                cursor="fleur",
                bg="#f8f9fa",
                padx=4,
            )
            grip.pack(side="left")
            grip.bind("<ButtonPress-1>", lambda e, i=idx: _start_drag(e, i))
            grip.bind("<B1-Motion>", _motion_drag)
            grip.bind("<ButtonRelease-1>", _end_drag)

            tk.Label(row, text=f"{idx + 1}.", width=3, anchor="w", bg="#f8f9fa",
                     fg="#777", font=("Segoe UI", 8)).pack(side="left")
            tk.Label(row, text=f"[{badge}]", bg="#f8f9fa", fg="#1a5fb4",
                     font=("Segoe UI", 8)).pack(side="left", padx=(0, 6))
            tk.Label(row, text=api.get("name") or display, bg="#f8f9fa",
                     font=("Segoe UI", 9, "bold")).pack(side="left")
            tk.Label(row, text=display, bg="#f8f9fa", fg="#777",
                     font=("Segoe UI", 8)).pack(side="left", padx=(8, 0))

            down_btn = ttk.Button(
                row,
                text="" if ico_down is not None else "v",
                image=ico_down if ico_down is not None else "",
                width=2,
                state="normal" if idx < len(order_ids) - 1 else "disabled",
                command=lambda i=idx: _commit(reorder_ids(order_ids, i, i + 1)),
            )
            down_btn.pack(side="right", padx=(2, 0))
            up_btn = ttk.Button(
                row,
                text="" if ico_up is not None else "^",
                image=ico_up if ico_up is not None else "",
                width=2,
                state="normal" if idx > 0 else "disabled",
                command=lambda i=idx: _commit(reorder_ids(order_ids, i, i - 1)),
            )
            up_btn.pack(side="right")

    def refresh(self, follow_preferred=False):
        try:
            self.tree.delete(*self.tree.get_children())
        except Exception:
            pass
        try:
            cfg = self.app.config
            apis = cfg.get("apis") or []
            for api in apis:
                plat_key = api.get("platform", "")
                pmeta = get_platform(plat_key)
                plat_disp = pmeta.display_name if pmeta else plat_key
                bp = api.get("billing_period", "")
                bd = api.get("billing_day")
                bp_disp = bp if bp else "—"
                if api.get("mode") == "package" and bd:
                    bp_disp = f"{bp_disp} · {bd}d"
                self.tree.insert("", "end", values=(api.get("name"), plat_disp, bp_disp, api.get("id")))

            if not apis:
                self._guide_frame.pack(fill="x", before=self.tree.master, pady=(0, 6))
                self.hint.set(T("no_apis", self.app.lang))
                try:
                    self._empty_label.place(relx=0.5, rely=0.5, anchor="center")
                    self._empty_label.lift()
                except Exception:
                    pass
            else:
                self._guide_frame.pack_forget()
                self.hint.set("")
                try:
                    self._empty_label.place_forget()
                except Exception:
                    pass
                pref_id = cfg.get("preferred_api_id", "")
                target_iid = None
                for iid in self.tree.get_children():
                    vals = self.tree.item(iid, "values")
                    if len(vals) >= 4 and vals[3] == pref_id:
                        target_iid = iid
                        break
                if target_iid is None:
                    kids = self.tree.get_children()
                    target_iid = kids[0] if kids else None
                if target_iid:
                    self.tree.selection_set(target_iid)

            self._render_widget_order()
            self._on_select()
            if self.on_change:
                try:
                    self.on_change()
                except Exception:
                    pass
        except Exception as e:
            self.hint.set(str(e))

    def on_show(self):
        self.refresh()

    def _on_add(self):
        self._open_form(mode="add")

    def _on_edit(self):
        api_id = self._selected_id()
        if not api_id:
            messagebox.showwarning(T("warn_title", self.app.lang), T("no_apis", self.app.lang), parent=self.winfo_toplevel())
            return
        self._open_form(mode="edit", api_id=api_id)

    def _on_delete(self):
        api_id = self._selected_id()
        if not api_id:
            return
        cfg = load_config()
        api = next((a for a in cfg.get("apis", []) if a["id"] == api_id), None)
        name = api.get("name") if api else api_id
        if not messagebox.askyesno(T("warn_title", self.app.lang), T("confirm_delete", self.app.lang, name=name), parent=self.winfo_toplevel()):
            return
        if delete_api(api_id):
            try:
                self.app.config = load_config()
                self._bump_revision()
            except Exception:
                pass
            self.refresh()
            try:
                if hasattr(self.app, "_rebuild_menu") and self.app.icon:
                    self.app.icon.menu = self.app._rebuild_menu()
                if hasattr(self.app, "_main_window") and self.app._main_window:
                    hist = self.app._main_window._tabs.get("history")
                    if hist and hasattr(hist, "refresh_api_selector"):
                        hist.refresh_api_selector()
            except Exception:
                pass
        else:
            messagebox.showerror(T("warn_title", self.app.lang), T("api_exists", self.app.lang), parent=self.winfo_toplevel())

    def _open_form(self, mode="add", api_id=None):
        lang = self.app.lang
        is_edit = mode == "edit"
        cfg = load_config()
        api = None
        if is_edit:
            api = next((a for a in cfg.get("apis", []) if a["id"] == api_id), None)
            if not api:
                return
        # Toplevel form — one grid, sized from its own content at the end
        # (instead of a fixed box that clipped at high DPI).
        top = tk.Toplevel(self.winfo_toplevel())
        top.title(T("edit_api", lang) if is_edit else T("add_api", lang))
        top.transient(self.winfo_toplevel())
        top.grab_set()
        top.resizable(False, False)

        form = ttk.Frame(top)
        form.pack(fill="both", expand=True, padx=14, pady=(10, 0))
        form.columnconfigure(0, weight=1)

        # Platform picker (excludes hidden compatibility aliases on add)
        ttk.Label(form, text=T("platform_label", lang)).grid(row=0, column=0, sticky="w")
        plat_row = ttk.Frame(form)
        plat_row.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        all_plat = get_all_platforms() if is_edit else get_selectable_platforms()
        plat_display = [p.display_name for p in all_plat]
        plat_map = {p.display_name: p.key for p in all_plat}
        init_key = api.get("platform", all_plat[0].key) if is_edit else all_plat[0].key
        cur_disp = next((p.display_name for p in all_plat if p.key == init_key), plat_display[0])
        plat_combo_var = tk.StringVar(value=cur_disp)
        plat_combo = ttk.Combobox(
            plat_row, textvariable=plat_combo_var, values=plat_display,
            state="readonly" if not is_edit else "disabled", width=26,
        )
        plat_combo.pack(side="left")

        ico_ext = get_icon("external", 13, "#1a5fb4")
        def _open_selected_console():
            meta = get_platform(plat_map.get(plat_combo_var.get(), all_plat[0].key))
            if meta and meta.console_url:
                try:
                    webbrowser.open(meta.console_url)
                except Exception:
                    pass
        ttk.Button(
            plat_row, text=T("console_btn", lang), image=ico_ext or "",
            compound="left" if ico_ext else "none", command=_open_selected_console,
        ).pack(side="left", padx=(8, 0))

        # Name — directly filled with default "平台-序号", editable
        ttk.Label(form, text=T("api_name_label", lang)).grid(row=2, column=0, sticky="w", pady=(10, 0))
        def _default_name_for(plat):
            from src.core.config import _get_next_api_name, load_config as _lc
            try:
                return _get_next_api_name(plat, _lc().get("apis") or [])
            except Exception:
                pmeta = get_platform(plat)
                return f"{pmeta.display_name if pmeta else plat}-1"
        init_plat = plat_map.get(plat_combo_var.get(), "deepseek")
        init_name = api.get("name", "") if is_edit else _default_name_for(init_plat)
        name_var = tk.StringVar(value=init_name)
        name_entry = ttk.Entry(form, textvariable=name_var)
        name_entry.grid(row=3, column=0, sticky="ew", pady=(2, 0))
        _name_touched = {"v": is_edit, "updating": False}
        def _on_name_write(*_a):
            if not _name_touched.get("updating"):
                _name_touched["v"] = True
        name_var.trace_add("write", _on_name_write)
        def _on_plat_change(*_a):
            if is_edit or _name_touched["v"]:
                return
            plat = plat_map.get(plat_combo_var.get(), all_plat[0].key)
            try:
                _name_touched["updating"] = True
                name_var.set(_default_name_for(plat))
            finally:
                _name_touched["updating"] = False
        plat_combo_var.trace_add("write", _on_plat_change)

        # Credentials area + inline duplicate-key / validation error label
        cred_frame = ttk.Frame(form)
        cred_frame.grid(row=4, column=0, sticky="ew", pady=(10, 0))
        cred_frame.columnconfigure(0, weight=1)

        key_hint = T("key_stored_hint", lang)
        cred_var = tk.StringVar(value="")
        cred_entry = ttk.Entry(cred_frame, textvariable=cred_var, show="•")
        cred_entry_state = {"placeholder_active": is_edit}
        if is_edit:
            cred_var.set(key_hint)
            cred_entry.configure(foreground="gray")
        def _cred_focus_in(_e):
            if cred_entry_state["placeholder_active"]:
                cred_var.set("")
                cred_entry.configure(foreground="black")
                cred_entry_state["placeholder_active"] = False
        def _cred_focus_out(_e):
            if cred_entry_state["placeholder_active"] and not cred_var.get().strip():
                cred_var.set(key_hint)
                cred_entry.configure(foreground="gray")
            _check_inline_dup()
        cred_entry.bind("<FocusIn>", _cred_focus_in)
        cred_entry.bind("<FocusOut>", _cred_focus_out)

        cred_show = tk.BooleanVar(value=False)
        cred_show.trace_add("write", lambda *_a: cred_entry.configure(show="" if cred_show.get() else "•"))
        cred_check = ttk.Checkbutton(cred_frame, text=T("show_key", lang), variable=cred_show)
        cred_label = ttk.Label(cred_frame, text=T("api_key_label", lang))
        inline_err = tk.StringVar(value="")
        inline_err_label = tk.Label(
            cred_frame, textvariable=inline_err, fg="#b3261e",
            anchor="w", justify="left", font=("Segoe UI", 8), wraplength=430,
        )
        cred_label.grid(row=0, column=0, sticky="w")
        cred_entry.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        inline_err_label.grid(row=2, column=0, sticky="ew")
        cred_check.grid(row=3, column=0, sticky="w", pady=(2, 0))
        codearts_hint = ttk.Label(cred_frame, text=T("codearts_credentials_hint", lang),
                                  foreground="#888", font=("Segoe UI", 8), justify="left", wraplength=430)

        def _clean_key(raw):
            """Return None if raw is the hint text or empty."""
            if not raw or raw.strip() == key_hint:
                return None
            return raw.strip()

        def _find_duplicate(candidate: str):
            for other in get_apis():
                if other.get("id") == api_id:
                    continue
                if read_api_key_for_id(other.get("id") or "") == candidate:
                    return other
            return None

        def _check_inline_dup(*_a) -> bool:
            cand = _clean_key(cred_var.get())
            if not cand:
                inline_err.set("")
                return False
            dup = _find_duplicate(cand)
            if dup is not None:
                inline_err.set(T("key_duplicate_inline", lang, name=dup.get("name") or dup.get("id")))
                return True
            inline_err.set("")
            return False

        cred_var.trace_add("write", _check_inline_dup)

        # Billing period (localized display) + manual monthly reset day (package mode only)
        BILLING_LABELS = {
            "5h": "5小时滚动", "weekly": "每周", "monthly": "每月", "monthly_code": "月编程",
            "total": "总积分", "basic": "基础包", "on_demand": "按需包", "bonus": "赠送包",
        }
        BILLING_LABELS_EN = {
            "5h": "5h rolling", "weekly": "Weekly", "monthly": "Monthly", "monthly_code": "Code (Mo)",
            "total": "Total credits", "basic": "Basic", "on_demand": "On-demand", "bonus": "Bonus",
        }
        billing_period_var = tk.StringVar(value="monthly" if not is_edit else (api.get("billing_period", "monthly") if api else "monthly"))
        billing_view_var = tk.StringVar()   # what the combo shows; billing_period_var keeps the raw key
        billing_day_var = tk.StringVar(value="" if not is_edit or not api.get("billing_day") else str(api["billing_day"]))
        billing_frame = ttk.Frame(cred_frame)
        self._billing_frame = billing_frame
        billing_label = ttk.Label(billing_frame, text=T("billing_period_label", lang))
        self._billing_label = billing_label
        billing_combo = ttk.Combobox(billing_frame, textvariable=billing_view_var, state="readonly", width=16)
        self._billing_combo = billing_combo
        billing_hint = ttk.Label(billing_frame, text=T("billing_period_hint", lang), foreground="#888",
                                 font=("Segoe UI", 8), justify="left", wraplength=430)
        self._billing_hint = billing_hint
        bday_row = ttk.Frame(billing_frame)
        ttk.Label(bday_row, text=T("billing_day_label", lang)).pack(side="left")
        ttk.Entry(bday_row, textvariable=billing_day_var, width=6).pack(side="left", padx=(6, 6))
        bday_hint = ttk.Label(bday_row, text=T("billing_day_hint", lang), foreground="#888",
                              font=("Segoe UI", 8), justify="left")
        bday_hint.pack(side="left")
        billing_label.grid(row=0, column=0, sticky="w")
        billing_combo.grid(row=1, column=0, sticky="w", pady=(2, 0))
        billing_hint.grid(row=2, column=0, sticky="w", pady=(2, 0))
        bday_row.grid(row=3, column=0, sticky="ew", pady=(4, 0))

        def _wrap_cred_hints(e):
            # A fixed wrap length breaks long hints at the nearest space, which
            # is the wrong place once the dialog is wider: follow the frame.
            wrap = max(200, e.width - 4)
            inline_err_label.configure(wraplength=wrap)
            codearts_hint.configure(wraplength=wrap)
            billing_hint.configure(wraplength=wrap)

        cred_frame.bind("<Configure>", _wrap_cred_hints)

        def _billing_names():
            table = BILLING_LABELS if lang == "zh" else BILLING_LABELS_EN
            return {k: table.get(k, k) for k in BILLING_COL_MAP}

        def _refresh_billing(*_a):
            plat = plat_map.get(plat_combo_var.get(), all_plat[0].key)
            pmeta = get_platform(plat)
            cred_label.configure(text=T("codearts_credentials_label" if plat == "codearts" else "api_key_label", lang))
            if plat == "codearts":
                codearts_hint.grid(row=4, column=0, sticky="w", pady=(2, 0))
            else:
                codearts_hint.grid_remove()
            if pmeta and pmeta.supports_package and not pmeta.supports_payg:
                billing_frame.grid(row=5, column=0, sticky="ew", pady=(8, 2))
                names = _billing_names()
                pw = [w for w in pmeta.package_windows if w in names]
                billing_combo["values"] = [names[k] for k in pw]
                if billing_period_var.get() not in pw:
                    billing_period_var.set(default_billing_period_for(pmeta))
                billing_view_var.set(names.get(billing_period_var.get(), billing_period_var.get()))
            else:
                billing_frame.grid_remove()
                billing_period_var.set("")
                billing_view_var.set("")

        def _on_billing_pick(_e=None):
            names = _billing_names()
            chosen = billing_view_var.get()
            for key, label in names.items():
                if label == chosen:
                    billing_period_var.set(key)
                    break

        billing_combo.bind("<<ComboboxSelected>>", _on_billing_pick)
        plat_combo_var.trace_add("write", _refresh_billing)
        _refresh_billing()

        # Account-level settings (Rust v2.4 / upstream v2.4.2): custom alert
        # line switch, monthly budget (payg only), and alert / widget switches.
        acct_frame = ttk.Frame(form)
        acct_frame.grid(row=5, column=0, sticky="ew", pady=(10, 0))
        acct_frame.columnconfigure(1, weight=1, uniform="acct")
        acct_frame.columnconfigure(3, weight=1, uniform="acct")
        try:
            _has_line = bool(is_edit and float(api.get("alert_threshold") or 0) > 0)
        except (TypeError, ValueError):
            _has_line = False
        alert_custom_var = tk.BooleanVar(value=_has_line)
        ttk.Checkbutton(acct_frame, text=T("custom_alert_label", lang),
                        variable=alert_custom_var).grid(row=0, column=0, sticky="w")
        alert_var = tk.StringVar(value=str(api.get("alert_threshold", 0) if is_edit else 0))
        alert_entry = ttk.Entry(acct_frame, textvariable=alert_var, width=8)
        alert_entry.grid(row=0, column=1, sticky="ew", padx=(6, 12))

        def _sync_alert_entry(*_a):
            # Off (the default) = no account line; the number is ignored and
            # the field greys out instead of carrying a magic 0.
            alert_entry.configure(state="normal" if alert_custom_var.get() else "disabled")

        alert_custom_var.trace_add("write", _sync_alert_entry)
        _sync_alert_entry()

        budget_label = ttk.Label(acct_frame, text=T("monthly_budget_label", lang))
        budget_label.grid(row=0, column=2, sticky="w")
        budget_var = tk.StringVar(value=str(api.get("monthly_budget", 0) if is_edit else 0))
        budget_entry = ttk.Entry(acct_frame, textvariable=budget_var, width=8)
        budget_entry.grid(row=0, column=3, sticky="ew", padx=(6, 0))

        def _sync_budget_field(*_a):
            """A monthly budget only means something for a payg account: hide it
            for a plan account and let the alert-line entry use the whole row."""
            plat = plat_map.get(plat_combo_var.get(), all_plat[0].key)
            pmeta = get_platform(plat)
            kind = api.get("mode", "payg") if is_edit else (pmeta.default_mode if pmeta else "payg")
            if kind == "payg":
                budget_label.grid(row=0, column=2, sticky="w")
                budget_entry.grid(row=0, column=3, sticky="ew", padx=(6, 0))
                alert_entry.grid_configure(columnspan=1)
            else:
                budget_label.grid_remove()
                budget_entry.grid_remove()
                alert_entry.grid_configure(columnspan=3)

        plat_combo_var.trace_add("write", _sync_budget_field)
        _sync_budget_field()

        alert_enabled_var = tk.BooleanVar(value=bool(api.get("alert_enabled", True)) if is_edit else True)
        ttk.Checkbutton(acct_frame, text=T("alert_enabled_label", lang),
                        variable=alert_enabled_var).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        widget_var = tk.BooleanVar(value=bool(api.get("show_in_widget", True)) if is_edit else True)
        ttk.Checkbutton(acct_frame, text=T("show_in_widget_label", lang),
                        variable=widget_var).grid(row=1, column=2, columnspan=2, sticky="w", padx=(6, 0), pady=(8, 0))
        acct_hint = ttk.Label(acct_frame, text=T("alert_threshold_hint", lang),
                              foreground="#888", font=("Segoe UI", 8), justify="left", wraplength=430)
        acct_hint.grid(row=2, column=0, columnspan=4, sticky="w", pady=(4, 0))
        acct_frame.bind("<Configure>", lambda e: acct_hint.configure(wraplength=max(200, e.width - 4)))

        # Action bar
        btn_frame = ttk.Frame(top)
        btn_frame.pack(fill="x", side="bottom", padx=14, pady=(8, 12))
        btn_frame.columnconfigure(1, weight=1)
        test_status = tk.StringVar(value="")
        test_btn = ttk.Button(btn_frame, text=T("key_test_btn", lang))
        test_btn.grid(row=0, column=0, sticky="w")
        test_status_lbl = ttk.Label(btn_frame, textvariable=test_status, foreground="#666", justify="left")
        test_status_lbl.grid(row=0, column=1, sticky="w", padx=(8, 8))

        def _test():
            plat = plat_map.get(plat_combo_var.get(), all_plat[0].key)
            key = _clean_key(cred_var.get())
            if not key and is_edit:
                key = read_api_key_for_id(api_id)
            if not key:
                inline_err.set(T("warn_no_key", lang))
                return
            if _check_inline_dup():
                return
            mode_for_test = api.get("mode", "payg") if is_edit else (
                get_platform(plat).default_mode if get_platform(plat) else "payg")
            proxy = self.app.config.get("http_proxy", "") if self.app.config.get("proxy_enabled") else ""
            test_btn.configure(state="disabled")
            test_status.set(T("key_test_running", lang))
            result = {}

            def _run():
                from src.platforms.key_test import test_key
                result["value"] = test_key(plat, mode_for_test, key, proxy)
            threading.Thread(target=_run, daemon=True).start()

            def _poll():
                if "value" not in result:
                    try:
                        top.after(100, _poll)
                    except Exception:
                        pass
                    return
                ok, detail = result["value"]
                try:
                    test_status.set(T("key_test_ok", lang, detail=detail) if ok
                                    else T("key_test_fail", lang, error=detail))
                    test_btn.configure(state="normal")
                except Exception:
                    pass
            top.after(100, _poll)

        test_btn.configure(command=_test)

        def _save():
            plat = plat_map.get(plat_combo_var.get(), all_plat[0].key)
            pmeta = get_platform(plat)
            kind = api.get("mode", "payg") if is_edit else (pmeta.default_mode if pmeta else "payg")
            name = name_var.get().strip()
            try:
                alert_threshold = float(alert_var.get() or 0) if alert_custom_var.get() else 0.0
                monthly_budget = max(0.0, float(budget_var.get() or 0)) if kind == "payg" else 0.0
            except ValueError:
                inline_err.set(T("validate_number", lang))
                return
            if alert_custom_var.get() and alert_threshold <= 0:
                messagebox.showwarning(
                    T("warn_title", lang),
                    T("alert_threshold_invalid", lang),
                    parent=top,
                )
                return

            bd_raw = billing_day_var.get().strip()
            billing_day = None
            if kind == "package" and bd_raw:
                try:
                    parsed_bd = int(bd_raw)
                except ValueError:
                    inline_err.set(T("billing_day_error", lang))
                    return
                if not (1 <= parsed_bd <= 31):
                    inline_err.set(T("billing_day_error", lang))
                    return
                billing_day = parsed_bd

            key = _clean_key(cred_var.get())
            if _check_inline_dup():
                return
            if mode == "add":
                if not key:
                    inline_err.set(T("warn_no_key", lang))
                    return
                create_api(
                    platform=plat,
                    name=name,
                    api_key=key,
                    billing_period=billing_period_var.get(),
                    billing_day=billing_day,
                    alert_threshold=alert_threshold,
                    monthly_budget=monthly_budget,
                    alert_enabled=alert_enabled_var.get(),
                    show_in_widget=widget_var.get(),
                )
            else:
                update_api(
                    api_id,
                    name=name,
                    api_key=key,
                    billing_period=billing_period_var.get(),
                    billing_day=billing_day,
                    alert_threshold=alert_threshold,
                    monthly_budget=monthly_budget,
                    alert_enabled=alert_enabled_var.get(),
                    show_in_widget=widget_var.get(),
                )
            self.app.config = load_config()
            self._bump_revision()
            try:
                if hasattr(self.app, "_rebuild_menu") and self.app.icon:
                    self.app.icon.menu = self.app._rebuild_menu()
            except Exception:
                pass
            self.refresh()
            try:
                if hasattr(self.app, "_main_window") and self.app._main_window:
                    hist = self.app._main_window._tabs.get("history")
                    if hist and hasattr(hist, "refresh_api_selector"):
                        hist.refresh_api_selector()
            except Exception:
                pass
            top.destroy()

        ttk.Button(btn_frame, text=T("save", lang), command=_save).grid(row=0, column=3, sticky="e")
        ttk.Button(btn_frame, text=T("cancel", lang), command=top.destroy).grid(row=0, column=2, sticky="e", padx=(0, 5))
        top.bind("<Return>", lambda _e: _save())
        top.bind("<Escape>", lambda _e: top.destroy())

        # Size from the content itself and centre, instead of a fixed box that
        # clipped whatever did not fit the guessed height. Switching the
        # platform or showing an inline error can change height, so re-fit.
        def _fit_window(*_a):
            top.update_idletasks()
            floor = round(290 * top.winfo_fpixels("1i") / 96.0)
            w = max(floor, top.winfo_reqwidth())
            h = top.winfo_reqheight()
            top.geometry(f"{w}x{h}")
            top.update_idletasks()
            sw, sh = top.winfo_screenwidth(), top.winfo_screenheight()
            top.geometry(f"+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2)}")

        plat_combo_var.trace_add("write", lambda *_a: top.after_idle(_fit_window))
        inline_err.trace_add("write", lambda *_a: top.after_idle(_fit_window))
        _fit_window()
        top.after_idle(_fit_window)
        if is_edit:
            name_entry.focus_set()
        else:
            plat_combo.focus_set()
