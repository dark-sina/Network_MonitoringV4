"""
netmon.tabs.ping_monitor
───────────────────────
Ping Monitor tab: continuous multi-host ping with live chart and stats.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class PingMonitorMixin:
    def _build_ping_monitor(self):
        t = self.t_ping
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        # ── Control bar ──────────────────────────────────────────────────
        ctrl = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER
        )
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        ctrl.grid_columnconfigure(0, weight=1)
        ctrl.grid_columnconfigure(1, weight=0)

        host_frame = ctk.CTkFrame(ctrl, fg_color="transparent")
        host_frame.grid(row=0, column=0, sticky="ew", padx=(14, 8), pady=12)
        host_frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            host_frame,
            text="🎯 Target Host / IP / Domain",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))

        self.ping_mon_host = ctk.CTkEntry(
            host_frame,
            placeholder_text="e.g. 8.8.8.8 or google.com",
            height=40,
            font=ctk.CTkFont(size=16),
        )
        self.ping_mon_host.insert(0, "8.8.8.8")
        self.ping_mon_host.grid(row=1, column=0, sticky="ew", pady=(0, 8))
        self.ping_mon_host.bind("<Return>", lambda _event: self._toggle_ping_monitor())

        preset_frame = ctk.CTkFrame(host_frame, fg_color="transparent")
        preset_frame.grid(row=2, column=0, sticky="w")
        for label, host in (
            ("⚡ Cloudflare", "1.1.1.1"),
            ("🔵 Google", "8.8.8.8"),
            ("🏠 Local", "localhost"),
        ):
            ctk.CTkButton(
                preset_frame,
                text=label,
                width=104,
                height=28,
                corner_radius=14,
                fg_color="#243448",
                hover_color="#2F4660",
                text_color="#F8FAFC",
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda h=host: self._set_ping_host_text(h),
            ).pack(side="left", padx=(0, 6))

        btn_frame = ctk.CTkFrame(ctrl, fg_color="transparent")
        btn_frame.grid(row=0, column=1, sticky="e", padx=(8, 14), pady=12)
        self.btn_ping_add = ctk.CTkButton(
            btn_frame,
            text="＋ Add",
            width=92,
            height=36,
            corner_radius=9,
            fg_color=NEON_BLUE,
            hover_color="#1A60DD",
            text_color="#FFF",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._ping_add_host,
        )
        self.btn_ping_add.pack(side="left", padx=4)
        self.btn_ping_remove = ctk.CTkButton(
            btn_frame,
            text="✕ Remove",
            width=92,
            height=36,
            corner_radius=9,
            fg_color=NEON_PINK,
            hover_color="#CC0055",
            text_color="#FFF",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._ping_remove_selected_host,
        )
        self.btn_ping_remove.pack(side="left", padx=4)
        self.btn_ping_toggle = ctk.CTkButton(
            btn_frame,
            text="▶ Start",
            width=112,
            height=36,
            corner_radius=9,
            fg_color=NEON_GREEN,
            hover_color="#00B85A",
            text_color="#000",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._toggle_ping_monitor,
        )
        self.btn_ping_toggle.pack(side="left", padx=4)

        # ── Body: chart (left) + metrics/hosts (right) ─────────────────────
        # Both columns AND both cards inside are fully weight-driven, so the
        # whole tab reflows cleanly at any window size (maximized, split-screen,
        # ultrawide, etc.) instead of clipping or leaving dead space.
        body = ctk.CTkFrame(t, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=8, pady=(0, 4))
        body.grid_columnconfigure(0, weight=3, uniform="ping_col")
        body.grid_columnconfigure(1, weight=2, uniform="ping_col")
        body.grid_rowconfigure(0, weight=1)

        # ── Chart card ───────────────────────────────────────────────────
        chart_card = self._card(body, row=0, col=0, padx=(0, 4))
        chart_card.grid_rowconfigure(1, weight=1)
        chart_card.grid_columnconfigure(0, weight=1)

        chart_hdr = ctk.CTkFrame(chart_card, fg_color="transparent")
        chart_hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
        self._section_title_inline(
            chart_hdr, "📈 LIVE LATENCY CHART (40 samples)", NEON_GREEN
        )
        self.lbl_ping_live_badge = ctk.CTkLabel(
            chart_hdr,
            text="○ IDLE",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_MUTED,
        )
        self.lbl_ping_live_badge.pack(side="right")

        self.ping_canvas = ctk.CTkCanvas(chart_card, bg="#07090F", highlightthickness=0)
        self.ping_canvas.grid(row=1, column=0, sticky="nsew", padx=12, pady=(6, 12))
        # Redraw the chart every time the canvas is resized (theme toggle,
        # window resize, tab layout change, ...) so it always fills the
        # available space instead of staying pinned to its first-paint size.
        self.ping_canvas.bind("<Configure>", self._on_ping_canvas_resize)

        # Chart elements are created once and only updated afterwards
        # (coords/colors), never recreated — keeps redraws cheap and smooth.
        dark_mode = ctk.get_appearance_mode() == "Dark"
        grid_color = BORDER[1] if dark_mode else BORDER[0]
        text_color = TEXT_MUTED[1] if dark_mode else TEXT_MUTED[0]

        self.ping_grid_lines = []
        self.ping_grid_labels = []
        for _ in range(4):
            self.ping_grid_lines.append(
                self.ping_canvas.create_line(0, 0, 0, 0, fill=grid_color, width=1)
            )
            self.ping_grid_labels.append(
                self.ping_canvas.create_text(
                    0, 0, text="", fill=text_color, font=(mono_family(), 11), anchor="e"
                )
            )

        # Soft filled area under the curve — drawn once, sits behind the
        # line/dot layers thanks to creation order.
        self.ping_chart_fill = self.ping_canvas.create_polygon(
            0, 0, 0, 0, fill=NEON_CYAN, stipple="gray12", outline=""
        )

        self.ping_chart_lines = [
            self.ping_canvas.create_line(0, 0, 0, 0, width=2.5, smooth=True)
            for _ in range(39)
        ]
        self.ping_chart_dots = [
            self.ping_canvas.create_oval(0, 0, 0, 0, outline="") for _ in range(10)
        ]
        self.ping_chart_texts = [
            self.ping_canvas.create_text(
                0, 0, text="", font=(mono_family(), 12, "bold"), anchor="s"
            )
            for _ in range(10)
        ]
        self.ping_info_text = self.ping_canvas.create_text(
            0,
            0,
            text="",
            fill=TEXT_PRIMARY[1] if dark_mode else TEXT_PRIMARY[0],
            font=(mono_family(), 13, "bold"),
            anchor="nw",
        )
        self._draw_ping_empty()

        # ── Metrics + hosts card ─────────────────────────────────────────
        stat_card = self._card(body, row=0, col=1, padx=(4, 0))
        stat_card.grid_columnconfigure(0, weight=1)
        stat_card.grid_rowconfigure(3, weight=1)
        self._section_title(stat_card, "📊 METRICS", NEON_PURPLE, row=0)

        # Compact 2-column metric grid — reflows nicely even when the card
        # is narrow (small window) since each cell just shrinks with it.
        stats_f = ctk.CTkFrame(stat_card, fg_color="transparent")
        stats_f.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))
        stats_f.grid_columnconfigure((0, 1), weight=1, uniform="pm")

        self._pm_metric_cells = {}
        metrics = (
            ("CURRENT", "lbl_pm_cur", NEON_CYAN),
            ("AVERAGE", "lbl_pm_avg", NEON_GREEN),
            ("MIN / MAX", "lbl_pm_minmax", NEON_AMBER),
            ("PACKET LOSS", "lbl_pm_loss", NEON_PINK),
        )
        for i, (label, attr, color) in enumerate(metrics):
            cell = ctk.CTkFrame(stats_f, fg_color=BG_SIDEBAR, corner_radius=10)
            cell.grid(row=i // 2, column=i % 2, sticky="nsew", padx=4, pady=4)
            ctk.CTkLabel(
                cell,
                text=label,
                font=ctk.CTkFont(size=12, weight="bold"),
                text_color=TEXT_MUTED,
            ).pack(anchor="w", padx=10, pady=(8, 0))
            lbl = ctk.CTkLabel(
                cell,
                text="—",
                font=ctk.CTkFont(family=mono_family(), size=24, weight="bold"),
                text_color=color,
            )
            lbl.pack(anchor="w", padx=10, pady=(0, 8))
            setattr(self, attr, lbl)

        pkts_cell = ctk.CTkFrame(stats_f, fg_color=BG_SIDEBAR, corner_radius=10)
        pkts_cell.grid(row=2, column=0, columnspan=2, sticky="nsew", padx=4, pady=4)
        pkts_row = ctk.CTkFrame(pkts_cell, fg_color="transparent")
        pkts_row.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(
            pkts_row,
            text="📦 PACKETS SENT",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left")
        self.lbl_pm_pkts = ctk.CTkLabel(
            pkts_row,
            text="0",
            font=ctk.CTkFont(family=mono_family(), size=17, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.lbl_pm_pkts.pack(side="right")

        self._section_title(stat_card, "📋 EVENT LOG", TEXT_MUTED, row=2)
        self.ping_log = ctk.CTkTextbox(
            stat_card,
            fg_color=BG_HEADER,
            font=(mono_family(), 14),
            text_color=NEON_GREEN,
            height=110,
        )
        self.ping_log.grid(row=2, column=0, sticky="ew", padx=14, pady=(28, 8))

        self._section_title(stat_card, "🖥 MONITORED HOSTS", NEON_BLUE, row=3)
        self.ping_hosts_container = ctk.CTkScrollableFrame(
            stat_card,
            fg_color="transparent",
            corner_radius=14,
        )
        self.ping_hosts_container.grid(row=3, column=0, sticky="nsew", padx=14, pady=(28, 8))
        self._refresh_ping_hosts_tree()

    def _on_ping_canvas_resize(self, _event=None):
        """Debounced <Configure> handler for the ping chart canvas.

        The chart draws itself from `winfo_width()/winfo_height()`, so every
        resize (window resize, sidebar toggle, theme switch, tab restore)
        just needs a cheap redraw to stay perfectly full-size — no fixed
        pixel dimensions anywhere.
        """
        if getattr(self, "_ping_resize_job", None):
            try:
                self.after_cancel(self._ping_resize_job)
            except Exception:
                pass
        self._ping_resize_job = self.after(60, self._redraw_ping_canvas)

    def _redraw_ping_canvas(self):
        self._ping_resize_job = None
        if not getattr(self, "ping_canvas", None) or not self.ping_canvas.winfo_exists():
            return
        has_data = bool(self.ping_history) and any(v > 0 for v in self.ping_history)
        if has_data:
            self._draw_ping_chart()
        else:
            self._draw_ping_empty()

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 6 — PORT SCANNER
    # ════════════════════════════════════════════════════════════════════════
    def _ping_header_worker(self):
        """Run pings in background thread and log them to the history DB."""
        if self.ping_worker_running:
            return  # previous run still in flight — never stack these threads
        self.ping_worker_running = True
        try:
            ms_g = precise_ping("1.1.1.1", timeout=2.0)
            ms_i = precise_ping("aparat.com", timeout=2.0)
            self.ping_global = (
                f"{int(round(ms_g))} ms" if ms_g is not None else "Timeout"
            )
            self.ping_iran = (
                f"{int(round(ms_i))} ms" if ms_i is not None else "Timeout"
            )
            self.history.record_ping("global (1.1.1.1)", ms_g)
            self.history.record_ping("iran (aparat.com)", ms_i)
        finally:
            self.ping_worker_running = False

    def _set_ping_host_text(self, host: str):
        self.ping_mon_host.delete(0, "end")
        self.ping_mon_host.insert(0, host)

    def _ping_add_host(self, host: str | None = None):
        host = (host or self.ping_mon_host.get().strip()).strip()
        if not host:
            return

        if host not in self.ping_monitored_hosts:
            self.ping_monitored_hosts.append(host)
            self.ping_host_stats[host] = {
                "history": deque([0.0] * 40, maxlen=40),
                "total_pkts": 0,
                "lost_pkts": 0,
                "last_ms": None,
                "last_status": "Idle",
            }

        self.ping_selected_host = host
        self.ping_mon_host.delete(0, "end")
        self.ping_mon_host.insert(0, host)
        self._refresh_ping_hosts_tree()

    def _ping_remove_selected_host(self):
        if not self.ping_selected_host:
            return
        if self.ping_selected_host in self.ping_monitored_hosts:
            self.ping_monitored_hosts.remove(self.ping_selected_host)
            self.ping_host_stats.pop(self.ping_selected_host, None)
        if self.ping_monitored_hosts:
            self.ping_selected_host = self.ping_monitored_hosts[0]
        else:
            self.ping_selected_host = None
            self.ping_history = deque([0.0] * 40, maxlen=40)
            self.total_pkts = 0
            self.lost_pkts = 0
            self._update_ping_ui(-1.0, None)
        self._refresh_ping_hosts_tree()
        self._update_ping_ui_for_selected()

    def _select_ping_host(self, host: str):
        if not host:
            return
        self.ping_selected_host = host
        self._update_ping_ui_for_selected()
        self._refresh_ping_hosts_tree()

    def _update_ping_ui_for_selected(self):
        if not self.ping_selected_host:
            self.lbl_pm_cur.configure(text="—", text_color=TEXT_MUTED)
            self.lbl_pm_avg.configure(text="—")
            self.lbl_pm_minmax.configure(text="—")
            self.lbl_pm_loss.configure(text="—", text_color=TEXT_MUTED)
            self.lbl_pm_pkts.configure(text="0")
            self._draw_ping_chart()
            return

        stats = self.ping_host_stats.get(self.ping_selected_host)
        if not stats:
            return

        self.ping_history = stats["history"]
        self.total_pkts = stats["total_pkts"]
        self.lost_pkts = stats["lost_pkts"]
        last_ms = stats.get("last_ms")
        if last_ms is None:
            self._update_ping_ui(-1.0, self.ping_selected_host)
        else:
            self._update_ping_ui(last_ms, self.ping_selected_host)

    def _refresh_ping_hosts_tree(self):
        if not self.ping_hosts_container:
            return

        for child in self.ping_hosts_container.winfo_children():
            child.destroy()
        self.ping_host_cards.clear()

        if not self.ping_monitored_hosts:
            empty = ctk.CTkFrame(self.ping_hosts_container, fg_color="transparent")
            empty.pack(fill="x", pady=8)
            ctk.CTkLabel(
                empty,
                text="No hosts added yet.\nAdd one above to start live monitoring.",
                font=ctk.CTkFont(size=15),
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(anchor="center")
            return

        inner = ctk.CTkFrame(self.ping_hosts_container, fg_color="transparent")
        inner.pack(fill="both", expand=True)

        for host in self.ping_monitored_hosts:
            stats = self.ping_host_stats.get(host, {})
            last_ms = stats.get("last_ms")
            total_pkts = stats.get("total_pkts", 0)
            lost_pkts = stats.get("lost_pkts", 0)
            loss_pct = int(lost_pkts / max(total_pkts, 1) * 100) if total_pkts else 0

            if last_ms is None:
                latency = "—"
                status = "Idle"
                color = TEXT_MUTED[1] if ctk.get_appearance_mode() == "Dark" else TEXT_MUTED[0]
            elif last_ms >= 0:
                latency = f"{last_ms:.1f} ms"
                status = "Up"
                color = NEON_GREEN if last_ms < 75 else (NEON_AMBER if last_ms < 170 else NEON_PINK)
            else:
                latency = "TIMEOUT"
                status = "Timeout"
                color = NEON_PINK

            selected = host == self.ping_selected_host
            card = ctk.CTkButton(
                inner,
                text=(
                    f"{host}\n"
                    f"Latency: {latency}\n"
                    f"Status: {status} | Packet loss: {loss_pct}% ({lost_pkts}/{total_pkts})"
                ),
                width=300,
                height=88,
                corner_radius=16,
                fg_color="#1D2A38" if not selected else "#1F4D78",
                hover_color="#274563" if not selected else "#256593",
                text_color="#F8FAFC",
                font=ctk.CTkFont(size=15, weight="bold"),
                command=lambda h=host: self._select_ping_host(h),
                anchor="w",
            )
            card.pack(fill="x", pady=(0, 6))
            self.ping_host_cards[host] = card
            card.configure(text_color=color if selected else "#F8FAFC")

    def _toggle_ping_monitor(self):
        if self.ping_looping:
            self.ping_looping = False
            self.btn_ping_toggle.configure(
                text="▶ Start", fg_color=NEON_GREEN, text_color="#000"
            )
            self._log(self.ping_log, "[ Ping monitor stopped ]\n")
            return

        host = self.ping_mon_host.get().strip()
        if host:
            self._ping_add_host(host)
        if not self.ping_monitored_hosts:
            messagebox.showwarning("Input", "Add at least one host to monitor.")
            return

        if self.ping_selected_host not in self.ping_monitored_hosts:
            self.ping_selected_host = self.ping_monitored_hosts[0]

        self.ping_looping = True
        self.btn_ping_toggle.configure(
            text="■ Stop", fg_color="#EF4444", text_color="#FFF"
        )
        self._log(
            self.ping_log,
            f"[ Monitoring {', '.join(self.ping_monitored_hosts)} ]\n",
        )
        self._refresh_ping_hosts_tree()
        self._update_ping_ui_for_selected()
        threading.Thread(target=self._ping_mon_worker, daemon=True).start()

    def _ping_mon_worker(self):
        """
        Pings every monitored host in parallel, once per round, using the
        raw-ICMP `precise_ping` engine (see native_ping/_ICMPEngine near the
        top of the file) instead of spawning a subprocess per host per round.

        Uses ONE persistent ThreadPoolExecutor for the whole monitoring
        session — the previous version created and tore down a new executor
        every single 0.5s round, which is unnecessary thread-spawn overhead.
        Round timing is also compensated: if a round takes longer than 0.5s
        (e.g. a host is slow to time out), the next round starts immediately
        instead of stacking an extra full 0.5s on top, keeping the sampling
        cadence steady.
        """
        with ThreadPoolExecutor(max_workers=8) as executor:
            while self.ping_looping:
                current_hosts = list(self.ping_monitored_hosts)
                if not current_hosts:
                    time.sleep(0.2)
                    continue

                round_start = time.perf_counter()
                futures = {
                    executor.submit(self._ping_one_host, host): host
                    for host in current_hosts
                }
                for fut in as_completed(futures):
                    if not self.ping_looping:
                        break
                    host, ms, stats = fut.result()
                    self.after(
                        0, lambda h=host, m=ms, s=stats: self._apply_ping_result(h, m, s)
                    )

                if not self.ping_looping:
                    break
                elapsed = time.perf_counter() - round_start
                remaining = 0.5 - elapsed
                if remaining > 0:
                    time.sleep(remaining)

    def _ping_one_host(self, host: str) -> tuple[str, float, dict]:
        """Pings a single host once and updates/returns its rolling stats.
        Runs inside the shared ThreadPoolExecutor — never touches the UI
        directly (that happens back on the main thread via `_apply_ping_result`)."""
        ms_raw = precise_ping(host, timeout=1.0)
        ms = ms_raw if ms_raw is not None else -1.0

        stats = self.ping_host_stats.setdefault(
            host,
            {
                "history": deque([0.0] * 40, maxlen=40),
                "total_pkts": 0,
                "lost_pkts": 0,
                "last_ms": None,
                "last_status": "Idle",
            },
        )
        if ms >= 0:
            stats["last_status"] = "Up"
        else:
            stats["last_status"] = "Timeout"
            stats["lost_pkts"] += 1

        stats["total_pkts"] += 1
        stats["last_ms"] = ms
        stats["history"].append(max(0.0, ms) if ms >= 0 else 0.0)
        return host, ms, stats

    def _apply_ping_result(self, host: str, ms: float, stats: dict):
        if not self.ping_looping:
            return

        self.ping_host_stats[host] = stats
        if self.ping_selected_host == host:
            self.ping_history = stats["history"]
            self.total_pkts = stats["total_pkts"]
            self.lost_pkts = stats["lost_pkts"]
            self._update_ping_ui(ms, host)
        self._refresh_ping_hosts_tree()

    def _update_ping_ui_for_host(self, host: str, ms: float):
        if self.ping_selected_host != host:
            return
        self._update_ping_ui(ms, host)

    def _update_ping_ui(self, ms: float, host: str | None = None):
        stats = self.ping_host_stats.get(self.ping_selected_host or host or "") if (self.ping_selected_host or host) else None
        if stats is not None:
            self.ping_history = stats["history"]
            self.total_pkts = stats["total_pkts"]
            self.lost_pkts = stats["lost_pkts"]

        valid = [v for v in self.ping_history if v > 0]
        avg = sum(valid) / len(valid) if valid else 0
        mn = min(valid) if valid else 0
        mx = max(valid) if valid else 0
        loss = int(self.lost_pkts / max(self.total_pkts, 1) * 100)

        if ms >= 0:
            col = NEON_GREEN if ms < 75 else (NEON_AMBER if ms < 170 else NEON_PINK)
            self.lbl_pm_cur.configure(text=f"{ms:.1f} ms", text_color=col)
        else:
            self.lbl_pm_cur.configure(text="TIMEOUT", text_color=NEON_PINK)

        self.lbl_pm_avg.configure(text=f"{avg:.1f}")
        self.lbl_pm_minmax.configure(text=f"{mn:.0f} / {mx:.0f}")
        self.lbl_pm_loss.configure(
            text=f"{loss}% ({self.lost_pkts}/{self.total_pkts})",
            text_color=NEON_PINK if loss > 5 else NEON_GREEN,
        )
        self.lbl_pm_pkts.configure(text=str(self.total_pkts))
        self._draw_ping_chart()
        prefix = f"[{host}] " if host else ""
        self._log(
            self.ping_log,
            f"  ▸ {prefix}{ms:.1f} ms\n" if ms >= 0 else f"  ✕ {prefix}TIMEOUT\n",
        )

    def _draw_ping_empty(self):
        # Hide all elements instead of deleting them
        if hasattr(self, "ping_chart_lines"):
            for item_id in (
                self.ping_grid_lines
                + self.ping_grid_labels
                + self.ping_chart_lines
                + self.ping_chart_dots
                + self.ping_chart_texts
                + [self.ping_info_text]
            ):
                self.ping_canvas.itemconfig(item_id, state="hidden")

        # Display a placeholder text — centered on the canvas's actual current
        # size (not a hardcoded pixel offset) and colored for the active
        # theme (previously always used the dark-mode muted color, which was
        # hard to read in light mode).
        dark_mode = ctk.get_appearance_mode() == "Dark"
        muted_color = TEXT_MUTED[1] if dark_mode else TEXT_MUTED[0]
        w = self.ping_canvas.winfo_width() or 520
        h = self.ping_canvas.winfo_height() or 200

        if not hasattr(self, "ping_placeholder_text"):
            self.ping_placeholder_text = self.ping_canvas.create_text(
                w // 2,
                h // 2,
                text="Start monitor to see live chart",
                fill=muted_color,
                font=("Segoe UI", 15),
            )
        else:
            self.ping_canvas.coords(self.ping_placeholder_text, w // 2, h // 2)
            self.ping_canvas.itemconfig(self.ping_placeholder_text, fill=muted_color)
        self.ping_canvas.itemconfig(self.ping_placeholder_text, state="normal")

    def _draw_ping_chart(self):
        # This is now an efficient update, not a full redraw
        if hasattr(self, "ping_placeholder_text"):
            self.ping_canvas.itemconfig(self.ping_placeholder_text, state="hidden")

        w = self.ping_canvas.winfo_width() or 520
        h = self.ping_canvas.winfo_height() or 200
        pad = 12
        # Materialize once (self.ping_history is a deque) — avoids calling
        # max() on it twice and gives O(1) indexed access below.
        data = list(self.ping_history)
        peak = max(data) if data else 0
        mv = peak if peak > 0 else 100

        # Draw grid lines with labels
        for i, (line_id, label_id) in enumerate(
            zip(self.ping_grid_lines, self.ping_grid_labels)
        ):
            y = pad + (h - 2 * pad) * i / 3
            self.ping_canvas.coords(line_id, pad, y, w - pad, y)
            self.ping_canvas.itemconfig(line_id, state="normal")
            label_val = int(mv * (3 - i) / 3)
            self.ping_canvas.coords(label_id, pad - 5, y)
            self.ping_canvas.itemconfig(label_id, text=f"{label_val}ms", state="normal")

        sx = (w - 2 * pad) / max(len(data) - 1, 1)
        pts = [
            (pad + i * sx, h - pad - (v / mv) * (h - 2 * pad))
            for i, v in enumerate(data)
        ]

        for i, line_id in enumerate(self.ping_chart_lines):
            v = data[i + 1]
            col = NEON_CYAN if v < 100 else (NEON_AMBER if v < 200 else NEON_PINK)
            self.ping_canvas.coords(
                line_id, pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1]
            )
            self.ping_canvas.itemconfig(line_id, fill=col, state="normal")

        for i, (dot_id, text_id) in enumerate(
            zip(self.ping_chart_dots, self.ping_chart_texts)
        ):
            data_idx = 30 + i
            px, py = pts[data_idx]
            v = data[data_idx]
            if v > 0:
                col = NEON_CYAN if v < 100 else (NEON_AMBER if v < 200 else NEON_PINK)
                self.ping_canvas.coords(dot_id, px - 3, py - 3, px + 3, py + 3)
                self.ping_canvas.itemconfig(dot_id, fill=col, state="normal")
                self.ping_canvas.coords(text_id, px, py - 12)
                self.ping_canvas.itemconfig(
                    text_id, text=f"{v:.0f}", fill=col, state="normal"
                )
            else:
                self.ping_canvas.itemconfig(dot_id, state="hidden")
                self.ping_canvas.itemconfig(text_id, state="hidden")

    # ════════════════════════════════════════════════════════════════════════
    #  PORT SCANNER
    # ════════════════════════════════════════════════════════════════════════
