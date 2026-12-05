"""
netmon.ui_scaffold
──────────────────────
Generic UI scaffolding shared by every tab: responsive resize handling, the treeview/ttk style, and small widget-building helpers (_card, _section_title, _treeview, ...).

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class UIScaffoldMixin:
    def _fit_window_to_screen(self):
        """Clamp the initial window and minsize to the real monitor work-area.

        Uses winfo_screenwidth/height (logical px, already DPI-scaled by the
        OS) minus a small margin for the taskbar/window frame, so on a
        1366x768 laptop the app opens fully visible instead of being cut off.
        """
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            max_w, max_h = max(sw - 24, 900), max(sh - 96, 600)
            # Baseline design size, scaled down proportionally when needed.
            w, h = min(1680, max_w), min(980, max_h)
            self.geometry(f"{w}x{h}")
            # Minsize adapts to the screen too — never larger than the work area.
            min_w, min_h = min(1400, max_w), min(860, max_h)
            self.minsize(min_w, min_h)
        except Exception:
            self.geometry("1680x980")
            self.minsize(1400, 860)

    def _clamp_geometry(self, geo: str) -> str | None:
        """Clamp a window geometry read back from the settings file to the
        screen we are actually running on.

        Without this, restoring a layout saved on a large monitor (or with the
        second monitor unplugged) re-opens the window larger than, or fully
        off, the current screen — undoing _fit_window_to_screen(). Returns None
        when the string can't be parsed, so the caller keeps what it already
        has.
        """
        match = re.match(r"^(\d+)x(\d+)(?:([+-]-?\d+)([+-]-?\d+))?$", (geo or "").strip())
        if not match:
            return None
        try:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w = min(int(match.group(1)), max(sw - 24, 900))
            h = min(int(match.group(2)), max(sh - 96, 600))
            if match.group(3) is None or match.group(4) is None:
                return f"{w}x{h}"
            # Tk geometry: a negative offset is measured from the right/bottom
            # edge of the screen, so convert to an absolute top-left corner.
            x = int(match.group(3))
            y = int(match.group(4))
            x = x if x >= 0 else sw + x - w
            y = y if y >= 0 else sh + y - h
            x = max(0, min(x, sw - w))
            y = max(0, min(y, sh - h))
            return f"{w}x{h}+{x}+{y}"
        except Exception as exc:
            log.debug("geometry clamp failed for %r: %s", geo, exc)
            return None

    def _register_responsive(self):
        """Collect every Treeview + attach the shared window-resize plumbing."""
        self._responsive_tvs: list[ttk.Treeview] = []
        self._last_tv_heights: dict[int, int] = {}
        self._resize_job = None
        self._tabs_mode = None  # None | "compact" | "mini"
        self._tabs_full_width: int | None = None  # full-label strip width, measured once
        self._last_win_size = (0, 0)
        # Redraw all tables and charts whenever the window changes size.
        self.bind("<Configure>", self._on_window_configure, add="+")
        self.bind("<Map>", self._on_window_map, add="+")

    def _on_window_map(self, _event=None):
        """First paint / deiconify: fit everything once the layout is real.

        NOTE: <Map> fires far more often than once (some window managers
        re-map the window on every layout shift), and each fire schedules a
        refit — which re-layouts and can re-fire <Map>, an infinite loop.
        So the very first Map (the initial show) does the refit and this
        handler then becomes a permanent no-op; tray show/hide and every
        resize are already covered by <Configure>."""
        if getattr(self, "_map_done", False):
            return
        self._map_done = True
        self.after(60, self._refit_all)

    def _on_window_configure(self, event=None):
        """Debounced window resize → refit tables, charts and tab strip.

        A long *trailing* debounce (160 ms) is the key to lag-free dragging:
        while the user is actively resizing, the native window/child grid
        follows the mouse by itself, and we only run the (comparatively
        expensive) refit once the drag pauses — never continuously mid-drag.

        The size guard is critical: child layouts (e.g. reconfiguring a
        Treeview's row count) re-fire root <Configure> events at the same
        window size, and without this guard they would reschedule the refit
        forever in a busy loop."""
        if event is not None and getattr(event, "widget", None) is not self:
            return  # ignore child <Configure> storms
        try:
            w, h = self.winfo_width(), self.winfo_height()
            if (w, h) == self._last_win_size:
                return  # same size — nothing to refit
            self._last_win_size = (w, h)
        except Exception:
            pass
        if self._resize_job is not None:
            try:
                self.after_cancel(self._resize_job)
            except Exception:
                pass
        self._resize_job = self.after(160, self._refit_all)

    def _refit_all(self):
        """Recompute table heights, figure sizes and tab labels for the
        current window size. Runs debounced on the main thread."""
        self._resize_job = None
        if not self.running or not self.winfo_exists():
            return
        try:
            self._fit_treeviews()
            self._fit_figures()
            self._apply_tabs_mode()
        except Exception as exc:
            log.debug("refit_all: %s", exc)

    # ── Tables: stretch to fill their card instead of a fixed row count ──
    def _fit_treeviews(self):
        for tv in getattr(self, "_responsive_tvs", []):
            try:
                if not tv.winfo_exists():
                    continue
                parent = tv.master
                avail = parent.winfo_height()
                if avail <= 0:
                    continue
                # Subtract rows above the table inside the same parent card
                # (section title / header bar / log box etc).
                top = 0
                for child in parent.winfo_children():
                    if child is tv:
                        break
                    try:
                        top += child.winfo_height()
                    except Exception:
                        pass
                avail -= top + 24  # table padding (padx/pady margins)
                row_h = 34  # must match the Treeview rowheight style
                rows = max(4, int(avail // row_h))
                key = id(tv)
                if self._last_tv_heights.get(key) != rows:
                    self._last_tv_heights[key] = rows
                    tv.configure(height=rows)
            except Exception:
                continue

    # ── Charts: resize the matplotlib figures with the window ────────────
    def _fit_figures(self):
        """Re-target the charts to the pixels their Tk canvases were
        allocated by the grid.

        forward=False is essential: it resizes the Figure only, never the
        Tk widget's requested size, so no <Configure> event is re-fired and
        the resize settles in a single pass (no oscillation)."""
        for fig, canvas in (
            (getattr(self, "fig", None), getattr(self, "canvas_bw", None)),
            (getattr(self, "hist_fig", None), getattr(self, "hist_canvas", None)),
        ):
            if fig is None or canvas is None:
                continue
            try:
                tk_w = canvas.get_tk_widget()
                if not tk_w.winfo_exists():
                    continue
                w, h = tk_w.winfo_width(), tk_w.winfo_height()
                if w <= 60 or h <= 60:
                    continue
                fw, fh = fig.get_size_inches()
                if abs(fw * fig.dpi - w) <= 12 and abs(fh * fig.dpi - h) <= 12:
                    continue  # already matches — no-op
                fig.set_size_inches(w / fig.dpi, h / fig.dpi, forward=False)
                # No tight_layout() here: it is by far the most expensive
                # part of a resize refit, and the axes already have explicit
                # margins (subplots_adjust), so they scale proportionally on
                # their own. The actual render happens on idle via draw_idle.
                canvas.draw_idle()
            except Exception as exc:
                log.debug("fit_figure: %s", exc)

    # ── Tab strip: shrink labels + font so every tab stays visible ───────
    _TAB_COMPACT = {
        "🖥  Dashboard": "Dashboard",
        "📈  History": "History",
        "📊  Adapters": "Adapters",
        "⚡  Speed Test": "Speed",
        "🗺  Geo-IP": "Geo-IP",
        "📡  Ping Monitor": "Ping",
        "🛡  Port Scanner": "Scan",
        "🔍  DNS Tools": "DNS",
        "🔧  Set DNS": "Set DNS",
        "🔎  IP Scanner": "IP Scan",
        "🚀  Game Boost": "Boost",
        "🎮  Game Servers": "Servers",
        "🛡️  Firewall": "Firewall",
        "🤖  Automation": "Auto",
        "📦  Packet Capture": "Capture",
        "⚙️  Config Dump": "Config",
        "❓  Help": "Help",
    }
    # reverse: compact name -> full (canonical) name
    _TAB_FULL = {v: k for k, v in _TAB_COMPACT.items()}

    def _apply_tabs_mode(self):
        """Auto-shorten tab labels / shrink the strip font when the window is
        too narrow for all 15 tabs, so none of them ever get clipped.

        Canonical tab names are always the FULL labels; in compact/mini mode
        the labels are renamed (and renamed back when space returns), so the
        settings "last tab" restore keeps working at any size."""
        if not hasattr(self, "tabs"):
            return
        # Wait until the window is actually mapped — during startup the
        # tabview can report tiny dimensions and would compact prematurely.
        try:
            if not self.winfo_viewable():
                return
        except Exception:
            return
        try:
            avail = self.tabs.winfo_width() - 20
            # The tabview can briefly report a tiny width right after the
            # first paint (before its layout settles) even on a wide window —
            # compacting then renames every tab and later re-renames them,
            # flashing compact labels at startup. The strip can never
            # legitimately be this narrow (the window minsize is far larger),
            # so treat it as "layout not ready" and wait for a later pass.
            if avail < 400:
                return
            buttons = self.tabs._segmented_button._buttons_dict.values()
            # Measure the FULL-label strip width once — the tabs always carry
            # their canonical labels on the first pass (renames only happen
            # inside this function). Using a stable full width keeps the mode
            # decision correct in every direction: previously the estimate
            # compared already-shrunk widths as if they were full, so shrinking
            # further flipped mini -> compact (wider!) and overflowed again.
            if self._tabs_full_width is None:
                try:
                    self._tabs_full_width = sum(b.winfo_reqwidth() for b in buttons)
                except Exception:
                    self._tabs_full_width = 0
            if self._tabs_full_width > 0:
                full_w = self._tabs_full_width
            else:
                full_w = sum(b.winfo_reqwidth() for b in buttons)
            compact_w = full_w * 0.72  # measured ≈ 0.72x at font 13
            mini_w = full_w * 0.60     # measured ≈ 0.60x at font 9 + short labels
            if mini_w <= avail:
                if full_w <= avail:
                    mode = "full"
                elif compact_w <= avail:
                    mode = "compact"
                else:
                    mode = "mini"
            else:
                mode = "mini"  # even mini overflows — keep the smallest labels
            if mode != self._tabs_mode:
                self._tabs_mode = mode
                font_size = 9 if mode == "mini" else 13
                # Current tab names (may already be compact from an earlier pass).
                current = list(self.tabs._name_list)
                for name in current:
                    if mode == "full":
                        target = self._TAB_FULL.get(name, name)
                    else:
                        target = self._TAB_COMPACT.get(name, name)
                    if target != name and target not in self.tabs._name_list:
                        self.tabs.rename(name, target)
                self.tabs._segmented_button.configure(font=ctk.CTkFont(size=font_size))
                # CRITICAL: CTkTabview.rename() leaves _current_name pointing
                # at the OLD label. If the currently-selected tab was renamed
                # (which is exactly what happens on low-resolution startup),
                # every click then dies with KeyError inside the click
                # callback — the whole tab bar stops working. Re-assert the
                # selection under its new name to keep _current_name in sync.
                try:
                    cur = self.tabs._current_name
                    mapped = self._TAB_COMPACT.get(cur) or self._TAB_FULL.get(cur) or cur
                    if mapped in self.tabs._tab_dict:
                        self.tabs.set(mapped)
                except Exception:
                    pass
        except Exception as exc:
            log.debug("tabs mode: %s", exc)

    def _build_treeview_style(self):
        self.tv_style = ttk.Style()
        self.tv_style.theme_use("clam")
        self._apply_tv_style()

    def _apply_tv_style(self):
        dark = ctk.get_appearance_mode() == "Dark"
        bg = BG_CARD[1] if dark else BG_CARD[0]
        fg = TEXT_PRIMARY[1] if dark else TEXT_PRIMARY[0]
        hbg = BORDER[1] if dark else BORDER[0]
        hfg = NEON_CYAN
        zb = BG_CARD[1] if dark else BG_CARD[0]
        self.tv_style.configure(
            "Treeview",
            background=bg,
            fieldbackground=bg,
            foreground=fg,
            rowheight=34,
            borderwidth=0,
            font=(mono_family(), 13),
        )
        self.tv_style.configure(
            "Treeview.Heading",
            background=hbg,
            foreground=hfg,
            relief="flat",
            borderwidth=0,
            font=(ui_family(), 12, "bold"),
        )
        self.tv_style.map(
            "Treeview",
            background=[("selected", BORDER[1] if dark else BORDER[0])],
            foreground=[("selected", hfg)],
        )
        # NOTE: DNS-test result tags ("ok"/"timeout"/"error") are configured
        # on the Treeview widget itself in _build_dns(). Configuring them here
        # via self.tv_style.configure(...) would only create a bogus ttk style
        # named "ok" and never color the actual rows.
        self._tv_zebra_bg = zb

    # ════════════════════════════════════════════════════════════════════════
    #  UI SKELETON
    # ════════════════════════════════════════════════════════════════════════
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=0)
        self.grid_rowconfigure(1, weight=1)

        # ── Header ──────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(
            self,
            height=72,
            fg_color=BG_HEADER,
            corner_radius=0,
            border_width=1,
            border_color=BORDER,
        )
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            hdr,
            text=f"◈ NETWORK MONITOR  V{APP_VERSION}",
            font=ctk.CTkFont(family=ui_family(), size=18, weight="bold"),
            text_color=(("#1A45CC"), NEON_CYAN),
        ).grid(row=0, column=0, padx=24, pady=18, sticky="w")

        strip = ctk.CTkFrame(hdr, fg_color="transparent")
        strip.grid(row=0, column=1)
        self.lbl_status = ctk.CTkLabel(
            strip,
            text="◉ LIVE",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=NEON_GREEN,
        )
        self.lbl_status.pack(side="left", padx=10)
        self.lbl_alert = ctk.CTkLabel(
            strip,
            text="",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=NEON_PINK,
        )
        self.lbl_alert.pack(side="left", padx=10)
        self.lbl_global = ctk.CTkLabel(
            strip,
            text="🌍 Global: -- ms",
            font=ctk.CTkFont(size=15),
            text_color=NEON_CYAN,
        )
        self.lbl_global.pack(side="left", padx=8)
        self.lbl_iran = ctk.CTkLabel(
            strip,
            text="🌐 Iran: -- ms",
            font=ctk.CTkFont(size=15),
            text_color=NEON_GREEN,
        )
        self.lbl_iran.pack(side="left", padx=8)
        self.lbl_myip = ctk.CTkLabel(
            strip, text="IP: ...", font=ctk.CTkFont(size=15), text_color=TEXT_PRIMARY
        )
        self.lbl_myip.pack(side="left", padx=8)
        self.lbl_uptime = ctk.CTkLabel(
            strip, text="⏱ 00:00:00", font=ctk.CTkFont(size=15), text_color=TEXT_PRIMARY
        )
        self.lbl_uptime.pack(side="left", padx=8)

        btn_f = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_f.grid(row=0, column=2, padx=18, pady=18, sticky="e")
        _bs = dict(
            width=88,
            height=30,
            corner_radius=7,
            font=ctk.CTkFont(size=14, weight="bold"),
        )
        # Kept on self: the Export menu anchors itself under this button.
        self.btn_export = ctk.CTkButton(
            btn_f,
            text="📥 Export",
            fg_color=("#065F46", "#065F46"),
            text_color=NEON_GREEN,
            command=self.export_csv,
            **_bs,
        )
        self.btn_export.pack(side="left", padx=3)
        ctk.CTkButton(
            btn_f,
            text="🔄 Refresh",
            fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
            command=self.force_refresh,
            **_bs,
        ).pack(side="left", padx=3)
        self.btn_pause = ctk.CTkButton(
            btn_f,
            text="⏸ Pause",
            fg_color=("#7F1D1D", "#7F1D1D"),
            text_color="#FCA5A5",
            command=self.toggle_pause,
            **_bs,
        )
        self.btn_pause.pack(side="left", padx=3)
        ctk.CTkButton(
            btn_f,
            text="🌓 Theme",
            fg_color=(NEON_BLUE, NEON_BLUE),
            text_color="#FFFFFF",
            command=self.toggle_theme,
            **_bs,
        ).pack(side="left", padx=3)
        self.btn_pin = ctk.CTkButton(
            btn_f,
            text="📌 Pin",
            fg_color=BG_CARD,
            text_color=TEXT_PRIMARY,
            command=self._toggle_pin,
            **_bs,
        )
        self.btn_pin.pack(side="left", padx=3)

        # ── Tabs ─────────────────────────────────────────────────────────
        wrap = ctk.CTkFrame(self, fg_color="transparent")
        wrap.grid(row=1, column=0, sticky="nsew", padx=8, pady=6)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(0, weight=1)

        self.tabs = ctk.CTkTabview(
            wrap,
            segmented_button_selected_color=NEON_CYAN,
            segmented_button_selected_hover_color="#00B8CC",
            segmented_button_unselected_color=BG_SIDEBAR,
            text_color=TEXT_PRIMARY,
            fg_color=BG_ROOT,
            corner_radius=14,
        )
        self.tabs.grid(row=0, column=0, sticky="nsew")

        self.t_dash = self.tabs.add("🖥  Dashboard")
        self.t_history = self.tabs.add("📈  History")
        self.t_specs = self.tabs.add("📊  Adapters")
        self.t_speed = self.tabs.add("⚡  Speed Test")
        self.t_geo = self.tabs.add("🗺  Geo-IP")
        self.t_ping = self.tabs.add("📡  Ping Monitor")
        self.t_scan = self.tabs.add("🛡  Port Scanner")
        self.t_dns = self.tabs.add("🔍  DNS Tools")
        # Privileged sections are not merely disabled: keeping them out of
        # the tab list prevents confusing dead-end controls in standard mode.
        # DNS Tools remains available for read-only lookup/testing.
        self.t_setter = (
            self.tabs.add("🔧  Set DNS") if self.is_admin_mode else None
        )
        self.t_ipscan = self.tabs.add("🔎  IP Scanner")
        self.t_qos = (
            self.tabs.add("🚀  Game Boost") if self.is_admin_mode else None
        )
        self.t_games = self.tabs.add("🎮  Game Servers")
        self.t_fw = self.tabs.add("🛡️  Firewall") if self.is_admin_mode else None
        self.t_auto = (
            self.tabs.add("🤖  Automation") if self.is_admin_mode else None
        )
        self.t_capture = (
            self.tabs.add("📦  Packet Capture") if self.is_admin_mode else None
        )
        self.t_config = self.tabs.add("⚙️  Config Dump")
        self.t_sec = self.tabs.add("🔐  Security")
        self.t_help = self.tabs.add("❓  Help")

        self._build_dashboard()
        self._build_history()
        self._build_network_specs()
        self._build_speedtest()
        self._build_geoipx()
        self._build_ping_monitor()
        self._build_port_scanner()
        self._build_dns()
        if self.is_admin_mode:
            self._build_dns_setter()
        self._build_ip_scanner()
        if self.is_admin_mode:
            self._build_qos()
        self._build_game_servers()
        if self.is_admin_mode:
            self._build_firewall()
            self._build_automation()
            self._build_packet_capture()
        self._build_network_config()
        self._build_security()
        self._build_help()

    # ════════════════════════════════════════════════════════════════════════
    #  SHARED WIDGET FACTORY — یه نسخه واحد بدون تکرار
    # ════════════════════════════════════════════════════════════════════════
    def _card(
        self,
        parent,
        row=0,
        col=0,
        padx: int | tuple = 4,
        pady: int | tuple = 4,
        colspan=1,
        rowspan=1,
    ) -> ctk.CTkFrame:
        """Create a styled card frame and grid it."""
        f = ctk.CTkFrame(
            parent,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=1,
            border_color=BORDER,
        )
        f.grid(
            row=row,
            column=col,
            sticky="nsew",
            padx=padx,
            pady=pady,
            columnspan=colspan,
            rowspan=rowspan,
        )
        f.grid_columnconfigure(0, weight=1)
        return f

    def _section_title(self, parent, text, color, row=0, col=0, colspan=1):
        ctk.CTkLabel(
            parent,
            text=text,
            font=ctk.CTkFont(family=ui_family(), size=15, weight="bold"),
            text_color=color,
        ).grid(row=row, column=col, columnspan=colspan, pady=(10, 4))

    def _section_title_inline(self, parent, text, color):
        ctk.CTkLabel(
            parent,
            text=text,
            font=ctk.CTkFont(family=ui_family(), size=15, weight="bold"),
            text_color=color,
        ).pack(side="left")

    def _treeview(self, parent, cols, widths, row) -> ttk.Treeview:
        tv = ttk.Treeview(parent, columns=cols, show="headings")
        for c, w in zip(cols, widths):
            tv.heading(c, text=c)
            tv.column(c, width=w, anchor="center")
        tv.grid(row=row, column=0, sticky="nsew", padx=14, pady=(2, 12))
        # Register for responsive row-count refitting on window resize.
        if hasattr(self, "_responsive_tvs"):
            self._responsive_tvs.append(tv)
        return tv

    def _card_heading(self, parent, text):
        ctk.CTkLabel(
            parent,
            text=text,
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=14, pady=(12, 5))
        ctk.CTkFrame(parent, height=1, fg_color=BORDER).pack(
            fill="x", padx=14, pady=(0, 8)
        )

    def _geo_fields(self, parent, names: list[str]) -> dict:
        fields = {}
        for n in names:
            f = ctk.CTkFrame(parent, fg_color="transparent")
            f.pack(fill="x", padx=14, pady=5)
            ctk.CTkLabel(
                f, text=n, font=ctk.CTkFont(size=13), text_color=TEXT_MUTED
            ).pack(anchor="w")
            lbl = ctk.CTkLabel(
                f,
                text="—",
                font=ctk.CTkFont(family=ui_family(), size=15, weight="bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
                justify="left",
            )
            lbl.pack(anchor="w", fill="x")
            fields[n] = lbl
        return fields

    @staticmethod
    def _log_write(tb: ctk.CTkTextbox, text: str):
        """Append text to a textbox (must be called on main thread)."""
        tb.configure(state="normal")
        tb.insert("end", text)
        tb.see("end")
        tb.configure(state="disabled")

    def _log(self, tb: ctk.CTkTextbox, text: str):
        """Thread-safe log append."""
        self.after(0, lambda: self._log_write(tb, text))

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 1 — DASHBOARD
    # ════════════════════════════════════════════════════════════════════════
