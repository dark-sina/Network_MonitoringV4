"""
netmon.tabs.dashboard
────────────────────
Dashboard tab: live bandwidth chart, process table and connection lists.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class DashboardMixin:
    def _build_dashboard(self):
        t = self.t_dash
        t.grid_columnconfigure(0, weight=4, uniform="d")
        t.grid_columnconfigure(1, weight=5, uniform="d")
        t.grid_rowconfigure(0, weight=1)

        # Left column
        left = ctk.CTkFrame(t, fg_color="transparent")
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 8), pady=4)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=1)

        bw = self._card(left, row=0)
        bw.grid_rowconfigure(3, weight=1)
        self._section_title(bw, "📶 NETWORK THROUGHPUT", NEON_CYAN, row=0)

        sf = ctk.CTkFrame(bw, fg_color="transparent")
        sf.grid(row=1, column=0, pady=4)
        self.lbl_dl = ctk.CTkLabel(
            sf,
            text="▼ DL: 0.00 MB/s",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=NEON_CYAN,
        )
        self.lbl_dl.pack(side="left", padx=16)
        self.lbl_ul = ctk.CTkLabel(
            sf,
            text="▲ UL: 0.00 MB/s",
            font=ctk.CTkFont(size=17, weight="bold"),
            text_color=NEON_PINK,
        )
        self.lbl_ul.pack(side="left", padx=16)

        tf = ctk.CTkFrame(bw, fg_color=BG_SIDEBAR, corner_radius=8)
        tf.grid(row=2, column=0, pady=3, padx=20, sticky="ew")
        tf.grid_columnconfigure((0, 1), weight=1)
        self.lbl_total_dl = ctk.CTkLabel(
            tf,
            text="Total Recv: 0 B",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=NEON_CYAN,
        )
        self.lbl_total_dl.grid(row=0, column=0, pady=4)
        self.lbl_total_ul = ctk.CTkLabel(
            tf,
            text="Total Sent: 0 B",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=NEON_PINK,
        )
        self.lbl_total_ul.grid(row=0, column=1, pady=4)

        dark = ctk.get_appearance_mode() == "Dark"
        self.fig, (self.ax1, self.ax2) = plt.subplots(
            2,
            1,
            figsize=(5, 2.3),
            dpi=96,
            facecolor=BG_CARD[1] if dark else BG_CARD[0],
        )
        self.fig.tight_layout()
        self.fig.subplots_adjust(
            hspace=0.4, bottom=0.12, top=0.93, left=0.16, right=0.96
        )
        self.canvas_bw = FigureCanvasTkAgg(self.fig, bw)
        self.canvas_bw.get_tk_widget().grid(
            row=3, column=0, sticky="nsew", padx=14, pady=(4, 10)
        )

        # Right column
        right = ctk.CTkFrame(t, fg_color="transparent")
        right.grid(row=0, column=1, sticky="nsew", padx=(8, 0), pady=4)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        # Processes
        pc = self._card(right, row=0, pady=(0, 4))
        pc.grid_rowconfigure(1, weight=1)
        ph = ctk.CTkFrame(pc, fg_color="transparent")
        ph.grid(row=0, column=0, sticky="ew", padx=14, pady=7)
        self._section_title_inline(ph, "⚙️ PROCESSES", NEON_GREEN)
        ctk.CTkButton(
            ph,
            text="☠ Kill",
            width=70,
            height=26,
            fg_color="#7F1D1D",
            text_color="#FCA5A5",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.kill_proc,
        ).pack(side="left", padx=12)
        self.var_proc_q = ctk.StringVar()
        self.var_proc_q.trace_add("write", lambda *_: self.force_refresh())
        ctk.CTkEntry(
            ph,
            placeholder_text="Filter...",
            width=130,
            height=26,
            textvariable=self.var_proc_q,
        ).pack(side="right")

        cols = ("Process", "PID", "Network", "Conns", "CPU", "RAM", "Firewall")
        widths = (140, 50, 80, 50, 50, 60, 70)
        if not IS_WINDOWS:  # Hide Firewall column on non-Windows
            cols = cols[:-1]
            widths = widths[:-1]

        self.tv_proc = self._treeview(pc, cols, widths, row=1)
        self.tv_proc.bind("<Button-3>", self._show_proc_context_menu)
        # Double-click a process to open its live traffic chart
        self.tv_proc.bind(
            "<Double-1>", lambda _e: self._open_proc_traffic_chart()
        )
        self._refresh_proc_headers()  # Wire up click-to-sort on column headers

        # Context menu for processes
        self.proc_menu = Menu(
            self.tv_proc,
            tearoff=0,
            bg=BG_SIDEBAR[1],
            fg=TEXT_PRIMARY[1],
            activebackground=NEON_CYAN,
            activeforeground="#000",
            font=("Segoe UI", 13),
            postcommand=self._update_proc_context_menu,
        )
        self.proc_menu.add_command(label="Kill Process", command=self.kill_proc)
        self.proc_menu.add_command(
            label="📈 Live Traffic Chart", command=self._open_proc_traffic_chart
        )
        if IS_WINDOWS:
            self.proc_menu.add_separator()
            self.proc_menu.add_command(
                label="Block with Firewall", command=self._fw_block_from_menu
            )
            self.proc_menu.add_command(
                label="Unblock with Firewall", command=self._fw_unblock_from_menu
            )
        self.proc_menu.add_separator()
        self.proc_menu.add_command(label="Copy PID", command=self._copy_proc_pid)
        self.proc_menu.add_command(label="Copy Name", command=self._copy_proc_name)

        # Connections
        cc = self._card(right, row=1, pady=(4, 0))
        cc.grid_rowconfigure(1, weight=1)
        ch = ctk.CTkFrame(cc, fg_color="transparent")
        ch.grid(row=0, column=0, sticky="ew", padx=14, pady=7)
        self._section_title_inline(ch, "🔗 CONNECTIONS", NEON_PURPLE)
        ctk.CTkButton(
            ch,
            text="🗺 Geo Trace",
            width=100,
            height=26,
            fg_color=BG_CARD,
            text_color=NEON_PURPLE,
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self.geo_from_dashboard,
        ).pack(side="left", padx=12)
        self.var_conn_q = ctk.StringVar()
        self.var_conn_q.trace_add("write", lambda *_: self.force_refresh())
        ctk.CTkEntry(
            ch,
            placeholder_text="Filter...",
            width=130,
            height=26,
            textvariable=self.var_conn_q,
        ).pack(side="right")
        self.tv_conn = self._treeview(
            cc,
            ("Local Socket", "Remote", "State", "PID", "Risk"),
            (140, 150, 95, 52, 115),
            row=1,
        )
        # Right-click menu for connections (Geo Trace / copy)
        self.conn_menu = Menu(
            self.tv_conn,
            tearoff=0,
            bg=BG_SIDEBAR[1],
            fg=TEXT_PRIMARY[1],
            activebackground=NEON_CYAN,
            activeforeground="#000",
            font=("Segoe UI", 13),
        )
        self.conn_menu.add_command(
            label="🗺 Geo Trace", command=self.geo_from_dashboard
        )
        self.conn_menu.add_separator()
        self.conn_menu.add_command(label="Copy Local", command=self._copy_conn_local)
        self.conn_menu.add_command(label="Copy Remote", command=self._copy_conn_remote)
        self.tv_conn.bind("<Button-3>", self._show_conn_context_menu)

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 1.5 — HISTORY (SQLite-backed trends)
    # ════════════════════════════════════════════════════════════════════════
    def _update_dashboard(self, dl, ul, procs, norm, susp):
        self.lbl_uptime.configure(text=f"⏱ {self._uptime()}")
        self.lbl_dl.configure(text=f"▼ DL: {dl:.2f} MB/s")
        self.lbl_ul.configure(text=f"▲ UL: {ul:.2f} MB/s")
        self.lbl_myip.configure(text=f"IP: {self.current_ip}")
        self.lbl_global.configure(text=f"🌍 {self.ping_global}")
        self.lbl_iran.configure(text=f"🌐 {self.ping_iran}")
        self.lbl_total_dl.configure(text=f"Total Recv: {fmt_bytes(self.total_dl)}")
        self.lbl_total_ul.configure(text=f"Total Sent: {fmt_bytes(self.total_ul)}")
        alert_txt = f"⚠ {len(susp)} THREAT(S)" if susp else ""
        if alert_txt:
            if alert_txt != self._last_alert_text:
                # New threat — notify (bell + taskbar flash), not just text
                self._notify_user(alert_txt)
        else:
            # Only clear threat alerts; preserve automation/game alerts (🤖 / 🎮)
            cur = self.lbl_alert.cget("text") or ""
            if cur.startswith("⚠"):
                self.lbl_alert.configure(text="")
        self._last_alert_text = alert_txt
        self._draw_bw_plots()
        self._render_procs(procs)
        self._render_conns(norm, susp)

    def _init_bw_artists(self):
        """Create plot artists once; _draw_bw_plots will only update data."""
        dark = ctk.get_appearance_mode() == "Dark"
        pb = BG_CARD[1] if dark else BG_CARD[0]
        gc = BORDER[1] if dark else BORDER[0]
        tc = TEXT_MUTED[1] if dark else TEXT_MUTED[0]
        lc = NEON_CYAN

        # Clear axes efficiently before reusing
        for ax in (self.ax1, self.ax2):
            ax.clear()

        self.fig.patch.set_facecolor(pb)
        self._bw_artists = []
        self._bw_x = list(range(60))  # fixed 60-sample x-axis, reused every tick
        for ax, col in ((self.ax1, lc), (self.ax2, NEON_PINK)):
            ax.set_facecolor(pb)
            ax.tick_params(colors=tc, labelsize=10)
            ax.grid(True, color=gc, linestyle="--", linewidth=0.5)
            ax.yaxis.set_major_formatter(
                ticker.FuncFormatter(lambda v, _: fmt_bytes(v * 1_048_576))
            )
            for sp in ax.spines.values():
                sp.set_color(gc)
            (line,) = ax.plot(self._bw_x, [0.0] * 60, color=col, linewidth=1.8)
            fill = ax.fill_between(self._bw_x, [0.0] * 60, color=col, alpha=0.12)
            self._bw_artists.append((ax, line, fill, col))
        self._bw_dark = dark
        self.canvas_bw.draw_idle()

    def _draw_bw_plots(self):
        dark = ctk.get_appearance_mode() == "Dark"
        # Full reinit only on theme change
        if not hasattr(self, "_bw_artists") or dark != self._bw_dark:
            self._init_bw_artists()
            return  # Canvas already drawn in init

        # Unpack artists, which hold references to the plot elements
        (ax1, line1, old_fill1, col1), (ax2, line2, old_fill2, col2) = self._bw_artists

        # Update data for both plots
        dl_data = list(self.dl_hist)
        ul_data = list(self.ul_hist)

        line1.set_ydata(dl_data)
        line2.set_ydata(ul_data)

        # Efficiently remove and recreate the fill polygons
        old_fill1.remove()
        old_fill2.remove()
        x = self._bw_x
        new_fill1 = ax1.fill_between(x, dl_data, color=col1, alpha=0.12)
        new_fill2 = ax2.fill_between(x, ul_data, color=col2, alpha=0.12)
        self._bw_artists = [
            (ax1, line1, new_fill1, col1),
            (ax2, line2, new_fill2, col2),
        ]

        # OPTIMIZATION: Manually set y-limits instead of slow autoscaling
        max_val = max(max(dl_data), max(ul_data), 0.1)  # Avoid 0, get overall max
        y_limit = max_val * 1.15
        ax1.set_ylim(0, y_limit)
        ax2.set_ylim(0, y_limit)

        self.canvas_bw.draw_idle()

    def _render_procs(self, procs):
        # This method intelligently updates the treeview to prevent flickering and maintain a stable sort order.

        # 1. Filter processes based on the search query
        q = self.var_proc_q.get().lower()
        if q:
            visible_procs = [
                p
                for p in procs
                if (
                    q in p.name.lower()
                    or q in str(p.pid)
                    or (p.exe and q in os.path.basename(p.exe).lower())
                )
            ]
        else:
            visible_procs = procs

        visible_pids = {p.pid for p in visible_procs}
        all_pids = {p.pid for p in procs}
        current_map_pids = set(self.proc_tv_map.keys())

        # 2. Remove processes from map and treeview that have terminated
        for pid in current_map_pids - all_pids:
            if pid in self.proc_tv_map:
                try:
                    self.tv_proc.delete(self.proc_tv_map[pid])
                except Exception:
                    pass
                del self.proc_tv_map[pid]

        # 3. Detach items that are filtered out by the search query
        for pid, iid in self.proc_tv_map.items():
            if pid not in visible_pids and self.tv_proc.exists(iid):
                self.tv_proc.detach(iid)

        # 4. Iterate through visible processes to update, insert, and move to the correct sorted position
        for index, p_info in enumerate(visible_procs):
            pid = p_info.pid

            # Format values for display
            net_str = (
                f"{p_info.net_percent:.2f}%" if p_info.net_percent > 0.01 else "0.00%"
            )
            values = (
                p_info.name,
                pid,
                net_str,
                p_info.conns,
                f"{p_info.cpu:.1f}%",
                f"{p_info.ram:.1f} MB",
            )
            if IS_WINDOWS:
                fw_status = (
                    "Blocked"
                    if p_info.exe and p_info.exe in self.blocked_paths_cache
                    else "Allowed"
                )
                values += (fw_status,)

            if pid in self.proc_tv_map:
                iid = self.proc_tv_map[pid]
                if not self.tv_proc.exists(iid):  # Re-attach if it was filtered out
                    self.tv_proc.reattach(iid, "", index)
                self.tv_proc.item(iid, values=values)
                self.tv_proc.move(iid, "", index)  # Move to correct sorted position
            else:
                # New process, insert at the correct sorted index
                iid = self.tv_proc.insert("", index, values=values)
                self.proc_tv_map[pid] = iid

        # 5. Re-apply zebra striping for all visible items
        for i, iid in enumerate(self.tv_proc.get_children()):
            tag = "zebra" if i % 2 else ""
            self.tv_proc.item(iid, tags=(tag,))

        self.tv_proc.tag_configure("zebra", background=self._tv_zebra_bg)

    def _render_conns(self, norm, susp):
        prev_sel = None
        s = self.tv_conn.selection()
        if s:
            try:
                prev_local = self.tv_conn.item(s[0], "values")[0]
                prev_remote = self.tv_conn.item(s[0], "values")[1]
                prev_sel = (prev_local, prev_remote)
            except IndexError:
                prev_sel = None
        self.tv_conn.delete(*self.tv_conn.get_children())
        q = self.var_conn_q.get().lower()
        for i, c in enumerate(susp + norm):
            if q and (q not in c["local"].lower() and q not in c["remote"].lower()):
                continue
            tag = "alert" if "⚠" in c.get("flag", "") else ("zebra" if i % 2 else "")
            iid = self.tv_conn.insert(
                "",
                "end",
                values=(
                    c["local"],
                    c["remote"],
                    c["status"],
                    c["pid"],
                    c.get("flag", ""),
                ),
                tags=(tag,),
            )
            if prev_sel and c["local"] == prev_sel[0] and c["remote"] == prev_sel[1]:
                self.tv_conn.selection_set(iid)
        self.tv_conn.tag_configure("zebra", background=self._tv_zebra_bg)
        self.tv_conn.tag_configure(
            "alert", foreground=NEON_PINK, font=(mono_family(), 13, "bold")
        )
        # NOTE: ttk.Treeview has no tag_lower() (that's a tk.Text method) —
        # this used to raise AttributeError on EVERY connections render.
        # Selection priority is already handled by the style's "selected" map
        # in _apply_tv_style, so nothing else is needed here.

    def _sort_proc_column(self, col: str):
        """Handle a click on a Process-table column header: set/toggle sort order."""
        if self.proc_sort_col == col:
            self.proc_sort_reverse = not self.proc_sort_reverse
        else:
            self.proc_sort_col = col
            self.proc_sort_reverse = False
        self._refresh_proc_headers()
        self.force_refresh()

    def _refresh_proc_headers(self):
        """Redraw Process-table headers, showing an arrow on the active sort column."""
        for c in self.tv_proc["columns"]:
            if (
                c == "Firewall"
            ):  # Not a sortable numeric/text value derived from ProcessInfo
                continue
            label = c
            if c == self.proc_sort_col:
                label += " ▼" if self.proc_sort_reverse else " ▲"
            self.tv_proc.heading(
                c, text=label, command=lambda cc=c: self._sort_proc_column(cc)
            )

    def kill_proc(self):
        """Kill selected process with privilege check."""
        sel = self.tv_proc.selection()
        if not sel:
            messagebox.showwarning("Kill", "Select a process first.")
            return
        pid = int(self.tv_proc.item(sel[0], "values")[1])
        if not messagebox.askyesno("Kill Process", f"Terminate PID {pid}?"):
            return
        try:
            proc = psutil.Process(pid)
            # Safety: don't kill our own process
            if pid == os.getpid():
                messagebox.showerror("Error", "Cannot kill own process.")
                return
            proc.terminate()  # SIGTERM first (graceful)
            try:
                proc.wait(timeout=3)
            except psutil.TimeoutExpired:
                proc.kill()  # SIGKILL fallback
            messagebox.showinfo("Done", f"PID {pid} terminated.")
            self.force_refresh()
        except psutil.NoSuchProcess:
            messagebox.showinfo("Info", "Process already exited.")
        except psutil.AccessDenied:
            messagebox.showerror(
                "Permission Denied", "Run as administrator/root to kill this process."
            )
        except Exception as exc:
            log.error("kill_proc %d: %s", pid, exc)
            messagebox.showerror("Error", str(exc))

    # ════════════════════════════════════════════════════════════════════════
    #  SPEEDTEST (upload test واقعی)
    # ════════════════════════════════════════════════════════════════════════
    def _show_proc_context_menu(self, event):
        """Display the context menu for the process list."""
        iid = self.tv_proc.identify_row(event.y)
        if iid:
            self.tv_proc.selection_set(iid)
            self.proc_menu.post(event.x_root, event.y_root)

    def _show_conn_context_menu(self, event):
        """Display the context menu for the connections list."""
        iid = self.tv_conn.identify_row(event.y)
        if iid:
            self.tv_conn.selection_set(iid)
            self.conn_menu.post(event.x_root, event.y_root)

    def _copy_conn_local(self):
        sel = self.tv_conn.selection()
        if not sel:
            return
        self.clipboard_clear()
        self.clipboard_append(self.tv_conn.item(sel[0], "values")[0])

    def _copy_conn_remote(self):
        sel = self.tv_conn.selection()
        if not sel:
            return
        self.clipboard_clear()
        self.clipboard_append(self.tv_conn.item(sel[0], "values")[1])

    def _copy_proc_pid(self):
        sel = self.tv_proc.selection()
        if not sel:
            return
        pid = self.tv_proc.item(sel[0], "values")[1]
        self.clipboard_clear()
        self.clipboard_append(pid)

    def _copy_proc_name(self):
        sel = self.tv_proc.selection()
        if not sel:
            return
        name = self.tv_proc.item(sel[0], "values")[0]
        self.clipboard_clear()
        self.clipboard_append(name)

    def _update_proc_context_menu(self):
        """Dynamically enable/disable firewall menu items based on status."""
        if not IS_WINDOWS:
            return
        sel = self.tv_proc.selection()
        if not sel:
            self.proc_menu.entryconfigure("Block with Firewall", state="disabled")
            self.proc_menu.entryconfigure("Unblock with Firewall", state="disabled")
            return

        try:
            # The firewall status is the last value in the treeview row
            status = self.tv_proc.item(sel[0], "values")[-1]
            if status == "Blocked":
                self.proc_menu.entryconfigure("Block with Firewall", state="disabled")
                self.proc_menu.entryconfigure("Unblock with Firewall", state="normal")
            else:  # Allowed or N/A
                self.proc_menu.entryconfigure("Block with Firewall", state="normal")
                self.proc_menu.entryconfigure("Unblock with Firewall", state="disabled")
        except (IndexError, Exception):
            self.proc_menu.entryconfigure("Block with Firewall", state="disabled")
            self.proc_menu.entryconfigure("Unblock with Firewall", state="disabled")

    def _get_exe_path_from_selection(self) -> str | None:
        """Helper to get the executable path for the selected process."""
        sel = self.tv_proc.selection()
        if not sel:
            return None
        try:
            pid = int(self.tv_proc.item(sel[0], "values")[1])
            # Use the cached process object if possible
            if pid in self.proc_cache:
                return self.proc_cache[pid].exe()
            return psutil.Process(pid).exe()
        except (psutil.NoSuchProcess, psutil.AccessDenied, IndexError) as e:
            log.warning(f"Could not get exe path for selected process: {e}")
            return None

    # ════════════════════════════════════════════════════════════════════════
    #  PING MONITOR
    # ════════════════════════════════════════════════════════════════════════
    def _get_speeds(self):
        cn = psutil.net_io_counters()
        ct = time.time()
        dt = max(ct - self.prev_ts, 0.001)
        dl = max(0, (cn.bytes_recv - self.prev_net.bytes_recv) / dt / 1_048_576)
        ul = max(0, (cn.bytes_sent - self.prev_net.bytes_sent) / dt / 1_048_576)
        diff = NetworkDiff(
            bytes_recv=max(0, cn.bytes_recv - self.prev_net.bytes_recv),
            bytes_sent=max(0, cn.bytes_sent - self.prev_net.bytes_sent),
        )
        self.prev_net, self.prev_ts = cn, ct
        return dl, ul, diff, dt

    def _get_procs(
        self,
        diff: "NetworkDiff | None" = None,
        time_delta: float = 1.0,
        connections: list | None = None,
    ) -> list[ProcessInfo]:
        """
        Get a list of running user processes, grouped by executable path.

        Network-usage percent is now measured for real (via NetworkUsageMonitor,
        which reads actual socket/kernel byte counters — TCP ESTATS on Windows,
        `ss -tinp` on Linux, `nettop` on macOS). It is NOT derived from disk
        read/write activity anymore.

        `connections` (optional): a pre-fetched list from psutil.net_connections
        (kind="inet"). When the caller (the monitoring loop) already fetched
        this once for the tick, passing it in here avoids a second, redundant
        call to the same relatively expensive syscall.
        """
        procs = []
        cpu_cores = psutil.cpu_count(logical=True) or 1  # Avoid ZeroDivisionError
        time_delta = max(time_delta, 0.001)

        try:
            if connections is None:
                try:
                    connections = psutil.net_connections(kind="inet")
                except (psutil.AccessDenied, RuntimeError):
                    connections = []

            # 1. Map PIDs to their actual connection objects (fixes: this previously
            #    only touched the defaultdict key, so every process always showed 0 conns).
            pid_to_conns = defaultdict(list)
            for conn in connections:
                if conn.pid:
                    pid_to_conns[conn.pid].append(conn)

            # 2. REAL per-process network usage, straight from the kernel/socket
            #    layer — independent of the total system dl/ul numbers and
            #    independent of disk I/O. Reuses the same `connections` list
            #    above instead of the Windows backend issuing its own separate
            #    psutil.net_connections() call.
            net_percent_by_pid = self.net_usage_monitor.sample(
                self.link_speed_bps, connections=connections
            )
            self.last_net_usage_by_pid = net_percent_by_pid  # cached for the Game Boost tab's live traffic display

            attrs = ["pid", "name", "exe", "username", "cpu_percent", "memory_info"]
            if not IS_WINDOWS:
                attrs.append("uids")

            # Single process enumeration — cpu/mem info is fetched once per tick.
            snapshot = list(psutil.process_iter(attrs=attrs, ad_value=None))

            # Build a full exe-path -> [pids] map from this SAME snapshot (all
            # processes, not just "user" ones) and cache it on the instance so
            # the Game Boost tab's status refresher can reuse it instead of
            # running its own separate psutil.process_iter() scan every tick.
            exe_to_pids: dict[str, list[int]] = defaultdict(list)
            for p in snapshot:
                exe_path = p.info.get("exe")
                if exe_path:
                    exe_to_pids[exe_path].append(p.pid)
            self._last_exe_to_pids = exe_to_pids

            # Populate proc_cache — it was previously only ever read and
            # pruned, never written, so _get_exe_path_from_selection always
            # fell back to a fresh psutil.Process(pid).exe() lookup.
            self.proc_cache = {p.pid: p for p in snapshot}

            # 3. Group processes and attach their real network usage
            grouped_procs = defaultdict(
                lambda: {
                    "pids": [],
                    "cpu": 0.0,
                    "ram": 0.0,
                    "name": "",
                    "net_percent": 0.0,
                }
            )

            for p in snapshot:
                pid = p.pid
                try:
                    p_info = p.info
                    exe_path = p_info.get("exe")
                    if not exe_path or pid == os.getpid():
                        continue

                    is_user_app = False
                    if IS_WINDOWS:
                        p_name = p_info.get("name") or ""
                        if (
                            p_info.get("username")
                            and not p_info["username"].startswith(
                                ("NT AUTHORITY\\", "AUTORITE NT\\")
                            )
                            and p_name not in WIN_SYSTEM_PROCS
                        ):
                            is_user_app = True
                    else:
                        if p_info.get("uids") and p_info["uids"].real >= 1000:
                            is_user_app = True
                    if not is_user_app:
                        continue

                    key = exe_path
                    grouped_procs[key]["pids"].append(pid)
                    # cpu_percent can be None (process died mid-snapshot, or
                    # ad_value=None from process_iter) — guard it or the whole
                    # process list silently dies with a TypeError that tick.
                    grouped_procs[key]["cpu"] += (
                        (p_info.get("cpu_percent") or 0.0) / cpu_cores
                    )
                    grouped_procs[key]["ram"] += (
                        (p_info.get("memory_info").rss / 1_048_576)
                        if p_info.get("memory_info")
                        else 0.0
                    )
                    grouped_procs[key]["net_percent"] += net_percent_by_pid.get(
                        pid, {}
                    ).get("percent", 0.0)
                    if not grouped_procs[key]["name"]:
                        grouped_procs[key]["name"] = p_info.get("name", "unknown")

                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    continue

            for exe, data in grouped_procs.items():
                total_conns = sum(
                    len(pid_to_conns.get(pid, [])) for pid in data["pids"]
                )
                remotes = {
                    c.raddr.ip
                    for pid in data["pids"]
                    for c in pid_to_conns.get(pid, [])
                    if c.raddr
                }

                procs.append(
                    ProcessInfo(
                        pid=data["pids"][0],
                        name=data["name"][:20],
                        cpu=data["cpu"],
                        ram=data["ram"],
                        conns=total_conns,
                        remotes=list(remotes)[:2],
                        exe=exe,
                        net_percent=data["net_percent"],
                    )
                )

        except Exception as exc:
            log.debug("get_procs: %s", exc)

        # Sort by whichever column the user clicked in the header (default: name,
        # matching the previous always-alphabetical behavior).
        sort_key_map = {
            "Process": lambda p: p.name.lower(),
            "PID": lambda p: p.pid,
            "Network": lambda p: p.net_percent,
            "Conns": lambda p: p.conns,
            "CPU": lambda p: p.cpu,
            "RAM": lambda p: p.ram,
        }
        key_func = sort_key_map.get(self.proc_sort_col, sort_key_map["Process"])
        procs.sort(key=key_func, reverse=self.proc_sort_reverse)
        return procs

    def _get_conns(self, connections: list | None = None) -> tuple[list, list]:
        """
        `connections` (optional): a pre-fetched list from psutil.net_connections
        (kind="inet"), shared with the same tick's _get_procs() call to avoid
        fetching the connection table from the kernel twice per second.
        """
        norm, susp = [], []
        try:
            if connections is None:
                connections = psutil.net_connections(kind="inet")
            for cn in connections:
                if cn.status in ("CLOSED", "TIME_WAIT", "LISTEN"):
                    continue
                loc = f"{cn.laddr.ip}:{cn.laddr.port}" if cn.laddr else "–"
                rem = f"{cn.raddr.ip}:{cn.raddr.port}" if cn.raddr else "–"
                flag = (
                    f"⚠ PORT {cn.raddr.port}"
                    if cn.raddr and cn.raddr.port in SUSPICIOUS_PORTS
                    else ""
                )
                item = {
                    "local": loc,
                    "remote": rem,
                    "status": cn.status,
                    "pid": cn.pid or "–",
                    "flag": flag,
                }
                (susp if flag else norm).append(item)
        except (psutil.AccessDenied, RuntimeError) as exc:
            log.debug("get_conns: %s", exc)
        return norm[:40], susp

