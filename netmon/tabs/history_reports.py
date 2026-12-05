"""
netmon.tabs.history_reports
──────────────────────────
History tab: 24h/7d history charts plus the daily HTML/PDF report generator.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class HistoryReportsMixin:
    def _build_history(self):
        t = self.t_history
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        chart_card = self._card(t, row=0, padx=6, pady=4)
        chart_card.grid_rowconfigure(1, weight=1)
        hdr = ctk.CTkFrame(chart_card, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", padx=14, pady=(10, 2))
        self._section_title_inline(hdr, "📈 BANDWIDTH — LAST 24 HOURS", NEON_CYAN)
        ctk.CTkButton(
            hdr, text="🔄 Refresh", width=90, height=28,
            command=self._refresh_history,
        ).pack(side="right")
        self.btn_report = ctk.CTkButton(
            hdr, text="📄 Daily Report", width=110, height=28,
            fg_color=NEON_PURPLE, hover_color="#9A30F0", text_color="#FFF",
            command=self._report_choose,
        )
        self.btn_report.pack(side="right", padx=(0, 6))

        dark = ctk.get_appearance_mode() == "Dark"
        self.hist_fig, self.hist_ax = plt.subplots(
            1, 1, figsize=(7, 2.4), dpi=96,
            facecolor=BG_CARD[1] if dark else BG_CARD[0],
        )
        self.hist_ax.set_facecolor(BG_CARD[1] if dark else BG_CARD[0])
        self.hist_fig.tight_layout()
        self.hist_fig.subplots_adjust(bottom=0.2, left=0.1, right=0.97, top=0.88)
        self.hist_canvas = FigureCanvasTkAgg(self.hist_fig, chart_card)
        self.hist_canvas.get_tk_widget().grid(
            row=1, column=0, sticky="nsew", padx=12, pady=(4, 10)
        )

        stats_card = self._card(t, row=1, padx=6, pady=4)
        stats_card.grid_rowconfigure(1, weight=1)
        self._section_title(stats_card, "📡 PING STATS — LAST 24 HOURS", NEON_GREEN, row=0)
        self.tv_hist_ping = self._treeview(
            stats_card,
            ("Host", "Samples", "Min ms", "Avg ms", "Max ms", "Loss %"),
            (200, 80, 70, 70, 70, 70),
            row=1,
        )

        hosts_card = self._card(t, row=2, padx=6, pady=4)
        hosts_card.grid_rowconfigure(1, weight=1)
        self._section_title(
            hosts_card, "🌐 CONNECTED HOSTS — LAST 7 DAYS", NEON_PURPLE, row=0
        )
        self.tv_hist_hosts = self._treeview(
            hosts_card,
            ("Host", "Port", "Process", "First", "Last", "Times"),
            (150, 55, 130, 85, 85, 55),
            row=1,
        )
        self._refresh_history()

    def _refresh_history(self):
        threading.Thread(target=self._history_worker, daemon=True).start()

    def _history_worker(self):
        rows = self.history.bandwidth_since(86400)
        stats = self.history.ping_stats(86400)
        hosts = self.history.conn_history(7)
        self._safe_after(
            0,
            lambda r=rows, s=stats, h=hosts: self._update_history_ui(r, s, h),
        )

    def _update_history_ui(self, rows, stats, hosts=None):
        if not hasattr(self, "hist_ax"):
            return
        dark = ctk.get_appearance_mode() == "Dark"
        pb = BG_CARD[1] if dark else BG_CARD[0]
        gc = BORDER[1] if dark else BORDER[0]
        tc = TEXT_MUTED[1] if dark else TEXT_MUTED[0]
        ax = self.hist_ax
        ax.clear()
        ax.set_facecolor(pb)
        for sp in ax.spines.values():
            sp.set_color(gc)
        ax.tick_params(colors=tc, labelsize=9)
        ax.grid(True, color=gc, linestyle="--", linewidth=0.5)
        self.hist_fig.patch.set_facecolor(pb)
        if rows:
            step = max(1, len(rows) // 1000)  # downsample for drawing speed
            pts = rows[::step]
            t0 = pts[0][0]
            x = [(t - t0) / 60.0 for t, _dl, _ul in pts]
            ax.plot(x, [r[1] for r in pts], color=NEON_CYAN, linewidth=1.2, label="DL MB/s")
            ax.plot(x, [r[2] for r in pts], color=NEON_PINK, linewidth=1.2, label="UL MB/s")
            ax.legend(loc="upper left", fontsize=8, labelcolor=tc, frameon=False)
            ax.set_xlabel(
                f"minutes ago · oldest {datetime.datetime.fromtimestamp(t0).strftime('%H:%M')}",
                color=tc, fontsize=9,
            )
        else:
            ax.text(
                0.5, 0.5, "No data yet — history collects every ~5 s",
                transform=ax.transAxes, ha="center", color=tc, fontsize=12,
            )
        self.hist_canvas.draw_idle()

        self.tv_hist_ping.delete(*self.tv_hist_ping.get_children())
        for row in stats:
            if row["samples"] == 0:
                continue
            loss = row["lost"] / row["samples"] * 100
            self.tv_hist_ping.insert(
                "",
                "end",
                values=(
                    row["host"],
                    row["samples"],
                    f"{row['min'] or 0:.0f}",
                    f"{row['avg'] or 0:.0f}",
                    f"{row['max'] or 0:.0f}",
                    f"{loss:.0f}%",
                ),
            )

        hosts = hosts or []
        self.tv_hist_hosts.delete(*self.tv_hist_hosts.get_children())
        for h in hosts:
            self.tv_hist_hosts.insert(
                "",
                "end",
                values=(
                    h["ip"],
                    h["port"],
                    h["proc"],
                    h["first"],
                    h["last"],
                    h["times"],
                ),
            )

    # ════════════════════════════════════════════════════════════════════════
    #  DAILY REPORT (HTML / PDF) — matplotlib only, no extra dependencies
    # ════════════════════════════════════════════════════════════════════════
    def _report_choose(self):
        menu = Menu(self, tearoff=0, bg=BG_SIDEBAR[1], fg=TEXT_PRIMARY[1])
        menu.add_command(
            label="HTML Report", command=lambda: self._generate_daily_report("html")
        )
        menu.add_command(
            label="PDF Report", command=lambda: self._generate_daily_report("pdf")
        )
        try:
            x = self.btn_report.winfo_rootx()
            y = self.btn_report.winfo_rooty() + self.btn_report.winfo_height()
        except Exception:
            x = y = 0
        menu.post(x, y)

    def _generate_daily_report(self, fmt: str):
        """Build a daily report in a worker thread (thread-safe Figure objects)."""
        threading.Thread(target=self._report_worker, args=(fmt,), daemon=True).start()

    def _report_worker(self, fmt: str):
        try:
            now = datetime.datetime.now()
            ts = now.strftime("%Y-%m-%d %H:%M:%S")
            bw = self.history.bandwidth_since(86400)
            pings = self.history.ping_stats(86400)
            gw, _dns = get_gateway_and_dns()

            # Snapshot of the heaviest network processes right now
            top_procs = []
            try:
                for p in self._get_procs():
                    usage = self.last_net_usage_by_pid.get(p.pid, {})
                    top_procs.append(
                        {
                            "name": p.name,
                            "pid": p.pid,
                            "net": p.net_percent,
                            "dl": usage.get("bytes_in_ps", 0.0),
                            "ul": usage.get("bytes_out_ps", 0.0),
                        }
                    )
                top_procs.sort(key=lambda r: r["net"], reverse=True)
                top_procs = top_procs[:10]
            except Exception as exc:
                log.debug("report process snapshot failed: %s", exc)

            totals = self._report_totals(bw)
            path = (
                self._report_write_pdf(ts, bw, pings, top_procs, totals, gw)
                if fmt == "pdf"
                else self._report_write_html(ts, bw, pings, top_procs, totals, gw)
            )

            def done():
                messagebox.showinfo("Report", f"Saved:\n{path}")
                try:
                    if IS_WINDOWS:
                        os.startfile(path)
                    else:
                        subprocess.Popen(
                            ["open" if IS_MACOS else "xdg-open", path]
                        )
                except Exception:
                    pass

            self._safe_after(0, done)
        except Exception as exc:
            log.exception("report generation failed: %s", exc)
            self._safe_after(0, lambda e=exc: messagebox.showerror("Report Error", str(e)))

    @staticmethod
    def _report_totals(bw):
        if not bw:
            return {"dl_max": 0.0, "ul_max": 0.0, "dl_avg": 0.0, "ul_avg": 0.0,
                    "dl_total_mb": 0.0, "ul_total_mb": 0.0, "samples": 0}
        dls = [r[1] for r in bw]
        uls = [r[2] for r in bw]
        dt = max((bw[1][0] - bw[0][0]) if len(bw) > 1 else 5.0, 1.0)
        return {
            "dl_max": max(dls), "ul_max": max(uls),
            "dl_avg": sum(dls) / len(dls), "ul_avg": sum(uls) / len(uls),
            "dl_total_mb": sum(dls) * dt, "ul_total_mb": sum(uls) * dt,
            "samples": len(bw),
        }

    @staticmethod
    def _report_chart_png(bw) -> str:
        """Bandwidth chart as a base64 PNG data URI (thread-safe, no pyplot)."""
        import base64
        import io

        fig = Figure(figsize=(9, 3), dpi=110, facecolor="#FFFFFF")
        ax = fig.add_subplot(111)
        ax.set_facecolor("#FFFFFF")
        if bw:
            step = max(1, len(bw) // 800)
            pts = bw[::step]
            x = list(range(len(pts)))
            ax.plot(x, [r[1] for r in pts], color=NEON_CYAN, linewidth=1.4, label="DL MB/s")
            ax.plot(x, [r[2] for r in pts], color=NEON_PINK, linewidth=1.4, label="UL MB/s")
            ax.legend(fontsize=9)
        else:
            ax.text(0.5, 0.5, "No bandwidth data yet", ha="center", va="center",
                    transform=ax.transAxes, color="#666666")
        ax.grid(True, color="#E0E0E0", linestyle="--", linewidth=0.6)
        ax.set_xlabel("sample #")
        FigureCanvasAgg(fig)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        fig.clear()
        return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    def _report_write_html(self, ts, bw, pings, top_procs, totals, gw) -> str:
        """Write a self-contained styled HTML report. Returns absolute path."""
        fn = f"netmon_report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        chart = self._report_chart_png(bw)
        total_gb = (totals["dl_total_mb"] + totals["ul_total_mb"]) / 1024.0

        ping_rows = "".join(
            f"<tr><td>{p['host']}</td><td>{p['samples']}</td>"
            f"<td>{p['min'] or 0:.0f}</td><td>{p['avg'] or 0:.0f}</td>"
            f"<td>{p['max'] or 0:.0f}</td>"
            f"<td>{p['lost'] / p['samples'] * 100:.0f}%</td></tr>"
            for p in pings if p["samples"]
        ) or "<tr><td colspan=6>No ping data in the last 24h.</td></tr>"

        proc_rows = "".join(
            f"<tr><td>{p['name']}</td><td>{p['pid']}</td><td>{p['net']:.2f}%</td>"
            f"<td>{fmt_speed(p['dl'])}</td><td>{fmt_speed(p['ul'])}</td></tr>"
            for p in top_procs
        ) or "<tr><td colspan=5>No process data.</td></tr>"

        html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Network Monitor — Daily Report</title>
<style>
  body {{ font-family: "Segoe UI", Tahoma, sans-serif; background: #0C1117; color: #E6EAEF; margin: 24px; }}
  h1 {{ color: #0891B2; font-family: "Cascadia Mono", Consolas, "Courier New", monospace; }}
  h2 {{ color: #2EA043; border-bottom: 1px solid #30363D; padding-bottom: 4px; }}
  .meta {{ color: #8B949E; margin-bottom: 18px; }}
  .cards {{ display: flex; gap: 12px; margin: 12px 0; flex-wrap: wrap; }}
  .card {{ background: #161B22; border: 1px solid #30363D; border-radius: 10px; padding: 12px 16px; }}
  .card b {{ color: #0891B2; font-size: 13px; display: block; }}
  .card span {{ font-family: "Cascadia Mono", Consolas, "Courier New", monospace; font-size: 17px; }}
  img {{ max-width: 100%; border: 1px solid #30363D; border-radius: 8px; }}
  table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
  th {{ background: #30363D; color: #0891B2; text-align: left; padding: 6px 10px; }}
  td {{ border-bottom: 1px solid #21262d; padding: 5px 10px; font-family: "Cascadia Mono", Consolas, "Courier New", monospace; }}
</style></head><body>
<h1>◈ NETWORK MONITOR — DAILY REPORT</h1>
<div class="meta">Generated {ts} &nbsp;·&nbsp; Gateway: {gw} &nbsp;·&nbsp; Local: {self.current_ip}</div>
<div class="cards">
  <div class="card"><b>DL MAX / AVG</b><span>{totals['dl_max']:.2f} / {totals['dl_avg']:.2f} MB/s</span></div>
  <div class="card"><b>UL MAX / AVG</b><span>{totals['ul_max']:.2f} / {totals['ul_avg']:.2f} MB/s</span></div>
  <div class="card"><b>TRANSFERRED (24h)</b><span>{total_gb:.2f} GB</span></div>
  <div class="card"><b>SAMPLES</b><span>{totals['samples']}</span></div>
</div>
<h2>📈 Bandwidth — last 24 hours</h2>
<img src="{chart}" alt="bandwidth chart">
<h2>📡 Ping stats — last 24 hours</h2>
<table><thead><tr><th>Host</th><th>Samples</th><th>Min ms</th><th>Avg ms</th><th>Max ms</th><th>Loss %</th></tr></thead>
<tbody>{ping_rows}</tbody></table>
<h2>⚙️ Top network processes (snapshot)</h2>
<table><thead><tr><th>Process</th><th>PID</th><th>Net %</th><th>DL</th><th>UL</th></tr></thead>
<tbody>{proc_rows}</tbody></table>
</body></html>"""
        with open(fn, "w", encoding="utf-8") as fh:
            fh.write(html)
        return os.path.abspath(fn)

    def _report_write_pdf(self, ts, bw, pings, top_procs, totals, gw) -> str:
        """Write a PDF report via matplotlib PdfPages. Returns absolute path."""
        from matplotlib.backends.backend_pdf import PdfPages

        fn = f"netmon_report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        with PdfPages(fn) as pdf:
            # ── Page 1: title + bandwidth chart + summary ──────────────────
            fig = Figure(figsize=(11, 8.5), facecolor="white")
            fig.suptitle("NETWORK MONITOR — DAILY REPORT", fontsize=18, color=NEON_CYAN)
            ax_chart = fig.add_subplot(211)
            ax_chart.set_facecolor("white")
            if bw:
                step = max(1, len(bw) // 800)
                pts = bw[::step]
                x = list(range(len(pts)))
                ax_chart.plot(x, [r[1] for r in pts], color=NEON_CYAN, linewidth=1.2, label="DL MB/s")
                ax_chart.plot(x, [r[2] for r in pts], color=NEON_PINK, linewidth=1.2, label="UL MB/s")
                ax_chart.legend(fontsize=9)
            else:
                ax_chart.text(0.5, 0.5, "No bandwidth data yet", ha="center",
                              transform=ax_chart.transAxes)
            ax_chart.grid(True, color="#DDDDDD", linestyle="--", linewidth=0.5)
            ax_chart.set_title("Bandwidth — last 24 hours")

            ax_sum = fig.add_subplot(212)
            ax_sum.axis("off")
            lines = [
                f"Generated: {ts}",
                f"Gateway: {gw}   |   Local IP: {self.current_ip}",
                "",
                f"Download  — max {totals['dl_max']:.2f} MB/s, avg {totals['dl_avg']:.2f} MB/s",
                f"Upload    — max {totals['ul_max']:.2f} MB/s, avg {totals['ul_avg']:.2f} MB/s",
                f"Transferred (24h): {(totals['dl_total_mb'] + totals['ul_total_mb']) / 1024:.2f} GB",
                f"Samples: {totals['samples']}",
            ]
            ax_sum.text(0.02, 0.95, "\n".join(lines), va="top", fontsize=11,
                        family="monospace")
            FigureCanvasAgg(fig)
            fig.tight_layout(rect=(0, 0, 1, 0.94))
            pdf.savefig(fig)
            fig.clear()

            # ── Page 2: ping stats table ──────────────────────────────────
            fig2 = Figure(figsize=(11, 8.5), facecolor="white")
            fig2.suptitle("PING STATS — LAST 24 HOURS", fontsize=14, color=NEON_GREEN)
            ax2 = fig2.add_subplot(111)
            ax2.axis("off")
            cell_text = [
                [p["host"], str(p["samples"]), f"{p['min'] or 0:.0f}",
                 f"{p['avg'] or 0:.0f}", f"{p['max'] or 0:.0f}",
                 f"{p['lost'] / p['samples'] * 100:.0f}%"]
                for p in pings if p["samples"]
            ] or [["(no data)", "", "", "", "", ""]]
            ax2.table(
                cellText=cell_text,
                colLabels=["Host", "Samples", "Min ms", "Avg ms", "Max ms", "Loss %"],
                loc="upper left", cellLoc="left",
            )
            FigureCanvasAgg(fig2)
            pdf.savefig(fig2)
            fig2.clear()

            # ── Page 3: top processes table ───────────────────────────────
            fig3 = Figure(figsize=(11, 8.5), facecolor="white")
            fig3.suptitle("TOP NETWORK PROCESSES (SNAPSHOT)", fontsize=14, color=NEON_PURPLE)
            ax3 = fig3.add_subplot(111)
            ax3.axis("off")
            cell_text = [
                [p["name"], str(p["pid"]), f"{p['net']:.2f}%",
                 fmt_speed(p["dl"]), fmt_speed(p["ul"])]
                for p in top_procs
            ] or [["(no process data)", "", "", "", ""]]
            ax3.table(
                cellText=cell_text,
                colLabels=["Process", "PID", "Net %", "DL", "UL"],
                loc="upper left", cellLoc="left",
            )
            FigureCanvasAgg(fig3)
            pdf.savefig(fig3)
            fig3.clear()
        return os.path.abspath(fn)

    # ════════════════════════════════════════════════════════════════════════
    #  PER-PROCESS LIVE TRAFFIC CHART
    # ════════════════════════════════════════════════════════════════════════
    def _open_proc_traffic_chart(self):
        sel = self.tv_proc.selection()
        if not sel:
            messagebox.showwarning("Selection", "Select a process first.")
            return
        try:
            pid = int(self.tv_proc.item(sel[0], "values")[1])
            name = self.tv_proc.item(sel[0], "values")[0]
        except (IndexError, ValueError):
            return

        prev = getattr(self, "_proc_chart_win", None)
        if prev is not None:
            try:
                prev.destroy()
            except Exception:
                pass

        win = ctk.CTkToplevel(self)
        win.title(f"📈 Live traffic — {name} (PID {pid})")
        win.geometry("560x320")
        win.transient(self)
        win.resizable(False, False)

        dark = ctk.get_appearance_mode() == "Dark"
        pb = BG_CARD[1] if dark else BG_CARD[0]
        gc = BORDER[1] if dark else BORDER[0]
        tc = TEXT_MUTED[1] if dark else TEXT_MUTED[0]

        fig = Figure(figsize=(5.4, 2.3), dpi=100, facecolor=pb)
        ax = fig.add_subplot(111)
        ax.set_facecolor(pb)
        ax.tick_params(colors=tc, labelsize=9)
        ax.grid(True, color=gc, linestyle="--", linewidth=0.5)
        for sp in ax.spines.values():
            sp.set_color(gc)
        canvas = FigureCanvasTkAgg(fig, win)
        canvas.get_tk_widget().pack(fill="both", expand=True, padx=10, pady=(10, 4))

        lbl = ctk.CTkLabel(win, text="Collecting…", font=ctk.CTkFont(size=13), text_color=tc)
        lbl.pack(pady=(0, 8))

        hist_dl = deque([0.0] * 60, maxlen=60)
        hist_ul = deque([0.0] * 60, maxlen=60)
        (line_dl,) = ax.plot(range(60), list(hist_dl), color=NEON_CYAN, linewidth=1.6, label="DL")
        (line_ul,) = ax.plot(range(60), list(hist_ul), color=NEON_PINK, linewidth=1.6, label="UL")
        ax.legend(loc="upper left", fontsize=8, labelcolor=tc, frameon=False)

        def tick_once():
            if not win.winfo_exists():
                return
            usage = self.last_net_usage_by_pid.get(pid)
            dl = usage.get("bytes_in_ps", 0.0) if usage else 0.0
            ul = usage.get("bytes_out_ps", 0.0) if usage else 0.0
            hist_dl.append(dl)
            hist_ul.append(ul)
            peak = max(max(hist_dl), max(hist_ul), 1.0)
            line_dl.set_ydata(list(hist_dl))
            line_ul.set_ydata(list(hist_ul))
            ax.set_ylim(0, peak * 1.15)
            lbl.configure(text=f"▼ {fmt_speed(dl)}   ▲ {fmt_speed(ul)}")
            canvas.draw_idle()
            win.after(1000, tick_once)

        win.protocol("WM_DELETE_WINDOW", win.destroy)
        self._proc_chart_win = win
        win.after(300, tick_once)

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 2 — NETWORK SPECS
    # ════════════════════════════════════════════════════════════════════════
