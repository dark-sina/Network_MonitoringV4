"""
netmon.tabs.port_scanner
───────────────────────
Port Scanner tab: scans a host's ports and matches them against well-known services.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class PortScannerMixin:
    def _build_port_scanner(self):
        t = self.t_scan
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        ctk.CTkLabel(
            ctrl,
            text="Target:",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=16, pady=12)
        self.scan_host = ctk.CTkEntry(
            ctrl, placeholder_text="IP or hostname", width=200, height=34
        )
        self.scan_host.pack(side="left", padx=8)
        ctk.CTkLabel(
            ctrl,
            text="Ports:",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=(12, 4))
        self.scan_ports = ctk.CTkEntry(
            ctrl, placeholder_text="20-1024 or 80,443", width=180, height=34
        )
        self.scan_ports.pack(side="left", padx=8)
        self.btn_scan_run = ctk.CTkButton(
            ctrl,
            text="🛡 Start Scan",
            width=130,
            height=34,
            fg_color=NEON_PINK,
            hover_color="#CC0055",
            text_color="#FFF",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._start_scan,
        )
        self.btn_scan_run.pack(side="left", padx=8)
        self.btn_scan_stop = ctk.CTkButton(
            ctrl,
            text="✕ Stop",
            width=80,
            height=34,
            fg_color="#7F1D1D",
            text_color="#FCA5A5",
            state="disabled",
            command=self._stop_scan,
        )
        self.btn_scan_stop.pack(side="left", padx=4)

        body = ctk.CTkFrame(t, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        body.grid_columnconfigure(0, weight=2)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        rc = self._card(body, row=0, col=0, padx=(0, 4))
        rc.grid_rowconfigure(1, weight=1)
        self._section_title(rc, "✅ OPEN PORTS", NEON_PINK, row=0)
        self.tv_scan = self._treeview(
            rc, ("Port", "Service", "Status"), (80, 150, 90), row=1
        )

        lc = self._card(body, row=0, col=1, padx=(4, 0))
        lc.grid_rowconfigure(1, weight=1)
        self._section_title(lc, "📋 SCAN LOG", TEXT_MUTED, row=0)
        self.scan_log = ctk.CTkTextbox(
            lc, fg_color=BG_HEADER, font=(mono_family(), 14), text_color=NEON_PINK
        )
        self.scan_log.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self._log_write(self.scan_log, "[ Port Discovery Scanner Ready ]\n")

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 7 — DNS TOOLKIT
    # ════════════════════════════════════════════════════════════════════════
    def _start_scan(self):
        host = self.scan_host.get().strip()
        if not host:
            messagebox.showwarning("Input", "Enter a target host.")
            return
        raw = self.scan_ports.get().strip()
        try:
            if not raw:
                ports = list(SERVICE_NAMES.keys())
            else:
                # Support mixed formats: 20-80,443 or 80,443 or 20-1024
                ports = []
                for part in raw.split(","):
                    part = part.strip()
                    if not part:
                        continue
                    if "-" in part:
                        a, b = map(int, part.split("-", 1))
                        lo, hi = min(a, b), max(a, b)
                        ports.extend(range(lo, min(hi + 1, 65_536)))
                    else:
                        ports.append(int(part))
        except ValueError:
            messagebox.showerror(
                "Parse Error", "Invalid port format. Use: 20-1024 or 80,443 or 20-80,443"
            )
            return

        if not ports:
            messagebox.showwarning("Input", "No valid ports to scan.")
            return
        self.cancel_scan = False
        self.btn_scan_run.configure(state="disabled")
        self.btn_scan_stop.configure(state="normal")
        self.tv_scan.delete(*self.tv_scan.get_children())
        self._log(self.scan_log, f"\n▶ Scanning {host} ({len(ports)} ports)...\n")
        threading.Thread(
            target=self._scan_worker, args=(host, ports), daemon=True
        ).start()

    def _stop_scan(self):
        self.cancel_scan = True
        self.btn_scan_stop.configure(state="disabled")

    def _scan_worker(self, host: str, ports: list):
        def chk(p: int):
            if self.cancel_scan:
                return None
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.8)
                    return p if s.connect_ex((host, p)) == 0 else None
            except OSError:
                return None

        found = []
        with ThreadPoolExecutor(max_workers=min(len(ports), 60)) as ex:
            for res in as_completed({ex.submit(chk, p): p for p in ports}):
                if self.cancel_scan:
                    break
                p = res.result()
                if p is not None:
                    found.append(p)
                    svc = SERVICE_NAMES.get(p, "Unknown")
                    self.after(0, lambda p=p, s=svc: self._scan_add_result(p, s))

        summary = f"\n[ {'Interrupted' if self.cancel_scan else f'{len(found)} port(s) found'} ]\n"
        self._log(self.scan_log, summary)
        self.after(0, self._scan_done)

    def _scan_add_result(self, port: int, svc: str):
        self.tv_scan.insert("", "end", values=(port, svc, "OPEN"))
        self._log_write(self.scan_log, f"  ✅ Port {port} ({svc}) OPEN\n")

    def _scan_done(self):
        self.btn_scan_run.configure(state="normal")
        self.btn_scan_stop.configure(state="disabled")

    # ════════════════════════════════════════════════════════════════════════
    #  DNS SERVER TESTER (Like DNS Jumper)
    # ════════════════════════════════════════════════════════════════════════
