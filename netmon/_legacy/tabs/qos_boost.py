"""
netmon.tabs.qos_boost
────────────────────
Game Boost tab: per-app QoS/DSCP tagging, CPU/IO priority, power plan, RAM trim and game-server ping.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *

# Windows background hosts that are never what the user wants to boost. Only
# used together with "lives in the Windows folder", so an app with the same
# file name that the user installed elsewhere still shows up.
_QOS_BG_HOSTS = {
    "runtimebroker.exe", "dllhost.exe", "sihost.exe", "ctfmon.exe",
    "backgroundtaskhost.exe", "searchindexer.exe", "searchapp.exe",
    "textinputhost.exe", "startmenuexperiencehost.exe",
    "shellexperiencehost.exe", "securityhealthservice.exe",
    "securityhealthsystray.exe", "wmiprvse.exe", "audiodg.exe",
    "fontdrvhost.exe", "systemsettings.exe", "useroobebroker.exe",
}


class QosBoostMixin:
    def _build_qos(self):  # Rewritten for Tasks 1 & 3
        t = self.t_qos
        if not IS_WINDOWS:
            ctk.CTkLabel(
                t,
                text="\n\nGame Boost (QoS) is only available on Windows.",
                font=ctk.CTkFont(size=14),
            ).pack(pady=20, padx=20)
            return

        t.grid_columnconfigure((0, 1), weight=1, uniform="qos")
        t.grid_rowconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=0)

        # --- Left Panel: Running Applications ---
        left_panel = self._card(t, row=0, col=0, padx=(8, 4), pady=8)
        left_panel.grid_rowconfigure(4, weight=1)

        header_left = ctk.CTkFrame(left_panel, fg_color="transparent")
        header_left.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 4))
        self._section_title_inline(header_left, "🔎 RUNNING APPLICATIONS", NEON_CYAN)
        # How many apps the scan found / how many the search matched.
        self.qos_apps_count = ctk.CTkLabel(
            header_left,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self.qos_apps_count.pack(side="left", padx=(10, 0))
        btn_frame_left = ctk.CTkFrame(header_left, fg_color="transparent")
        btn_frame_left.pack(side="right")
        ctk.CTkButton(
            btn_frame_left,
            text="ℹ️ Info",
            width=70,
            height=26,
            fg_color=BG_CARD,
            text_color=NEON_CYAN,
            command=self._qos_show_help,
        ).pack(side="left", padx=(0, 5))
        ctk.CTkButton(
            btn_frame_left,
            text="Browse...",
            width=80,
            height=26,
            command=self._qos_browse_for_app,
        ).pack(side="left", padx=(0, 5))
        ctk.CTkButton(
            btn_frame_left,
            text="Refresh",
            width=80,
            height=26,
            command=self._qos_refresh_apps_list,
        ).pack(side="left")

        # Search/filter box for the running-applications list
        self.qos_search_var = ctk.StringVar()
        self.qos_search_var.trace_add("write", self._qos_on_search_changed)
        search_entry = ctk.CTkEntry(
            left_panel,
            placeholder_text="🔍 Search running applications...",
            textvariable=self.qos_search_var,
            height=30,
        )
        search_entry.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        # Auto-detect known games: a small row to add a custom game exe name
        # so the app recognizes it the moment it launches.
        game_row = ctk.CTkFrame(left_panel, fg_color="transparent")
        game_row.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 6))
        game_row.grid_columnconfigure(0, weight=1)
        self.qos_game_name_var = ctk.StringVar()
        ctk.CTkEntry(
            game_row,
            textvariable=self.qos_game_name_var,
            placeholder_text="🎮 نام فایل بازی (مثلاً: mygame.exe)",
            height=30,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))
        ctk.CTkButton(
            game_row,
            text="➕ Add Game",
            width=96,
            height=30,
            fg_color=NEON_GREEN,
            hover_color="#00B85A",
            text_color="#000",
            command=self._qos_add_custom_game,
        ).grid(row=0, column=1)
        hint_row = ctk.CTkFrame(left_panel, fg_color="transparent")
        hint_row.grid(row=3, column=0, sticky="ew", padx=14, pady=(0, 6))
        hint_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hint_row,
            text="بازی‌های شناخته‌شده خودکار تشخیص داده می‌شوند",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            justify="left",
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        # Scope the long process list down to games with one click.
        self.qos_games_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            hint_row,
            text="فقط بازی‌ها",
            variable=self.qos_games_only_var,
            font=ctk.CTkFont(size=12),
            checkbox_width=18,
            checkbox_height=18,
            command=self._qos_on_search_changed,
        ).grid(row=0, column=1, sticky="e")

        self.qos_running_apps_frame = ctk.CTkScrollableFrame(
            left_panel, fg_color=BG_HEADER, corner_radius=8
        )
        self.qos_running_apps_frame.grid(
            row=4, column=0, sticky="nsew", padx=12, pady=(0, 12)
        )
        self.qos_running_apps_frame.grid_columnconfigure(0, weight=1)

        # --- Right Panel: Managed Applications ---
        right_panel = self._card(t, row=0, col=1, padx=(4, 8), pady=8)
        right_panel.grid_rowconfigure(1, weight=1)
        self._section_title(right_panel, "🛡️ MANAGED APPLICATIONS", NEON_AMBER, row=0)

        self.qos_managed_apps_frame = ctk.CTkScrollableFrame(
            right_panel, fg_color=BG_HEADER, corner_radius=8
        )
        self.qos_managed_apps_frame.grid(
            row=1, column=0, sticky="nsew", padx=12, pady=(4, 12)
        )
        self.qos_managed_apps_frame.grid_columnconfigure(0, weight=1)

        self._qos_refresh_apps_list()
        self.after(1000, self._qos_refresh_managed_status)
        self._build_system_boost_panel(t)

    def _build_system_boost_panel(self, parent):
        """Power Plan + RAM Trim + I/O Priority controls (Windows)."""
        boost = self._card(parent, row=1, col=0, colspan=2, padx=8, pady=(0, 8))
        boost.grid_columnconfigure((0, 1, 2), weight=1, uniform="sb")

        self._section_title(boost, "\u26a1 SYSTEM BOOST", NEON_AMBER, row=0, colspan=3)

        if not IS_WINDOWS:
            ctk.CTkLabel(
                boost,
                text="System Boost (Power Plan / RAM / I/O) is Windows-only.",
                text_color=TEXT_MUTED,
            ).grid(row=1, column=0, columnspan=3, padx=14, pady=12)
            return

        # ── Power Plan ──
        pp = ctk.CTkFrame(boost, fg_color=BG_HEADER, corner_radius=10)
        pp.grid(row=1, column=0, sticky="nsew", padx=(12, 6), pady=(4, 12))
        pp.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            pp, text="\U0001f50b Power Plan", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(8, 4))
        self.lbl_power_plan = ctk.CTkLabel(
            pp, text="Current: \u2026", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        )
        self.lbl_power_plan.pack(anchor="w", padx=10, pady=(0, 6))

        self._power_plan_map = win_list_power_plans()
        combo_values = sorted(self._power_plan_map.keys()) or list(POWER_PLAN_GUIDS.keys())
        for known in POWER_PLAN_GUIDS:
            if not any(known.lower() in v.lower() for v in combo_values):
                combo_values.append(f"{known} (hidden)")
        self.power_plan_var = ctk.StringVar(value=combo_values[0])
        self.cmb_power_plan = ctk.CTkComboBox(
            pp, variable=self.power_plan_var, values=combo_values, height=30
        )
        self.cmb_power_plan.pack(fill="x", padx=10, pady=4)

        pp_btns = ctk.CTkFrame(pp, fg_color="transparent")
        pp_btns.pack(fill="x", padx=10, pady=(4, 2))
        ctk.CTkButton(
            pp_btns, text="Apply", width=62, height=28, fg_color=NEON_BLUE,
            command=self._boost_apply_power_plan,
        ).pack(side="left", padx=(0, 4))
        ctk.CTkButton(
            pp_btns, text="Save", width=62, height=28,
            command=self._boost_save_power_plan,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            pp_btns, text="Restore", width=70, height=28, fg_color=NEON_AMBER,
            command=self._boost_restore_power_plan,
        ).pack(side="left", padx=4)
        ctk.CTkButton(
            pp_btns, text="\u27f3", width=32, height=28,
            command=self._boost_reload_power_plans,
        ).pack(side="left", padx=(4, 0))
        self.restore_plan_exit_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            pp, text="Auto-restore saved plan on exit",
            variable=self.restore_plan_exit_var,
            command=lambda: setattr(
                self, "_restore_power_plan_on_exit", self.restore_plan_exit_var.get()
            ),
        ).pack(anchor="w", padx=10, pady=(4, 10))
        self.after(500, self._boost_refresh_power_plan_label)

        # ── RAM Trim ──
        ram = ctk.CTkFrame(boost, fg_color=BG_HEADER, corner_radius=10)
        ram.grid(row=1, column=1, sticky="nsew", padx=6, pady=(4, 12))
        ctk.CTkLabel(
            ram, text="\U0001f9f9 RAM Trim", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(8, 4))
        ctk.CTkLabel(
            ram,
            text="Empty working sets to free standby memory.",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=10, pady=(0, 4))
        self.lbl_ram_usage = ctk.CTkLabel(
            ram, text="RAM: \u2014", font=ctk.CTkFont(family=mono_family(), size=12),
            text_color=NEON_CYAN
        )
        self.lbl_ram_usage.pack(anchor="w", padx=10)
        self.lbl_ram_trim = ctk.CTkLabel(
            ram, text="Last trim: \u2014", font=ctk.CTkFont(size=12), text_color=TEXT_MUTED
        )
        self.lbl_ram_trim.pack(anchor="w", padx=10, pady=(0, 6))
        ctk.CTkButton(
            ram, text="Trim Now", height=32, fg_color=NEON_GREEN, text_color="#000",
            command=self._boost_ram_trim_now,
        ).pack(fill="x", padx=10, pady=4)
        auto_row = ctk.CTkFrame(ram, fg_color="transparent")
        auto_row.pack(fill="x", padx=10, pady=(4, 10))
        self.auto_ram_trim_var = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(
            auto_row,
            text="Auto-trim every",
            variable=self.auto_ram_trim_var,
            command=self._boost_toggle_auto_ram_trim,
        ).pack(side="left")
        self.ram_trim_interval_var = ctk.StringVar(value="5 min")
        ctk.CTkComboBox(
            auto_row, variable=self.ram_trim_interval_var,
            values=["1 min", "5 min", "10 min", "30 min"], width=95, height=28,
            command=lambda _v=None: self._boost_toggle_auto_ram_trim(),
        ).pack(side="left", padx=6)
        self._boost_refresh_ram_label()

        # ── I/O Priority ──
        io = ctk.CTkFrame(boost, fg_color=BG_HEADER, corner_radius=10)
        io.grid(row=1, column=2, sticky="nsew", padx=(6, 12), pady=(4, 12))
        ctk.CTkLabel(
            io, text="\U0001f4be I/O Priority", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(8, 4))
        ctk.CTkLabel(
            io,
            text="Boost disk I/O + CPU priority for a process.",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).pack(anchor="w", padx=10, pady=(0, 6))
        self.io_priority_var = ctk.StringVar(value="High")
        ctk.CTkComboBox(
            io,
            variable=self.io_priority_var,
            values=["High", "Normal", "Low"],
            height=30,
        ).pack(fill="x", padx=10, pady=4)

        proc_row = ctk.CTkFrame(io, fg_color="transparent")
        proc_row.pack(fill="x", padx=10, pady=(2, 2))
        self.io_proc_var = ctk.StringVar(value="")
        self.cmb_io_proc = ctk.CTkComboBox(
            proc_row, variable=self.io_proc_var, values=[""], height=30, width=180
        )
        self.cmb_io_proc.pack(side="left", fill="x", expand=True)
        ctk.CTkButton(
            proc_row, text="\u27f3", width=32, height=30,
            command=self._boost_refresh_process_list,
        ).pack(side="left", padx=(6, 0))
        ctk.CTkButton(
            io, text="Apply to Selected Process", height=30, fg_color=NEON_BLUE,
            command=self._boost_apply_io_selected,
        ).pack(fill="x", padx=10, pady=(6, 2))
        ctk.CTkButton(
            io,
            text="Apply to All Managed",
            height=30,
            fg_color=NEON_PURPLE,
            command=self._boost_apply_io_all,
        ).pack(fill="x", padx=10, pady=(2, 4))

        # Privilege state, stated up front: raising I/O priority above normal
        # is a privileged operation on Windows, so the panel says so instead
        # of failing every attempt with "nothing was changed".
        self.lbl_io_admin = ctk.CTkLabel(
            io,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
            wraplength=190,
            justify="left",
            anchor="w",
        )
        self.lbl_io_admin.pack(fill="x", padx=10, pady=(2, 0))
        self.btn_io_elevate = ctk.CTkButton(
            io,
            text="\U0001f513 Restart as administrator",
            height=28,
            fg_color=BG_SIDEBAR,
            hover_color=BORDER,
            text_color=NEON_AMBER,
            font=ctk.CTkFont(size=12),
            command=self._boost_restart_elevated,
        )
        self.btn_io_elevate.pack(fill="x", padx=10, pady=(4, 2))

        # ── Applied-now list: shows exactly which apps were changed ──
        applied_hdr = ctk.CTkFrame(io, fg_color="transparent")
        applied_hdr.pack(fill="x", padx=10, pady=(6, 0))
        ctk.CTkLabel(
            applied_hdr,
            text="Changed now",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=NEON_GREEN,
        ).pack(side="left")
        ctk.CTkButton(
            applied_hdr,
            text="\u21a9 Restore",
            width=72,
            height=22,
            fg_color=BG_SIDEBAR,
            hover_color=BORDER,
            text_color=NEON_AMBER,
            font=ctk.CTkFont(size=11),
            command=self._io_restore_applied,
        ).pack(side="right")
        self.tv_io_applied = ttk.Treeview(
            io, columns=("app", "lvl", "time"), show="headings", height=4
        )
        for c, w, anc in (
            ("app", 128, "w"),
            ("lvl", 88, "center"),
            ("time", 72, "center"),
        ):
            self.tv_io_applied.heading(c, text=c)
            self.tv_io_applied.column(c, width=w, anchor=anc, stretch=False)
        self.lbl_io_applied_empty = ctk.CTkLabel(
            io,
            text="\u2014 none applied yet \u2014",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        # Start collapsed: the changed-now table only appears once something
        # has actually been applied (see _io_refresh_applied), so the I/O card
        # stays the same height as its neighbours instead of reserving 4 empty
        # rows and inflating the whole SYSTEM BOOST row.
        self._io_refresh_applied()
        self._boost_refresh_admin_state()
        self.after(800, self._boost_refresh_process_list)

    def _build_game_servers(self):
        """Live ping panel for game server endpoints (built-in + custom)."""
        t = self.t_games
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER
        )
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        ctrl.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(ctrl, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr,
            text="\U0001f3ae Game Server Ping Monitor",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(
            hdr,
            text="Live latency, jitter and packet loss for game/CDN endpoints",
            font=ctk.CTkFont(size=13),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))

        btn_f = ctk.CTkFrame(hdr, fg_color="transparent")
        btn_f.grid(row=0, column=1, rowspan=2, sticky="e")
        self.btn_game_ping = ctk.CTkButton(
            btn_f,
            text="\u25b6 Start",
            width=110,
            height=36,
            fg_color=NEON_GREEN,
            text_color="#000",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._toggle_game_server_ping,
        )
        self.btn_game_ping.pack(side="left", padx=4)
        ctk.CTkLabel(btn_f, text="Every", font=ctk.CTkFont(size=12),
                     text_color=TEXT_MUTED).pack(side="left", padx=(8, 2))
        self.game_ping_interval_var = ctk.StringVar(value="3s")
        ctk.CTkComboBox(
            btn_f, variable=self.game_ping_interval_var,
            values=["1s", "3s", "5s", "10s"], width=80, height=32,
        ).pack(side="left")
        ctk.CTkButton(
            btn_f, text="\u2b07 CSV", width=80, height=32, fg_color=NEON_BLUE,
            command=self._export_game_servers_csv,
        ).pack(side="left", padx=6)
        self.lbl_game_ping_status = ctk.CTkLabel(
            btn_f, text="\u25cb IDLE", font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_MUTED
        )
        self.lbl_game_ping_status.pack(side="left", padx=8)

        # ── add custom server row ──
        add = ctk.CTkFrame(ctrl, fg_color="transparent")
        add.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 12))
        self.ent_gs_host = ctk.CTkEntry(add, placeholder_text="host or IP (e.g. 1.2.3.4)",
                                        width=220, height=32)
        self.ent_gs_host.pack(side="left", padx=(0, 6))
        self.ent_gs_name = ctk.CTkEntry(add, placeholder_text="display name", width=180, height=32)
        self.ent_gs_name.pack(side="left", padx=6)
        self.ent_gs_region = ctk.CTkEntry(add, placeholder_text="region", width=100, height=32)
        self.ent_gs_region.pack(side="left", padx=6)
        ctk.CTkButton(
            add, text="\u2795 Add Server", width=130, height=32, fg_color=NEON_PURPLE,
            command=self._add_custom_game_server,
        ).pack(side="left", padx=6)
        self.lbl_gs_best = ctk.CTkLabel(
            add, text="Best: \u2014", font=ctk.CTkFont(size=12, weight="bold"),
            text_color=NEON_GREEN
        )
        self.lbl_gs_best.pack(side="right", padx=6)

        scroll = ctk.CTkScrollableFrame(t, fg_color="transparent")
        scroll.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 8))
        scroll.grid_columnconfigure(0, weight=1)
        self.game_servers_container = scroll
        self._render_game_server_cards()

    # ── custom server storage ────────────────────────────────────────────
    def _load_custom_game_servers(self) -> list[list[str]]:
        try:
            if os.path.exists(CUSTOM_GAME_SERVERS_FILE):
                with open(CUSTOM_GAME_SERVERS_FILE, encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, list):
                    return [list(x)[:3] for x in data if len(x) >= 2]
        except Exception as exc:
            log.warning("Could not load %s: %s", CUSTOM_GAME_SERVERS_FILE, exc)
        return []

    def _save_custom_game_servers(self) -> None:
        try:
            _atomic_write_json(CUSTOM_GAME_SERVERS_FILE, self.custom_game_servers)
        except Exception as exc:
            log.warning("Could not save %s: %s", CUSTOM_GAME_SERVERS_FILE, exc)

    def _all_game_servers(self) -> dict[str, list[tuple[str, str, str]]]:
        merged: dict[str, list[tuple[str, str, str]]] = {
            k: list(v) for k, v in GAME_SERVERS.items()
        }
        if self.custom_game_servers:
            merged[CUSTOM_SERVERS_CATEGORY] = [
                (row[0], row[1] if len(row) > 1 else row[0], row[2] if len(row) > 2 else "custom")
                for row in self.custom_game_servers
            ]
        return merged

    def _add_custom_game_server(self):
        host = self.ent_gs_host.get().strip()
        if not host:
            messagebox.showwarning("Game Servers", "Enter a host or IP first.")
            return
        if any(row[0] == host for row in self.custom_game_servers) or host in self.game_server_stats:
            messagebox.showinfo("Game Servers", f"{host} is already in the list.")
            return
        name = self.ent_gs_name.get().strip() or host
        region = self.ent_gs_region.get().strip() or "custom"
        self.custom_game_servers.append([host, name, region])
        self._save_custom_game_servers()
        self.ent_gs_host.delete(0, "end")
        self.ent_gs_name.delete(0, "end")
        self.ent_gs_region.delete(0, "end")
        self._init_game_server_stats()
        self._render_game_server_cards()

    def _remove_custom_game_server(self, host: str):
        self.custom_game_servers = [r for r in self.custom_game_servers if r[0] != host]
        self._save_custom_game_servers()
        self.game_server_stats.pop(host, None)
        self._init_game_server_stats()
        self._render_game_server_cards()

    def _export_game_servers_csv(self):
        path = f"game_servers_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        try:
            with open(path, "w", newline="", encoding="utf-8") as fh:
                writer = csv.writer(fh)
                writer.writerow(["host", "name", "region", "last_ms", "avg_ms",
                                 "min_ms", "max_ms", "jitter_ms", "loss_pct"])
                for host, st in self.game_server_stats.items():
                    hist = list(st["history"])
                    writer.writerow([
                        host, st["name"], st["region"],
                        f"{st['last_ms']:.1f}" if st["last_ms"] is not None else "",
                        f"{st['avg_ms']:.1f}" if st["avg_ms"] is not None else "",
                        f"{min(hist):.1f}" if hist else "",
                        f"{max(hist):.1f}" if hist else "",
                        f"{st.get('jitter') or 0:.1f}",
                        f"{self._gs_loss_pct(st):.1f}",
                    ])
            messagebox.showinfo("Export", f"Saved: {os.path.abspath(path)}")
        except Exception as exc:
            messagebox.showerror("Export", f"Failed: {exc}")

    def _render_game_server_cards(self):
        """(Re)build all server cards from built-in + custom lists."""
        if not hasattr(self, "game_servers_container"):
            return
        for w in self.game_servers_container.winfo_children():
            w.destroy()
        self.game_server_cards.clear()

        scroll = self.game_servers_container
        row_idx = 0
        for category, servers in self._all_game_servers().items():
            is_custom = category == CUSTOM_SERVERS_CATEGORY
            ctk.CTkLabel(
                scroll,
                text=category,
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=(NEON_PURPLE if is_custom else NEON_CYAN),
            ).grid(row=row_idx, column=0, sticky="w", pady=(10, 4))
            row_idx += 1
            grid = ctk.CTkFrame(scroll, fg_color="transparent")
            grid.grid(row=row_idx, column=0, sticky="ew", pady=(0, 4))
            grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="gs")
            row_idx += 1
            for i, (host, name, region) in enumerate(servers):
                card = ctk.CTkFrame(
                    grid, fg_color=BG_CARD, corner_radius=10,
                    border_width=1, border_color=BORDER
                )
                card.grid(row=i // 3, column=i % 3, sticky="nsew", padx=4, pady=4)
                top = ctk.CTkFrame(card, fg_color="transparent")
                top.pack(fill="x", padx=10, pady=(8, 0))
                ctk.CTkLabel(
                    top, text=name, font=ctk.CTkFont(size=14, weight="bold"), anchor="w"
                ).pack(side="left")
                if is_custom:
                    ctk.CTkButton(
                        top, text="\u2715", width=26, height=22, fg_color="#EF4444",
                        text_color="#FFF", command=lambda h=host: self._remove_custom_game_server(h),
                    ).pack(side="right")
                ctk.CTkLabel(
                    card,
                    text=f"{host}  \u2022  {region}",
                    font=ctk.CTkFont(size=11),
                    text_color=TEXT_MUTED,
                    anchor="w",
                ).pack(fill="x", padx=10)
                ping_lbl = ctk.CTkLabel(
                    card,
                    text="\u2014 ms",
                    font=ctk.CTkFont(family=mono_family(), size=22, weight="bold"),
                    text_color=TEXT_MUTED,
                    anchor="w",
                )
                ping_lbl.pack(fill="x", padx=10, pady=(4, 0))
                stats_lbl = ctk.CTkLabel(
                    card,
                    text="avg \u2014  \u2022  jit \u2014  \u2022  loss \u2014",
                    font=ctk.CTkFont(family=mono_family(), size=11),
                    text_color=TEXT_MUTED,
                    anchor="w",
                )
                stats_lbl.pack(fill="x", padx=10)
                status_lbl = ctk.CTkLabel(
                    card, text="Idle", font=ctk.CTkFont(size=11),
                    text_color=TEXT_MUTED, anchor="w"
                )
                status_lbl.pack(fill="x", padx=10, pady=(2, 8))
                self.game_server_cards[host] = {
                    "frame": card, "ping": ping_lbl, "stats": stats_lbl, "status": status_lbl,
                }

    def _qos_refresh_managed_status(self):
        """
        Runs every ~2s while the app is open. For each managed app it checks,
        for real, whether everything is actually working:
          • Running:  is the process alive right now, and what PID(s)?
          • QoS:      re-verified via Get-NetQosPolicy (not just trusted from
                      the Apply click) — shows the live DSCP value or "not applied".
          • Firewall: read from the same blocked_paths_cache the Dashboard uses.
          • CPU:      the process's *actual current* priority class, read back
                      from Windows (not just what we last tried to set).
          • Traffic:  REAL measured bytes/sec for that app, from the same
                      NetworkUsageMonitor that powers the Processes tab —
                      i.e. exactly how much traffic is passing right now.
        """
        if not IS_WINDOWS or not self.running:
            return

        status_widgets = getattr(self, "_qos_status_widgets", {})
        if not self.qos_managed_apps:
            # No managed apps — stop the timer loop.
            # It will be restarted by _qos_add_to_managed or _apply_settings.
            return
        if not status_widgets:
            # Widgets not yet created; retry shortly.
            self.after(2000, self._qos_refresh_managed_status)
            return

        # 1. Cheap synchronous part: map managed exe paths -> currently running PIDs.
        # Reuses the exe->pids map already built this tick inside _get_procs()
        # (main monitoring loop) instead of running a second, redundant
        # psutil.process_iter() scan over every process on the system.
        # Falls back to a direct scan only if that cache isn't populated yet
        # (e.g. very first call before the monitoring loop has ticked once).
        exe_to_pids = getattr(self, "_last_exe_to_pids", None)
        if not exe_to_pids:
            exe_to_pids = defaultdict(list)
            for p in psutil.process_iter(["pid", "exe"]):
                try:
                    exe = p.info.get("exe")
                    if exe:
                        exe_to_pids[exe].append(p.info["pid"])
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

        priority_names = {
            psutil.HIGH_PRIORITY_CLASS: "High",
            psutil.ABOVE_NORMAL_PRIORITY_CLASS: "Above Normal",
            psutil.NORMAL_PRIORITY_CLASS: "Normal",
            psutil.BELOW_NORMAL_PRIORITY_CLASS: "Below Normal",
            psutil.IDLE_PRIORITY_CLASS: "Idle",
        }

        policy_names_to_check = []

        for path in list(self.qos_managed_apps.keys()):
            labels = status_widgets.get(path)
            if not labels:
                continue

            pids = exe_to_pids.get(path, [])
            if pids:
                extra = f" +{len(pids) - 1}" if len(pids) > 1 else ""
                labels["running"].configure(
                    text=f"🟢 Running (PID {pids[0]}{extra})", text_color=NEON_GREEN
                )
                try:
                    cur_nice = psutil.Process(pids[0]).nice()
                    labels["cpu"].configure(
                        text=f"⚡ CPU Priority: {priority_names.get(cur_nice, cur_nice)}",
                        text_color=NEON_AMBER,
                    )
                except Exception:
                    labels["cpu"].configure(
                        text="⚡ CPU Priority: unknown", text_color=TEXT_MUTED
                    )
                # In-game server detection: once boost is enabled, show the
                # game server IP(s) the app is connected to + their live ping.
                if self.qos_managed_apps.get(path, {}).get("enabled"):
                    self._qos_update_game_server_info(path, pids, labels)
            else:
                labels["running"].configure(
                    text="⚪ Not running", text_color=TEXT_MUTED
                )
                labels["cpu"].configure(
                    text="⚡ CPU Priority: N/A (not running)", text_color=TEXT_MUTED
                )
                labels["server"].configure(
                    text="🎮 Server: —   Ping: —", text_color=TEXT_MUTED
                )

            is_blocked = path in self.blocked_paths_cache
            labels["fw"].configure(
                text=("🔒 Firewall: BLOCKED" if is_blocked else "🔓 Firewall: allowed"),
                text_color=(NEON_PINK if is_blocked else NEON_GREEN),
            )

            # REAL live traffic for this app — sum across all of its running PIDs,
            # sourced from the same socket-level NetworkUsageMonitor used on the
            # Processes tab (NOT disk I/O, NOT a guess).
            b_in = b_out = 0.0
            for pid in pids:
                usage = self.last_net_usage_by_pid.get(pid)
                if usage:
                    b_in += usage.get("bytes_in_ps", 0.0)
                    b_out += usage.get("bytes_out_ps", 0.0)
            labels["traffic"].configure(
                text=f"▼ {fmt_speed(b_in)}   ▲ {fmt_speed(b_out)}"
            )

            policy_names_to_check.append((path, f"NetMonQoS_{os.path.basename(path)}"))

        # 2. Slower part: actually re-query Windows to confirm each QoS policy
        #    is truly active. Runs off the UI thread so PowerShell startup time
        #    (a couple hundred ms per call) never freezes the app.
        now = time.time()
        if (
            not self._qos_status_worker_running
            and policy_names_to_check
            and (now - self._qos_last_policy_refresh) >= 3.0
        ):
            self._qos_last_policy_refresh = now
            self._qos_status_worker_running = True
            threading.Thread(
                target=self._qos_status_worker,
                args=(policy_names_to_check,),
                daemon=True,
            ).start()

        self.after(1000, self._qos_refresh_managed_status)

    def _qos_status_worker(self, policy_names_to_check: list[tuple[str, str]]):
        # This worker is now much faster. It runs a single PowerShell command
        # to get all relevant QoS policies at once, instead of one per app.

        # 1. Get all NetMonQoS policies in one go
        script = (
            'Get-NetQosPolicy -Name "NetMonQoS_*" -ErrorAction SilentlyContinue | '
            "Select-Object Name,DSCPAction,AppPathNameMatchCondition | ConvertTo-Json"
        )
        res = self._qos_run_ps(script)

        live_policies = {}
        if res and res.returncode == 0 and res.stdout.strip():
            try:
                # The output can be a single JSON object or a list of them.
                data = json.loads(res.stdout.strip())
                if isinstance(data, dict):  # Single policy found
                    data = [data]

                # Create a lookup map from app path to policy details
                for policy in data:
                    if isinstance(policy, dict) and policy.get("AppPathNameMatchCondition"):
                        live_policies[policy["AppPathNameMatchCondition"]] = policy
            except json.JSONDecodeError as exc:
                log.debug("Could not parse Get-NetQosPolicy bulk output: %s", exc)
        results = {}
        for path, policy_name in policy_names_to_check:
            results[path] = live_policies.get(path)
        self._safe_after(0, lambda r=results: self._qos_apply_status_results(r))
        self._qos_status_worker_running = False

    def _qos_apply_status_results(self, results: dict):
        status_widgets = getattr(self, "_qos_status_widgets", {})
        for path, confirmed in results.items():
            labels = status_widgets.get(path)
            if not labels:
                continue
            if confirmed:
                labels["qos"].configure(
                    text=f"🟢 QoS: ACTIVE (DSCP {confirmed.get('DSCPAction')})",
                    text_color=NEON_GREEN,
                )
            else:
                labels["qos"].configure(
                    text="🔴 QoS: not applied", text_color=NEON_PINK
                )

    _QOS_APPS_SCAN_TIMEOUT_MS = 20000

    def _qos_refresh_apps_list(self):
        """Scan for the user's running applications.

        This must never leave the UI in a dead state. The old version set
        `qos_app_list_running = True`, then cleared it only on a successful
        run of `_qos_populate_running_apps` — so one exception anywhere in
        the worker or in the UI callback (both happened) left the flag stuck
        at True and every later click returned immediately, freezing the pane
        on "Scanning for processes..." for the rest of the session. It also
        required a *readable* process owner, which dropped nearly every app
        when the owner could not be read.
        """
        if getattr(self, "qos_app_list_running", False):
            return
        self.qos_app_list_running = True
        self._qos_apps_scan_result = None
        self._qos_show_apps_message("Scanning for processes…")
        try:
            self._qos_apps_scan_job = self.after(
                self._QOS_APPS_SCAN_TIMEOUT_MS, self._qos_apps_scan_watchdog
            )
        except Exception:
            self._qos_apps_scan_job = None
        threading.Thread(target=self._qos_apps_scan_worker, daemon=True).start()

    def _qos_apps_scan_worker(self):
        """Background half of the scan; always reports back, even on error."""
        try:
            result = self._qos_scan_running_apps(
                getattr(self, "_qos_known_games", None)
            )
        except Exception as exc:
            log.debug("running-app scan failed: %s", exc)
            result = None
        self._qos_apps_scan_result = result
        self._safe_after(0, self._qos_apps_scan_finished)

    def _qos_apps_scan_watchdog(self):
        """The worker never answered (hung WMI/psutil call): repaint an honest,
        retryable state instead of an endless "Scanning…"."""
        self._qos_apps_scan_job = None
        if not getattr(self, "qos_app_list_running", False):
            return
        log.warning("Game Boost process scan timed out")
        self._qos_apps_scan_result = None
        self._qos_apps_scan_finished(timed_out=True)

    def _qos_apps_scan_finished(self, timed_out: bool = False):
        """Main-thread half: apply the result exactly once (worker/watchdog
        race) and always release the busy flag."""
        if not getattr(self, "qos_app_list_running", False):
            return
        self.qos_app_list_running = False
        job = getattr(self, "_qos_apps_scan_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._qos_apps_scan_job = None
        apps = getattr(self, "_qos_apps_scan_result", None)
        if apps is None:
            self._qos_set_apps_count("")
            self._qos_show_apps_message(
                "Scanning took too long." if timed_out else "Could not read the process list.",
                NEON_AMBER,
                retry=True,
            )
            return
        self._qos_populate_running_apps(apps, is_fresh_scan=True)

    @staticmethod
    def _qos_scan_running_apps(known_games: dict | None = None) -> dict:
        """{exe path: process name} for the applications the user runs.

        A process is kept unless it is *proven* to be a system one (known name,
        NT AUTHORITY/SYSTEM owner, a Windows-folder background host, or an exe
        that lives inside the Windows directory — driver helpers and services
        like AMDADLXServ/WUDFHost/LockApp were filling the list). The old rule
        demanded the opposite — a readable, non-system owner — so on a
        non-elevated run, where psutil cannot read the owner of most processes,
        the list came back nearly empty.

        Known game executables are exempt from every filter: if the user's game
        database says an exe is a game, it is kept no matter where it lives.

        Only processes in the user's own logon session are listed. That single
        check removes the services and driver helpers (session 0) that survived
        the name/owner filters, because Windows refuses to report an owner for
        many of them and a missing owner used to read as "a user application".
        """
        found: dict[str, str] = {}
        own_pid = os.getpid()
        win_dir = os.environ.get("SystemRoot", "C:\\Windows").lower()
        known = known_games or {}
        own_session = win_current_session_id() if IS_WINDOWS else None
        service_pids = win_service_pids() if IS_WINDOWS else set()
        # "uids" only exists on POSIX — psutil rejects the whole attribute list
        # (ValueError) if an unknown name is in it, even on Windows.
        attrs = ["pid", "name", "exe", "username"]
        if not IS_WINDOWS:
            attrs.append("uids")
        for proc in psutil.process_iter(attrs, ad_value=None):
            try:
                info = proc.info
                exe = info.get("exe")
                if not exe or info.get("pid") == own_pid:
                    continue
                name = info.get("name") or os.path.basename(exe)
                base = os.path.basename(exe).lower()
                if base in known or (name or "").lower() in known:
                    found.setdefault(exe, name)   # a known game is never filtered
                    continue
                if service_pids and info.get("pid") in service_pids:
                    continue          # a Windows service, not a user application
                if own_session:
                    session = win_process_session_id(info.get("pid"))
                    if session is not None and session != own_session:
                        continue          # another user's session
                if name in WIN_SYSTEM_PROCS:
                    continue
                if IS_WINDOWS:
                    owner = (info.get("username") or "").upper()
                    if owner.startswith(("NT AUTHORITY", "NT SERVICE", "SYSTEM", "FONT DRIVER HOST")):
                        continue
                    if exe.lower().startswith(win_dir):
                        continue          # driver/service helper, not a user app
                    if name.lower() in _QOS_BG_HOSTS:
                        continue
                else:
                    uids = info.get("uids")
                    if uids and uids.real < 1000:
                        continue
                found.setdefault(exe, name)
            except psutil.Error:
                continue
            except Exception as exc:
                log.debug("process scan: %s", exc)
                continue
        return found

    def _qos_show_apps_message(self, text: str, color=None, retry: bool = False):
        """Put a single message (optionally with a Retry button) in the pane."""
        frame = getattr(self, "qos_running_apps_frame", None)
        if frame is None:
            return
        try:
            for widget in frame.winfo_children():
                widget.destroy()
            ctk.CTkLabel(
                frame, text=text, text_color=color or TEXT_MUTED, wraplength=280
            ).pack(pady=(18, 8), padx=10)
            if retry:
                ctk.CTkButton(
                    frame,
                    text="Retry",
                    width=90,
                    height=28,
                    command=self._qos_refresh_apps_list,
                ).pack(pady=(0, 14))
        except Exception as exc:
            log.debug("apps message failed: %s", exc)

    def _qos_set_apps_count(self, text: str):
        try:
            label = getattr(self, "qos_apps_count", None)
            if label is not None:
                label.configure(text=text)
        except Exception:
            pass

    def _qos_on_search_changed(self, *_args):
        """Rebuild the list debounced while typing.

        Rebuilding one card per application on *every* keystroke is what made
        the search feel slow.
        """
        job = getattr(self, "_qos_search_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._qos_search_job = None
        try:
            self._qos_search_job = self.after(
                180,
                lambda: self._qos_populate_running_apps(
                    getattr(self, "_qos_all_running_apps", {}),
                ),
            )
        except Exception:
            self._qos_populate_running_apps(getattr(self, "_qos_all_running_apps", {}))

    def _qos_populate_running_apps(self, apps: dict, is_fresh_scan: bool = False):
        """Render the (filtered) application list. Never throws, always
        releases the busy flag.

        `apps` is only used for a fresh scan; a search keystroke re-renders the
        cached scan instead of re-walking every process.
        """
        try:
            if is_fresh_scan:
                self._qos_all_running_apps = apps or {}
            all_apps = getattr(self, "_qos_all_running_apps", None) or {}
            if not is_fresh_scan and not all_apps:
                return  # searched before the first scan finished — keep its state

            query = (
                self.qos_search_var.get().strip().lower()
                if hasattr(self, "qos_search_var")
                else ""
            )
            games_only = bool(
                getattr(self, "qos_games_only_var", None)
                and self.qos_games_only_var.get()
            )
            known = getattr(self, "_qos_known_games", None) or {}

            def is_game(path: str, name: str) -> bool:
                return (
                    os.path.basename(path).lower() in known
                    or (name or "").lower() in known
                )

            # Managed apps are filtered out here (not during rendering), so the
            # counter can tell the user how many were actually listed.
            shown = {
                path: name
                for path, name in all_apps.items()
                if path not in self.qos_managed_apps
                and (not games_only or is_game(path, name))
                and (
                    not query
                    or query in (name or "").lower()
                    or query in os.path.basename(path).lower()
                )
            }
            total = len(all_apps)
            games = sum(1 for path, name in all_apps.items() if is_game(path, name))
            if games_only:
                self._qos_set_apps_count(f"{len(shown)} بازی")
            elif query:
                self._qos_set_apps_count(f"{len(shown)} از {total}")
            elif total:
                self._qos_set_apps_count(f"{total} برنامه · {games} بازی")
            else:
                self._qos_set_apps_count("")

            if not shown:
                if query:
                    self._qos_show_apps_message(
                        f"No application matches \"{query}\"."
                    )
                elif games_only:
                    self._qos_show_apps_message(
                        "No known game is running.\n"
                        "Untick «فقط بازی‌ها» to see every application, or add "
                        "the game's exe name with ➕ Add Game."
                    )
                elif total:
                    self._qos_show_apps_message(
                        "Everything found is already in the managed list below."
                    )
                else:
                    self._qos_show_apps_message(
                        "No user applications found.\n"
                        "Click Retry, or use Browse… to pick the game's file.",
                        retry=True,
                    )
                return

            frame = getattr(self, "qos_running_apps_frame", None)
            if frame is None:
                return
            for widget in frame.winfo_children():
                widget.destroy()

            # Known games first (they are what this tab is for), then the rest
            # alphabetically; games get a 🎮 badge so they stand out.
            ordered = sorted(
                shown.items(),
                key=lambda item: (0 if is_game(*item) else 1, (item[1] or "").lower()),
            )
            for path, name in ordered:
                game = is_game(path, name)
                app_frame = ctk.CTkFrame(
                    frame,
                    fg_color=BG_CARD,
                    border_width=1 if game else 0,
                    border_color=NEON_GREEN if game else BG_CARD,
                    height=40,
                    corner_radius=8,
                )
                app_frame.pack(fill="x", padx=4, pady=2)
                app_frame.grid_columnconfigure(0, weight=1)

                ctk.CTkLabel(
                    app_frame,
                    text=("🎮 " + name) if game else name,
                    font=ctk.CTkFont(size=14),
                    anchor="w",
                ).grid(row=0, column=0, padx=10, sticky="ew")
                ctk.CTkButton(
                    app_frame,
                    text="Add",
                    width=60,
                    height=28,
                    command=lambda p=path, n=name: self._qos_add_to_managed(p, n),
                ).grid(row=0, column=1, padx=10, pady=6)
        except Exception as exc:
            log.debug("populate running apps failed: %s", exc)
            self._qos_show_apps_message(
                "Could not draw the application list.", NEON_AMBER, retry=True
            )
        finally:
            self.qos_app_list_running = False

    def _qos_add_to_managed(self, path: str, name: str, auto: bool = False):
        if path in self.qos_managed_apps:
            return

        # Create and store the widget and its state variables
        priority_var = ctk.StringVar(value="High")
        fw_var = ctk.BooleanVar(value=False)
        widget = self._qos_create_managed_widget(
            path, name, priority_var, fw_var, auto=auto
        )

        self.qos_managed_apps[path] = {
            "name": name,
            "widget": widget,
            "priority_var": priority_var,
            "fw_var": fw_var,
            "auto": auto,
            "enabled": False,  # boost is OFF until the user clicks Apply
        }
        # Remove the newly added app from the list; re-render from the cached
        # scan instead of walking every process again (Add used to trigger a
        # full rescan, which made adding several apps feel sluggish).
        self._qos_populate_running_apps(getattr(self, "_qos_all_running_apps", {}))

    def _qos_create_managed_widget(self, path, name, priority_var, fw_var, auto=False):
        f = ctk.CTkFrame(
            self.qos_managed_apps_frame,
            fg_color=BG_CARD,
            border_width=1,
            border_color=(NEON_CYAN if auto else BORDER),
            corner_radius=10,
        )
        f.pack(fill="x", padx=4, pady=4)
        f.grid_columnconfigure(0, weight=1)

        name_row = ctk.CTkFrame(f, fg_color="transparent")
        name_row.grid(row=0, column=0, columnspan=3, padx=10, pady=(8, 4), sticky="ew")
        name_row.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            name_row,
            text=("🎮 " + name if auto else name),
            font=ctk.CTkFont(size=15, weight="bold"),
            anchor="w",
        ).grid(row=0, column=0, sticky="w")
        if auto:
            ctk.CTkLabel(
                name_row,
                text="⚡ تشخیص خودکار",
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=NEON_GREEN,
            ).grid(row=0, column=1, sticky="e", padx=(8, 0))

        ctk.CTkLabel(f, text="Priority:", font=ctk.CTkFont(size=13)).grid(
            row=1, column=0, padx=(10, 0), pady=5, sticky="w"
        )
        ctk.CTkComboBox(
            f,
            variable=priority_var,
            values=["High", "Medium", "Low"],
            width=100,
            height=28,
        ).grid(row=1, column=1, pady=5, sticky="w")

        fw_frame = ctk.CTkFrame(f, fg_color="transparent")
        fw_frame.grid(row=1, column=2, padx=10, pady=5, sticky="e")
        ctk.CTkLabel(fw_frame, text="Firewall:", font=ctk.CTkFont(size=13)).pack(
            side="left", padx=(0, 5)
        )
        ctk.CTkSwitch(
            fw_frame, text="Block", variable=fw_var, onvalue=True, offvalue=False
        ).pack(side="left")

        btn_frame = ctk.CTkFrame(f, fg_color="transparent")
        btn_frame.grid(row=2, column=0, columnspan=3, pady=(5, 6), sticky="e")
        ctk.CTkButton(
            btn_frame,
            text="Apply",
            width=70,
            height=28,
            fg_color=NEON_BLUE,
            command=lambda p=path: self._qos_apply_settings(p),
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            btn_frame,
            text="Remove",
            width=70,
            height=28,
            fg_color=NEON_PINK,
            command=lambda p=path: self._qos_remove_managed(p),
        ).pack(side="left", padx=5)

        # ── Live status panel: shows whether everything is ACTUALLY working ──
        ctk.CTkFrame(f, height=1, fg_color=BORDER).grid(
            row=3, column=0, columnspan=3, sticky="ew", padx=10, pady=(2, 6)
        )
        status = ctk.CTkFrame(f, fg_color="transparent")
        status.grid(row=4, column=0, columnspan=3, sticky="ew", padx=10, pady=(0, 10))
        status.grid_columnconfigure((0, 1), weight=1, uniform="qs")

        status_labels = {}
        rows = [
            ("running", "⚪ Not running", TEXT_MUTED),
            ("qos", "⚪ QoS: not checked", TEXT_MUTED),
            ("fw", "⚪ Firewall: —", TEXT_MUTED),
            ("cpu", "⚪ CPU Priority: —", TEXT_MUTED),
        ]
        for i, (key, txt, col) in enumerate(rows):
            lbl = ctk.CTkLabel(
                status, text=txt, font=ctk.CTkFont(size=13), text_color=col, anchor="w"
            )
            lbl.grid(row=i // 2, column=i % 2, sticky="w", pady=2)
            status_labels[key] = lbl

        traffic_lbl = ctk.CTkLabel(
            status,
            text="▼ 0.0 KB/s   ▲ 0.0 KB/s",
            font=ctk.CTkFont(family=mono_family(), size=14, weight="bold"),
            text_color=NEON_CYAN,
            anchor="w",
        )
        traffic_lbl.grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        status_labels["traffic"] = traffic_lbl

        # In-game server row: shows the game server IP(s) + live ping once
        # the app is running with boost enabled.
        server_lbl = ctk.CTkLabel(
            status,
            text="🎮 Server: —   Ping: —",
            font=ctk.CTkFont(family=mono_family(), size=13, weight="bold"),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        server_lbl.grid(row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        status_labels["server"] = server_lbl

        self._qos_status_widgets = getattr(self, "_qos_status_widgets", {})
        self._qos_status_widgets[path] = status_labels

        return f

    def _qos_remove_managed(self, path: str):
        if path not in self.qos_managed_apps:
            return

        # Clean up OS settings
        policy_name = f"NetMonQoS_{os.path.basename(path)}".replace("'", "''")
        self._qos_run_ps(
            f'Remove-NetQosPolicy -Name "{policy_name}" -Confirm:$false -ErrorAction SilentlyContinue'
        )
        self._fw_unblock_app_by_path(path, show_success_msg=False)  # Silent unblock on removal

        # Remove from UI and state
        self.qos_managed_apps[path]["widget"].destroy()
        del self.qos_managed_apps[path]
        if hasattr(self, "_qos_status_widgets"):
            self._qos_status_widgets.pop(path, None)
        if hasattr(self, "_qos_last_server_ping"):
            self._qos_last_server_ping.pop(path, None)

        # Refresh the running apps list to make it available again
        self._qos_refresh_apps_list()

    def _qos_browse_for_app(self):
        """Open a file dialog to manually select an application to manage."""
        from tkinter import filedialog

        filepath = filedialog.askopenfilename(
            title="Select an Application Executable",
            filetypes=(("Executable files", "*.exe"), ("All files", "*.*")),
        )

        if filepath:
            name = os.path.basename(filepath)
            self._qos_add_to_managed(filepath, name)

    def _qos_show_help(self):
        """Show the Game Boost / QoS explanation in a scrollable window.

        It used to be a native message box, which clips this much text and
        cannot right-justify the Persian paragraphs (Tk has no bidi); the
        dialog below shows the whole guide and tags the Persian lines.
        """
        existing = getattr(self, "_qos_help_win", None)
        try:
            if existing is not None and existing.winfo_exists():
                existing.lift()
                existing.focus()
                return
        except Exception:
            pass

        text = QOS_HELP_TEXT.strip()
        win = ctk.CTkToplevel(self)
        self._qos_help_win = win
        win.title("راهنمای گیم بوست")
        win.geometry("820x640")
        win.transient(self)
        box = ctk.CTkTextbox(
            win,
            fg_color=BG_HEADER,
            font=(ui_family(), 14),
            text_color=TEXT_PRIMARY,
            wrap="word",
        )
        box.pack(fill="both", expand=True, padx=14, pady=(14, 8))
        box.insert("0.0", text)
        apply_rtl_paragraph_tags(box, text)
        box.configure(state="disabled")
        ctk.CTkButton(
            win,
            text="بستن",
            width=120,
            height=32,
            fg_color=NEON_BLUE,
            text_color="#FFF",
            command=win.destroy,
        ).pack(pady=(0, 14))
        try:
            win.after(80, win.lift)
        except Exception:
            pass

    # ── Game auto-detection: catch games the moment they launch ──────────
    def _qos_auto_detect_games(self):
        """Runs on the monitoring loop (~10s). Reuses the exe→pids map that
        _get_procs already built this tick, so detection is nearly free.

        When a known game executable is running but is NOT yet managed, it is
        added to the managed list automatically (boost stays OFF — the user
        enables it with one click) and the user is notified once.
        """
        if not IS_WINDOWS or not self.running:
            return
        exe_to_pids = getattr(self, "_last_exe_to_pids", {})
        if not exe_to_pids:
            return
        detected: list[tuple[str, str]] = []
        for exe in exe_to_pids:
            base = os.path.basename(exe or "").lower()
            if not base:
                continue
            name = self._qos_known_games.get(base)
            if not name:
                continue
            if exe in self.qos_managed_apps or exe in self._qos_auto_notified:
                continue
            self._qos_auto_notified.add(exe)
            detected.append((exe, name))
        if detected:
            self._safe_after(
                0, lambda d=detected: self._qos_handle_detected_games(d)
            )

    def _qos_handle_detected_games(self, detected: list[tuple[str, str]]):
        """Main thread: add the freshly-detected games to the managed list
        and tell the user where to enable boost."""
        for exe, name in detected:
            if exe in self.qos_managed_apps:
                continue
            self._qos_add_to_managed(exe, name, auto=True)
        if detected:
            names = "، ".join(n for _e, n in detected[:2])
            extra = " و بیشتر" if len(detected) > 2 else ""
            self._notify_user(
                f"🎮 بازی شناسایی شد: {names}{extra} — از تب Game Boost فعالش کنید"
            )

    def _qos_add_custom_game(self):
        """Add a user-defined game process name to the detection list."""
        raw = self.qos_game_name_var.get().strip()
        if not raw:
            return
        base = os.path.basename(raw).lower()
        self._qos_known_games[base] = os.path.basename(raw)
        if base not in self._qos_custom_game_names:
            self._qos_custom_game_names.append(base)
            self._save_settings()
        self.qos_game_name_var.set("")
        self._notify_user("🎮 نام بازی ذخیره شد — از این پس خودکار شناسایی می‌شود")
        # Immediate check in case the game is already running.
        try:
            self._qos_auto_detect_games()
        except Exception:
            pass

    # ── In-game server detection: show server IP + live ping ────────────
    @staticmethod
    def _qos_game_servers_for_pids(pids) -> list[str]:
        """Remote IPs those PIDs are actively connected to — i.e. the game
        server(s) the user is currently playing on."""
        try:
            conns = psutil.net_connections(kind="inet")
        except (psutil.AccessDenied, RuntimeError):
            return []
        servers: list[str] = []
        seen: set[str] = set()
        pid_set = set(pids)
        for c in conns:
            if c.pid not in pid_set:
                continue
            r = c.raddr
            if not r or not r.ip:
                continue
            ip = r.ip
            if ip in ("127.0.0.1", "::1", "0.0.0.0", "::") or ip in seen:
                continue
            seen.add(ip)
            servers.append(ip)
            if len(servers) >= 3:
                break
        return servers

    def _qos_update_game_server_info(self, path: str, pids: list[int], labels: dict):
        """Background: ping the game server(s) and post the result to the
        managed widget's status panel. Throttled to every ~4 s per app."""
        now = time.time()
        if now - self._qos_last_server_ping.get(path, 0.0) < 4.0:
            return
        self._qos_last_server_ping[path] = now
        threading.Thread(
            target=self._qos_server_info_worker,
            args=(pids, labels),
            daemon=True,
        ).start()

    def _qos_server_info_worker(self, pids, labels):
        servers = self._qos_game_servers_for_pids(pids)
        if not servers:
            self._safe_after(
                0,
                lambda: labels["server"].configure(
                    text="🎮 Server: — (اتصال بازی پیدا نشد)", text_color=TEXT_MUTED
                ),
            )
            return
        parts = []
        for ip in servers:
            try:
                ms = precise_ping(ip, timeout=1.0)
            except Exception as exc:
                log.debug("game server ping %s: %s", ip, exc)
                ms = None
            parts.append(f"{ip} · {ms:.0f}ms" if ms is not None else f"{ip} · —")
        text = "🎮 Server: " + "   ".join(parts)
        self._safe_after(
            0,
            lambda t=text: labels["server"].configure(text=t, text_color=NEON_GREEN),
        )

    # ════════════════════════════════════════════════════════════════════════
    #  GAME SERVER PING PANEL
    # ════════════════════════════════════════════════════════════════════════
    def _init_game_server_stats(self):
        keep = dict(self.game_server_stats)
        self.game_server_stats.clear()
        for servers in self._all_game_servers().values():
            for host, name, region in servers:
                prev = keep.get(host)
                self.game_server_stats[host] = prev or {
                    "name": name,
                    "region": region,
                    "last_ms": None,
                    "avg_ms": None,
                    "jitter": None,
                    "sent": 0,
                    "lost": 0,
                    "history": deque(maxlen=30),
                }
                self.game_server_stats[host]["name"] = name
                self.game_server_stats[host]["region"] = region

    @staticmethod
    def _gs_loss_pct(stats: dict) -> float:
        sent = stats.get("sent") or 0
        return (stats.get("lost", 0) / sent * 100.0) if sent else 0.0

    def _toggle_game_server_ping(self):
        if self.game_ping_running:
            self.game_ping_running = False
            self.btn_game_ping.configure(
                text="\u25b6 Start", fg_color=NEON_GREEN, text_color="#000"
            )
            self.lbl_game_ping_status.configure(text="\u25cb IDLE", text_color=TEXT_MUTED)
            return
        self.game_ping_running = True
        self.btn_game_ping.configure(
            text="\u25a0 Stop", fg_color="#EF4444", text_color="#FFF"
        )
        self.lbl_game_ping_status.configure(text="\u25cf LIVE", text_color=NEON_GREEN)
        threading.Thread(target=self._game_server_ping_worker, daemon=True).start()

    def _game_server_ping_worker(self):
        with ThreadPoolExecutor(max_workers=12) as executor:
            while self.game_ping_running:
                hosts = list(self.game_server_stats.keys())
                futures = {
                    executor.submit(precise_ping, host, 1.5): host for host in hosts
                }
                for fut in as_completed(futures):
                    if not self.game_ping_running:
                        break
                    host = futures[fut]
                    try:
                        ms = fut.result()
                    except Exception:
                        ms = None
                    stats = self.game_server_stats.get(host)
                    if stats is not None:
                        stats["sent"] = stats.get("sent", 0) + 1
                        stats["last_ms"] = ms
                        if ms is None:
                            stats["lost"] = stats.get("lost", 0) + 1
                        else:
                            stats["history"].append(ms)
                            hist = list(stats["history"])
                            stats["avg_ms"] = sum(hist) / len(hist)
                            if len(hist) > 1:
                                diffs = [abs(hist[i] - hist[i - 1]) for i in range(1, len(hist))]
                                stats["jitter"] = sum(diffs) / len(diffs)
                    self.after(0, lambda h=host, m=ms: self._update_game_server_card(h, m))
                self.after(0, self._highlight_best_game_server)
                try:
                    interval = float(self.game_ping_interval_var.get().rstrip("s"))
                except Exception:
                    interval = 3.0
                slept = 0.0
                while self.game_ping_running and slept < interval:
                    time.sleep(0.25)
                    slept += 0.25

    def _highlight_best_game_server(self):
        best_host, best_avg = None, None
        for host, st in self.game_server_stats.items():
            avg = st.get("avg_ms")
            if avg is None or self._gs_loss_pct(st) >= 50:
                continue
            if best_avg is None or avg < best_avg:
                best_host, best_avg = host, avg
        for host, widgets in self.game_server_cards.items():
            frame = widgets.get("frame")
            if frame is None:
                continue
            try:
                frame.configure(
                    border_color=(NEON_GREEN if host == best_host else BORDER),
                    border_width=(2 if host == best_host else 1),
                )
            except Exception:
                pass
        if hasattr(self, "lbl_gs_best"):
            if best_host:
                name = self.game_server_stats[best_host]["name"]
                self.lbl_gs_best.configure(text=f"Best: {name} \u2022 {best_avg:.0f} ms")
            else:
                self.lbl_gs_best.configure(text="Best: \u2014")

    def _update_game_server_card(self, host: str, ms: float | None):
        widgets = self.game_server_cards.get(host)
        stats = self.game_server_stats.get(host)
        if not widgets or stats is None:
            return
        ping_lbl = widgets["ping"]
        status_lbl = widgets["status"]
        stats_lbl = widgets.get("stats")
        if ms is None:
            ping_lbl.configure(text="TIMEOUT", text_color=NEON_PINK)
            status_lbl.configure(text="Timeout", text_color=NEON_PINK)
        else:
            ping_lbl.configure(text=f"{ms:.0f} ms", text_color=self._ping_color(ms))
            quality = "Excellent" if ms < 50 else ("Good" if ms < 100 else ("Fair" if ms < 170 else "Poor"))
            status_lbl.configure(text=quality, text_color=self._ping_color(ms))
        if stats_lbl is not None:
            avg = stats.get("avg_ms")
            jit = stats.get("jitter")
            loss = self._gs_loss_pct(stats)
            stats_lbl.configure(
                text=(
                    f"avg {avg:.0f}ms" if avg is not None else "avg \u2014"
                ) + (
                    f"  \u2022  jit {jit:.0f}ms" if jit is not None else "  \u2022  jit \u2014"
                ) + f"  \u2022  loss {loss:.0f}%",
                text_color=(NEON_PINK if loss >= 20 else TEXT_MUTED),
            )

    @staticmethod
    def _ping_color(ms: float) -> str:
        if ms < 50:
            return NEON_GREEN
        if ms < 100:
            return NEON_CYAN
        if ms < 170:
            return NEON_AMBER
        return NEON_PINK

    # ════════════════════════════════════════════════════════════════════════
    #  SYSTEM BOOST (Power Plan / RAM / I/O)
    # ════════════════════════════════════════════════════════════════════════
    def _boost_refresh_power_plan_label(self):
        if not IS_WINDOWS or not hasattr(self, "lbl_power_plan"):
            return
        guid, name = win_get_active_power_plan()
        label = name or guid or "Unknown"
        self.lbl_power_plan.configure(text=f"Current: {label}")

    def _boost_reload_power_plans(self):
        if not IS_WINDOWS:
            return
        self._power_plan_map = win_list_power_plans()
        values = sorted(self._power_plan_map.keys()) or list(POWER_PLAN_GUIDS.keys())
        self.cmb_power_plan.configure(values=values)
        if values:
            self.power_plan_var.set(values[0])
        self._boost_refresh_power_plan_label()

    def _boost_apply_power_plan(self):
        if not IS_WINDOWS:
            return
        plan = self.power_plan_var.get().replace(" (hidden)", "")
        ok = win_set_power_plan(plan)
        if ok:
            messagebox.showinfo("Power Plan", f"Activated: {plan}")
        else:
            messagebox.showerror("Power Plan", f"Failed to activate: {plan}")
        self._boost_refresh_power_plan_label()

    def _boost_save_power_plan(self):
        self._saved_power_plan = win_get_active_power_plan()
        guid, name = self._saved_power_plan
        messagebox.showinfo("Power Plan", f"Saved current plan: {name or guid}")

    def _boost_restore_power_plan(self, silent: bool = False):
        guid, name = self._saved_power_plan
        if not guid:
            if not silent:
                messagebox.showwarning("Power Plan", "No saved plan. Click Save first.")
            return
        ok = win_set_power_plan(guid)
        if not silent:
            if ok:
                messagebox.showinfo("Power Plan", f"Restored: {name or guid}")
            else:
                messagebox.showerror("Power Plan", "Failed to restore saved plan.")
            self._boost_refresh_power_plan_label()

    def _boost_refresh_ram_label(self):
        if not hasattr(self, "lbl_ram_usage"):
            return
        try:
            vm = psutil.virtual_memory()
            self.lbl_ram_usage.configure(
                text=f"RAM: {vm.percent:.0f}%  \u2022  free {vm.available / 1_073_741_824:.1f} GB"
            )
        except Exception:
            pass
        self.after(5000, self._boost_refresh_ram_label)

    def _boost_ram_trim_now(self):
        if not IS_WINDOWS:
            return
        threading.Thread(target=self._boost_ram_trim_worker, daemon=True).start()

    def _boost_ram_trim_worker(self):
        before = psutil.virtual_memory().available
        count = win_trim_working_sets()
        time.sleep(0.6)
        freed_mb = max(0, psutil.virtual_memory().available - before) / 1_048_576
        self._last_ram_trim = time.time()
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.after(
            0,
            lambda: self.lbl_ram_trim.configure(
                text=f"Last trim: {count} proc \u2022 {freed_mb:.0f} MB freed \u2022 {stamp}",
                text_color=(NEON_GREEN if freed_mb > 0 else TEXT_MUTED),
            ),
        )

    def _boost_toggle_auto_ram_trim(self):
        self._auto_ram_trim = self.auto_ram_trim_var.get()
        try:
            minutes = int(self.ram_trim_interval_var.get().split()[0])
        except Exception:
            minutes = 5
        self._auto_ram_trim_interval = max(60, minutes * 60)

    def _boost_refresh_process_list(self):
        """Populate the process picker with the heaviest running applications.

        Services (session 0) and kernel threads are skipped — they used to fill
        the list with things nobody boosts before a game.
        """
        if not hasattr(self, "cmb_io_proc"):
            return
        own_session = win_current_session_id() if IS_WINDOWS else None
        entries: list[tuple[float, str]] = []
        for p in psutil.process_iter(["pid", "name", "memory_info"]):
            try:
                pid = p.info["pid"]
                name = p.info.get("name") or "?"
                if name in WIN_SYSTEM_PROCS:
                    continue
                if own_session:
                    session = win_process_session_id(pid)
                    if session is not None and session != own_session:
                        continue
                mem_info = p.info.get("memory_info")
                entries.append((mem_info.rss if mem_info else 0, f"{name} (PID {pid})"))
            except (psutil.NoSuchProcess, psutil.AccessDenied, AttributeError):
                continue
        entries.sort(key=lambda x: x[0], reverse=True)
        values = [label for _, label in entries[:40]] or [""]
        self.cmb_io_proc.configure(values=values)
        if self.io_proc_var.get() not in values:
            self.io_proc_var.set(values[0])

    def _boost_apply_io_selected(self):
        if not IS_WINDOWS:
            return
        label = self.io_proc_var.get()
        m = re.search(r"PID (\d+)", label or "")
        if not m:
            messagebox.showwarning("I/O Priority", "Pick a process first.")
            return
        pid = int(m.group(1))
        level = self.io_priority_var.get()
        # Read the old level first and the new one afterwards: the read-back is
        # what proves the change (Windows happily reports success while
        # clamping), and the old level is what Restore puts back.
        previous = win_get_io_priority(pid)
        ok_io = win_set_io_priority(pid, level)
        io_reason = win_io_priority_error()
        readback = win_get_io_priority(pid)
        ok_cpu = self._set_cpu_priority(pid, level)
        if ok_io:
            self._io_record_applied(pid, level, previous)
        # Say WHY it failed — "failed" on its own sent people hunting for a
        # bug that is really a missing privilege.
        lines = [label]
        if ok_io:
            lines.append(
                f"I/O priority: {win_io_priority_name(previous)} "
                f"→ {win_io_priority_name(readback)}"
            )
        else:
            lines.append(f"I/O priority NOT changed: {io_reason or 'unknown reason'}")
        if ok_cpu:
            lines.append(f"CPU priority set to {level}.")
        else:
            lines.append(
                "CPU priority NOT changed"
                + (f": {io_reason}" if io_reason else " (the process may be protected).")
            )
        if not ok_io and IS_WINDOWS and not self._is_admin():
            lines.append("")
            lines.append(
                "Windows only allows LOWERING I/O priority without "
                "administrator rights (pick Normal or Low)."
            )
            self._boost_offer_elevation("\n".join(lines))
            return
        messagebox.showinfo("I/O Priority", "\n".join(lines))

    @staticmethod
    def _set_cpu_priority(pid: int, level: str = "High") -> bool:
        """Raise/lower a process's CPU priority.

        Raising it above normal needs SeIncreaseBasePriorityPrivilege, exactly
        like the I/O priority above — so enable it first instead of letting
        SetPriorityClass fail with access denied.
        """
        mapping = {
            "High": getattr(psutil, "HIGH_PRIORITY_CLASS", 128),
            "Normal": getattr(psutil, "NORMAL_PRIORITY_CLASS", 32),
            "Low": getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 16384),
        }
        target = mapping.get(level, mapping["Normal"])
        if target > mapping["Normal"] and IS_WINDOWS:
            win_enable_increase_priority_privilege()
        try:
            psutil.Process(pid).nice(target)
            return True
        except Exception as exc:
            log.debug("_set_cpu_priority pid=%s failed: %s", pid, exc)
            return False

    def _apply_cpu_priority_to_path(self, path: str, level: str = "High") -> int:
        applied = 0
        for p in psutil.process_iter(["exe", "pid"]):
            try:
                if p.info.get("exe") == path and self._set_cpu_priority(p.info["pid"], level):
                    applied += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return applied

    def _boost_apply_io_all(self, silent: bool = False):
        """Apply the chosen level to every process of every managed app.

        One walk over the process table for all of them: this used to be one
        full psutil pass per managed app, and it grew with the list.
        """
        if not IS_WINDOWS:
            return 0, 0
        level = self.io_priority_var.get()
        running = self._io_running_pids_by_exe()
        count = 0
        seen = 0
        cpu_count = 0
        for path in self.qos_managed_apps:
            n = self._apply_io_priority_to_path(
                path, level, silent=True, running=running
            )
            count += n
            seen += len(
                running.get(os.path.normcase(os.path.abspath(path)), [])
            )
            cpu_count += self._apply_cpu_priority_to_path(path, level)
        self._io_refresh_applied()
        if silent:
            return count, seen
        if count or cpu_count:
            messagebox.showinfo(
                "I/O Priority",
                f"Applied '{level}':\n"
                f"I/O priority: {count} of {seen} process(es)\n"
                f"CPU priority: {cpu_count} process(es)",
            )
        else:
            lines = [
                f"Applied '{level}': nothing changed.",
                "",
                win_io_priority_error()
                or "none of the managed apps is running right now",
            ]
            if not self._is_admin():
                lines.append("")
                lines.append(
                    "Windows only allows LOWERING I/O priority without "
                    "administrator rights (pick Normal or Low)."
                )
                self._boost_offer_elevation("\n".join(lines))
                return count, seen
            messagebox.showwarning("I/O Priority", "\n".join(lines))
        return count, seen

    @staticmethod
    def _io_running_pids_by_exe() -> dict:
        """{normalized exe path: [pids]} from a single pass over processes.

        Matching an app to its processes used to be an exact, case-sensitive
        string compare done in its own full psutil walk: a path chosen with
        Browse… in different case (or with a different separator) matched
        nothing and every managed app cost another walk.
        """
        found: dict = {}
        for p in psutil.process_iter(["exe", "pid"]):
            try:
                exe = p.info.get("exe")
                pid = p.info.get("pid")
                if not exe or pid is None:
                    continue
                found.setdefault(os.path.normcase(exe), []).append(pid)
            except psutil.Error:
                continue
        return found

    def _apply_io_priority_to_path(
        self,
        path: str,
        level: str = "High",
        silent: bool = False,
        running: "dict | None" = None,
    ) -> int:
        """Set I/O priority on every process running `path`; returns how many
        really changed. `running` lets a caller share one process pass."""
        if not IS_WINDOWS:
            return 0
        if running is None:
            running = self._io_running_pids_by_exe()
        pids = running.get(os.path.normcase(os.path.abspath(path)), [])
        applied = 0
        for pid in list(pids):
            previous = win_get_io_priority(pid)
            if win_set_io_priority(pid, level):
                self._io_record_applied(pid, level, previous)
                applied += 1
        if not silent:
            if applied:
                messagebox.showinfo(
                    "I/O Priority", f"Applied to {applied} of {len(pids)} process(es)."
                )
            else:
                reason = win_io_priority_error() or "no running process uses this file"
                messagebox.showwarning(
                    "I/O Priority",
                    f"Nothing was changed.\n\nReason: {reason}",
                )
        return applied

    def _boost_offer_elevation(self, text: str):
        """Report a refusal and offer the only action that fixes it."""
        messagebox.showwarning("I/O Priority", text)
        if messagebox.askyesno(
            "I/O Priority",
            "Restart the app as administrator so I/O priority can be raised?",
        ):
            self._boost_restart_elevated()

    def _boost_refresh_admin_state(self):
        """State the privilege situation once, up front, instead of letting
        every apply attempt end in a bare 'nothing was changed'."""
        label = getattr(self, "lbl_io_admin", None)
        if label is None:
            return
        if not IS_WINDOWS:
            label.configure(text="")
            return
        if self._is_admin():
            label.configure(
                text="\u2714 Administrator: I/O priority can be raised.",
                text_color=NEON_GREEN,
            )
            btn = getattr(self, "btn_io_elevate", None)
            if btn is not None:
                btn.pack_forget()
        else:
            label.configure(
                text=(
                    "\u26a0 Not an administrator: Windows only allows "
                    "lowering I/O priority (Normal / Low)."
                ),
                text_color=NEON_AMBER,
            )

    def _boost_restart_elevated(self):
        """Relaunch the app elevated, which is the only way to raise I/O or
        CPU priority above normal (SeIncreaseBasePriorityPrivilege is granted
        to elevated tokens only)."""
        if not IS_WINDOWS:
            return
        if self._is_admin():
            messagebox.showinfo(
                "I/O Priority", "Already running as administrator."
            )
            self._boost_refresh_admin_state()
            return
        if not messagebox.askyesno(
            "Restart as administrator",
            "Raising a process above normal I/O/CPU priority needs "
            "administrator rights.\n\n"
            "The app will close and reopen with a UAC prompt.\n"
            "Any boost you enabled is re-applied from the saved settings.",
        ):
            return
        script = os.path.abspath(sys.argv[0] or "")
        try:
            if getattr(sys, "frozen", False):
                cmd = f'Start-Process -FilePath "{sys.executable}" -Verb RunAs'
            else:
                cmd = (
                    f'Start-Process -FilePath "{sys.executable}" '
                    f'-ArgumentList \'"{script}"\' -Verb RunAs'
                )
            # Free the instance lock first: the new copy checks it on startup
            # and would otherwise report "already running" and exit.
            _release_single_instance_lock()
            subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    cmd,
                ],
                creationflags=CREATION_FLAGS,
            )
        except Exception as exc:
            log.debug("elevated relaunch failed: %s", exc)
            messagebox.showerror(
                "Restart as administrator",
                f"Could not restart with elevation:\n{exc}",
            )
            return
        self._shutdown()

    # ── Applied-now tracking for the I/O Priority panel ───────────────────
    def _io_record_applied(self, pid: int, level: str, previous=None):
        """Remember that I/O priority was actually changed on this process,
        together with the level it had before, so it can be restored.
        Safe to call from worker threads (the UI refresh is scheduled)."""
        try:
            name = psutil.Process(pid).name()
        except Exception:
            name = f"PID {pid}"
        key = f"{name} (PID {pid})"
        self._io_applied[key] = {
            "level": level,
            "previous": previous,
            "time": datetime.datetime.now().strftime("%H:%M:%S"),
            "pid": pid,
            "name": name,
        }
        try:
            self.after(0, self._io_refresh_applied)
        except Exception:
            pass

    def _io_refresh_applied(self):
        """Re-render the changed-now list (main thread).

        The table is hidden while empty so the I/O Priority card stays as
        compact as its neighbours; once entries exist it appears with a
        height that matches the number of entries (capped at 4 rows)."""
        tv = getattr(self, "tv_io_applied", None)
        if tv is None:
            return
        try:
            for iid in tv.get_children():
                tv.delete(iid)
            empty = getattr(self, "lbl_io_applied_empty", None)
            if not self._io_applied:
                tv.pack_forget()
                if empty is not None:
                    empty.pack(anchor="w", padx=10, pady=(0, 8))
                return
            tv.configure(height=min(len(self._io_applied), 4))
            tv.pack(fill="x", padx=10, pady=(4, 2))
            for i, info in enumerate(self._io_applied.values()):
                was = win_io_priority_name(info.get("previous"))
                tv.insert(
                    "", "end", iid=f"io{i}",
                    values=(
                        info["name"],
                        f"{was}\u2192{info['level']}",
                        info["time"],
                    ),
                )
            if empty is not None:
                empty.pack_forget()
        except Exception as exc:
            log.debug("io applied refresh: %s", exc)

    def _io_restore_applied(self):
        """Put every process in the list back to the priority it had before.

        The button used to be a ✖ Clear that only emptied the table and left
        Windows with the boosted priorities: the list said one thing and the
        system another.
        """
        restored = 0
        gone = 0
        failed = 0
        for info in list(self._io_applied.values()):
            pid = info.get("pid")
            previous = info.get("previous")
            if not pid or previous is None:
                failed += 1
                continue
            if not psutil.pid_exists(pid):
                gone += 1
                continue
            if win_set_io_priority(pid, win_io_priority_name(previous)):
                restored += 1
            else:
                failed += 1
        self._io_applied.clear()
        self._io_refresh_applied()
        lines = [f"Restored {restored} process(es) to their previous I/O priority."]
        if gone:
            lines.append(f"{gone} had already exited.")
        if failed:
            lines.append(f"{failed} could not be restored.")
        messagebox.showinfo("I/O Priority", "\n".join(lines))

    def _io_clear_applied(self):
        """Forget the list without touching Windows (kept for callers that
        only want to clean the table)."""
        self._io_applied.clear()
        self._io_refresh_applied()

    # ════════════════════════════════════════════════════════════════════════
    #  AUTOMATION ENGINE UI HANDLERS
    # ════════════════════════════════════════════════════════════════════════
    def _qos_run_ps(self, script: str) -> "subprocess.CompletedProcess | None":
        """Run a PowerShell script for QoS with admin rights. Returns None if not admin."""
        if not self._is_admin():
            messagebox.showerror(
                "Admin Required", "QoS operations require administrator privileges."
            )
            return None
        cmd = ["powershell", "-NoProfile", "-Command", script]
        try:
            return subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                creationflags=CREATION_FLAGS,
                timeout=10,
                check=False,
            )
        except Exception as exc:
            log.exception("QoS PowerShell command failed: %s", exc)
            return None

    def _qos_get_policy_status(self, policy_name: str) -> dict | None:
        """
        Actually queries Windows to confirm a NetQosPolicy exists and is active,
        instead of trusting the creation command's exit code alone. Returns the
        policy's live DSCP value, or None if no such policy currently exists.
        """
        script = (
            f'Get-NetQosPolicy -Name "{policy_name.replace(chr(39), chr(39)*2)}" -ErrorAction SilentlyContinue | '
            f"Select-Object Name,DSCPAction,AppPathNameMatchCondition | ConvertTo-Json -Compress"
        )
        res = self._qos_run_ps(script)
        if not res or res.returncode != 0 or not res.stdout.strip():
            return None
        try:
            data = json.loads(res.stdout.strip())
            return data if isinstance(data, dict) and data.get("Name") else None
        except Exception as exc:
            log.debug("Could not parse Get-NetQosPolicy output: %s", exc)
            return None

    def _qos_apply_settings(self, path: str):
        if path not in self.qos_managed_apps:
            return

        app_config = self.qos_managed_apps[path]
        app_config["enabled"] = True  # boost is ON — show in-game server info
        priority = app_config["priority_var"].get()
        is_blocked = app_config["fw_var"].get()

        priority_map = {
            "High": {"dscp": 46, "cpu": psutil.HIGH_PRIORITY_CLASS},
            "Medium": {"dscp": 34, "cpu": psutil.ABOVE_NORMAL_PRIORITY_CLASS},
            "Low": {"dscp": 10, "cpu": psutil.NORMAL_PRIORITY_CLASS},
        }
        dscp = priority_map[priority]["dscp"]
        cpu_prio = priority_map[priority]["cpu"]
        policy_name = f"NetMonQoS_{os.path.basename(path)}"
        # Escape single quotes for PowerShell — a path like "C:\Game's\app.exe"
        # would otherwise break the command or allow PS injection.
        ps_name = policy_name.replace("'", "''")
        ps_path = path.replace("'", "''")

        # --- Apply QoS Policy ---
        # NOTE: the previous version used "-AppPath" / "-DSCPValue", which are not
        # real parameters of New-NetQosPolicy (the actual cmdlet parameters are
        # -AppPathNameMatchCondition and -DSCPAction) — so the policy silently
        # failed to create, every single time. Fixed below.
        self._qos_run_ps(
            f'Remove-NetQosPolicy -Name "{ps_name}" -Confirm:$false -ErrorAction SilentlyContinue'
        )
        qos_script = (
            f'New-NetQosPolicy -Name "{ps_name}" '
            f'-AppPathNameMatchCondition "{ps_path}" -DSCPAction {dscp} -NetworkProfile All'
        )
        res = self._qos_run_ps(qos_script)

        msgs = []
        if res is None:
            msgs.append(
                "❌ Failed to create QoS policy: PowerShell command could not run (admin required)."
            )
        else:
            # Don't just trust returncode — actually re-query Windows to confirm
            # the policy exists and has the DSCP value we asked for.
            confirmed = self._qos_get_policy_status(policy_name)
            if confirmed:
                msgs.append(
                    f"✅ QoS policy '{policy_name}' verified active — DSCP {confirmed.get('DSCPAction')} ('{priority}' priority)."
                )
            elif res.returncode == 0:
                msgs.append(
                    "⚠️ QoS policy command reported success, but could not be verified via Get-NetQosPolicy."
                )
            else:
                err = (res.stderr or res.stdout or "unknown error").strip()
                msgs.append(f"❌ Failed to create QoS policy: {err}")
            msgs.append(
                "ℹ️ Note: DSCP tagging only prioritizes traffic on networks/routers that "
                "honor DSCP marks. On most home ISPs this alone won't reduce lag — pair it "
                "with a QoS-capable router for real effect."
            )

        # --- Apply Firewall Rule ---
        if is_blocked:
            self._fw_block_app_by_path(path, show_success_msg=False)
            msgs.append("🔒 Firewall: Application internet access is BLOCKED.")
        else:
            self._fw_unblock_app_by_path(path, show_success_msg=False)
            msgs.append("🔓 Firewall: Application internet access is ALLOWED.")

        # --- Apply CPU Priority ---
        try:
            found_proc = False
            for p in psutil.process_iter(["exe"]):
                if p.info["exe"] == path:
                    p.nice(cpu_prio)
                    msgs.append(
                        f"✅ CPU priority for running process (PID {p.pid}) set to '{priority}'."
                    )
                    found_proc = True
                    break
            if not found_proc:
                msgs.append(
                    "ℹ️ Game not running. CPU priority will be normal on next launch."
                )
        except Exception as e:
            msgs.append(f"⚠️ Could not set CPU priority: {e}")

        # --- Apply I/O Priority ---
        # Uses THIS app's own priority selection (High/Medium/Low), not the
        # unrelated global System Boost I/O dropdown — previously the global
        # value was applied here regardless of what the user picked for this
        # specific app, which was misleading.
        if IS_WINDOWS:
            io_level_map = {"High": "High", "Medium": "Normal", "Low": "Low"}
            io_val = io_level_map.get(priority, "Normal")
            io_count = self._apply_io_priority_to_path(path, io_val, silent=True)
            if io_count:
                msgs.append(
                    f"✅ I/O priority set to '{io_val}' for {io_count} running process(es)."
                )
            elif not found_proc:
                msgs.append(
                    "ℹ️ I/O priority will apply when the game is running."
                )

        messagebox.showinfo("Settings Applied", "\n\n".join(msgs))
        self._qos_refresh_managed_status()

