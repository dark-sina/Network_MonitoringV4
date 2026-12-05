"""
netmon.tabs.speedtest
────────────────────
Speedtest tab: download/upload/ping test against public speed-test servers.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class SpeedtestMixin:
    def _build_speedtest(self):
        t = self.t_speed
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        ctk.CTkLabel(
            ctrl,
            text="🎯 Target Node:",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=16, pady=12)
        self.cb_srv = ctk.CTkComboBox(
            ctrl, values=list(SPEED_SERVERS.keys()), width=250, height=32
        )
        self.cb_srv.set("Auto (Cloudflare Edge)")
        self.cb_srv.pack(side="left", padx=10)
        self.btn_spd = ctk.CTkButton(
            ctrl,
            text="🚀 START SPEEDTEST",
            width=200,
            height=34,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=NEON_AMBER,
            hover_color="#E09000",
            text_color="#000",
            command=self.start_speedtest,
        )
        self.btn_spd.pack(side="right", padx=16)

        dp = ctk.CTkFrame(t, fg_color="transparent")
        dp.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        dp.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="g")
        dp.grid_rowconfigure(0, weight=4)
        dp.grid_rowconfigure(1, weight=5)

        metrics = [
            ("⚡ PING", "ms", "PING", NEON_CYAN),
            ("〰 JITTER", "ms", "JIT", NEON_PINK),
            ("📥 DOWNLOAD", "Mbps", "DL", NEON_GREEN),
            ("📤 UPLOAD", "Mbps", "UL", NEON_AMBER),
        ]
        self.spd_lbls: dict[str, ctk.CTkLabel] = {}
        for i, (title, unit, key, col) in enumerate(metrics):
            c = ctk.CTkFrame(
                dp,
                fg_color=BG_CARD,
                corner_radius=16,
                border_width=2,
                border_color=BORDER,
            )
            c.grid(row=0, column=i, sticky="nsew", padx=5, pady=5)
            ctk.CTkLabel(
                c,
                text=title,
                font=ctk.CTkFont(size=15, weight="bold"),
                text_color=TEXT_MUTED,
            ).pack(pady=(18, 5))
            v = ctk.CTkLabel(
                c,
                text="0.00",
                font=ctk.CTkFont(family=mono_family(), size=24, weight="bold"),
                text_color=col,
            )
            v.pack(pady=0)
            ctk.CTkLabel(
                c, text=unit, font=ctk.CTkFont(size=14), text_color=TEXT_MUTED
            ).pack(pady=(0, 18))
            self.spd_lbls[key] = v

        lc = ctk.CTkFrame(
            dp, fg_color=BG_CARD, corner_radius=14, border_width=1, border_color=BORDER
        )
        lc.grid(row=1, column=0, columnspan=4, sticky="nsew", padx=5, pady=5)
        lc.grid_columnconfigure(0, weight=1)
        lc.grid_rowconfigure(0, weight=1)
        self.spd_log = ctk.CTkTextbox(
            lc,
            fg_color=BG_HEADER,
            font=(mono_family(), 14),
            text_color=NEON_AMBER,
        )
        self.spd_log.grid(row=0, column=0, sticky="nsew", padx=14, pady=14)
        self._log_write(
            self.spd_log, "─── SPEEDTEST ENGINE READY ─────────────────────────────\n"
        )

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 4 — GEOIPX
    # ════════════════════════════════════════════════════════════════════════
    def start_speedtest(self):
        if self.speedtest_run:
            return
        # Read/validate the selected node on the MAIN thread: CTkComboBox is
        # not thread-safe (calling .get() from the worker could raise TclError),
        # and it accepts free text — an unknown value would KeyError inside the
        # worker and leave the Start button disabled forever.
        srv_name = self.cb_srv.get()
        srv = SPEED_SERVERS.get(srv_name)
        if srv is None:
            messagebox.showwarning(
                "Invalid Server",
                f"'{srv_name}' is not a valid speed test node.\nPick one from the list.",
            )
            return
        self.speedtest_run = True
        self.btn_spd.configure(state="disabled", text="⚡ TESTING...")
        for k in self.spd_lbls:
            self.spd_lbls[k].configure(text="0.00")
        self.spd_log.configure(state="normal")
        self.spd_log.delete("1.0", "end")
        self._log_write(self.spd_log, f"▶ Starting → {srv_name}\n")
        threading.Thread(
            target=self._speedtest_worker, args=(srv_name, srv), daemon=True
        ).start()

    def _speedtest_worker(self, srv_name: str, srv: dict):
        """Runs the test; ALWAYS resets button + flag, even if it crashes."""
        try:
            self._speedtest_worker_run(srv["ping_host"], srv["dl_url"])
        except Exception as exc:
            log.exception("speedtest worker crashed: %s", exc)
            self._spd_log(f"❌ Speed test failed: {exc}\n")
        finally:
            self.speedtest_run = False
            self.after(
                0,
                lambda: self.btn_spd.configure(
                    state="normal", text="🚀 START SPEEDTEST"
                ),
            )

    def _speedtest_worker_run(self, host: str, url: str):

        # ── Ping / Jitter ────────────────────────────────────────────────
        self._spd_log("Step 1 — Latency (5 TCP probes)...\n")
        pings = []
        for _ in range(5):
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(1.5)
                t0 = time.perf_counter()
                s.connect((host, 80))
                s.close()
                pings.append((time.perf_counter() - t0) * 1000)
            except OSError:
                pings.append(150.0)
            time.sleep(0.05)

        avg_p = sum(pings) / len(pings)
        jit = sum(abs(pings[i] - pings[i - 1]) for i in range(1, len(pings))) / (
            len(pings) - 1
        )
        self.after(0, lambda: self.spd_lbls["PING"].configure(text=f"{int(avg_p)}"))
        self.after(0, lambda: self.spd_lbls["JIT"].configure(text=f"{int(jit)}"))
        self._spd_log(f"  Ping: {int(avg_p)} ms | Jitter: {int(jit)} ms\n")

        # ── Download ─────────────────────────────────────────────────────
        self._spd_log("Step 2 — Download test...\n")
        dl_mbps = 0.0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "NetMonV3/3.4.1"})
            t0 = time.perf_counter()
            last_ui = 0.0
            with urllib.request.urlopen(req, timeout=8) as f:
                total = 0
                while True:
                    chunk = f.read(65_536)
                    if not chunk:
                        break
                    total += len(chunk)
                    elapsed = time.perf_counter() - t0
                    if elapsed > 6:
                        break
                    # Throttle UI updates to max 5/s to reduce main-thread load
                    if elapsed - last_ui >= 0.2:
                        last_ui = elapsed
                        cur = (total * 8) / elapsed / 1_048_576
                        self.after(
                            0, lambda c=cur: self.spd_lbls["DL"].configure(text=f"{c:.2f}")
                        )
            dl_mbps = (total * 8) / max(time.perf_counter() - t0, 0.001) / 1_048_576
            self.after(0, lambda: self.spd_lbls["DL"].configure(text=f"{dl_mbps:.2f}"))
            self._spd_log(f"  Download: {dl_mbps:.2f} Mbps\n")
        except Exception as exc:
            log.warning("DL test failed: %s", exc)
            self._spd_log(f"  Download error: {exc}\n")

        # ── Upload (واقعی — POST به httpbin) ─────────────────────────────
        self._spd_log("Step 3 — Upload test...\n")
        ul_mbps = 0.0
        try:
            payload_size = 2 * 1024 * 1024  # 2 MB
            payload = b"X" * payload_size
            req_ul = urllib.request.Request(
                "https://httpbin.org/post",
                data=payload,
                method="POST",
                headers={
                    "User-Agent": "NetMonV3/3.4.1",
                    "Content-Type": "application/octet-stream",
                },
            )
            t0 = time.perf_counter()
            with urllib.request.urlopen(req_ul, timeout=10):
                pass
            elapsed = max(time.perf_counter() - t0, 0.001)
            ul_mbps = (payload_size * 8) / elapsed / 1_048_576
            self.after(0, lambda: self.spd_lbls["UL"].configure(text=f"{ul_mbps:.2f}"))
            self._spd_log(f"  Upload: {ul_mbps:.2f} Mbps\n")
        except Exception as exc:
            log.warning("UL test failed: %s", exc)
            ul_mbps = dl_mbps * 0.72  # fallback estimate
            self.after(0, lambda: self.spd_lbls["UL"].configure(text=f"{ul_mbps:.2f}"))
            self._spd_log(
                f"  Upload test failed ({exc}), using estimate: {ul_mbps:.2f} Mbps\n"
            )

        self._spd_log(
            f"\n══════════════════════════\n"
            f"Ping:     {int(avg_p)} ms\n"
            f"Jitter:   {int(jit)} ms\n"
            f"Download: {dl_mbps:.2f} Mbps\n"
            f"Upload:   {ul_mbps:.2f} Mbps\n"
            f"══════════════════════════\n"
        )
        # (Button + speedtest_run reset handled in _speedtest_worker's finally.)

    def _spd_log(self, text: str):
        self.after(0, lambda: self._log_write(self.spd_log, text))

    # ════════════════════════════════════════════════════════════════════════
    #  GEOIPX
    # ════════════════════════════════════════════════════════════════════════
