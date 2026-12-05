"""
netmon.tabs.ip_scanner
─────────────────────
IP Scanner tab: sweeps an IP range and reports which hosts are alive.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class IPScannerMixin:
    def _build_ip_scanner(self):
        t = self.t_ipscan
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        ctrl = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=10)
        ctk.CTkLabel(
            ctrl,
            text="Range:",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left", padx=16, pady=12)
        self.ips_range = ctk.CTkEntry(
            ctrl,
            placeholder_text="192.168.1.0/24 or 192.168.1.1-50",
            width=320,
            height=34,
        )
        self.ips_range.pack(side="left", padx=8)
        self.btn_ips_start = ctk.CTkButton(
            ctrl,
            text="🚀 Start Scan",
            width=130,
            height=34,
            fg_color=NEON_CYAN,
            hover_color="#00B8CC",
            text_color="#000",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._start_ip_scan,
        )
        self.btn_ips_start.pack(side="left", padx=8)
        self.btn_ips_stop = ctk.CTkButton(
            ctrl,
            text="✕ Stop",
            width=80,
            height=34,
            fg_color="#7F1D1D",
            text_color="#FCA5A5",
            state="disabled",
            command=self._stop_ip_scan,
        )
        self.btn_ips_stop.pack(side="left", padx=4)

        body = ctk.CTkFrame(t, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=8, pady=4)
        body.grid_columnconfigure(0, weight=2)
        body.grid_columnconfigure(1, weight=3)
        body.grid_rowconfigure(0, weight=1)

        rc = self._card(body, row=0, col=0, padx=(0, 4))
        rc.grid_rowconfigure(1, weight=1)
        self._section_title(rc, "🟢 ACTIVE HOSTS", NEON_CYAN, row=0)
        self.tv_ips = self._treeview(
            rc, ("IP", "Hostname", "Latency", "Status"), (120, 150, 80, 90), row=1
        )

        lc = self._card(body, row=0, col=1, padx=(4, 0))
        lc.grid_rowconfigure(1, weight=1)
        self._section_title(lc, "📋 SCAN LOG", TEXT_MUTED, row=0)
        self.ips_log = ctk.CTkTextbox(
            lc, fg_color=BG_HEADER, font=(mono_family(), 14), text_color=NEON_CYAN
        )
        self.ips_log.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self._log_write(
            self.ips_log,
            "[ IP Range Scanner Ready ]\n[ Examples: 192.168.1.0/24 or 192.168.1.1-30 ]\n",
        )

    # ════════════════════════════════════════════════════════════════════════
    #  TAB — PACKET CAPTURE (Wireshark-lite, friendly UI)
    # ════════════════════════════════════════════════════════════════════════
    # ════════════════════════════════════════════════════════════════════════
    #  TAB — PACKET CAPTURE (Premium Wireshark-lite)
    # ════════════════════════════════════════════════════════════════════════

    _PC_PROTO_NAMES = {1: "ICMP", 6: "TCP", 17: "UDP", 0x0806: "ARP"}
    _PC_PROTO_EMOJI  = {1: "🟠", 6: "🟢", 17: "🔵", 0x0806: "🟣"}
    _PC_PROTO_COLORS = {"ICMP": True, "TCP": True, "UDP": True, "ARP": True}

    _PC_PORT_LABEL = {
        80: "HTTP", 443: "HTTPS", 53: "DNS", 22: "SSH", 21: "FTP",
        25: "SMTP", 110: "POP3", 143: "IMAP", 3389: "RDP",
        445: "SMB", 135: "RPC", 139: "NetBIOS", 3306: "MySQL",
        5432: "PostgreSQL", 6379: "Redis", 8080: "HTTP-Alt",
        8443: "HTTPS-Alt", 1433: "MSSQL", 1883: "MQTT",
        5672: "AMQP", 27017: "MongoDB", 6443: "K8s-API",
        3478: "STUN", 1935: "RTMP", 5060: "SIP", 5061: "SIP-TLS",
        123: "NTP", 161: "SNMP", 389: "LDAP", 636: "LDAPS",
        88: "Kerberos", 514: "Syslog", 1080: "SOCKS",
        8888: "HTTP-Proxy", 9200: "Elasticsearch",
        2375: "Docker", 2376: "Docker-TLS",
    }
    _PC_MAX_PACKETS = 5000

    # ── Friendly packet one-liner ─────────────────────────────────────
    def _parse_ip_range(self, range_str: str) -> list[str]:
        try:
            if "/" in range_str:
                net = ipaddress.ip_network(range_str, strict=False)
                return [str(ip) for ip in net.hosts()]
            elif "-" in range_str:
                parts = range_str.split("-", 1)
                start_ip = parts[0].strip()
                end_part = parts[1].strip()
                if "." not in end_part:
                    prefix = ".".join(start_ip.split(".")[:-1])
                    end_ip = f"{prefix}.{end_part}"
                else:
                    end_ip = end_part
                start = ipaddress.ip_address(start_ip)
                end = ipaddress.ip_address(end_ip)
                return [
                    str(ipaddress.ip_address(i))
                    for i in range(int(start), int(end) + 1)
                ]
        except ValueError as exc:
            self._log(self.ips_log, f"❌ Parse Error: {exc}\n")
        return []

    def _start_ip_scan(self):
        ips = self._parse_ip_range(self.ips_range.get().strip())
        if not ips:
            messagebox.showerror("Invalid Range", "Could not parse IP range.")
            return
        if len(ips) > 1024 and not messagebox.askyesno(
            "Large Scan",
            f"Scanning {len(ips)} IPs may take a while. Continue?",
        ):
            return
        self.ip_scan_running = True
        self.btn_ips_start.configure(state="disabled")
        self.btn_ips_stop.configure(state="normal")
        self.tv_ips.delete(*self.tv_ips.get_children())
        self._log(self.ips_log, f"\n▶ Scanning {len(ips)} IPs...\n")
        threading.Thread(target=self._ip_scan_worker, args=(ips,), daemon=True).start()

    def _stop_ip_scan(self):
        self.ip_scan_running = False
        self.btn_ips_stop.configure(state="disabled")

    def _ip_scan_worker(self, ips: list[str]):
        def ping_one(ip: str):
            if not self.ip_scan_running:
                return None
            try:
                if IS_WINDOWS:
                    cmd = ["ping", "-n", "1", "-w", "500", ip]
                else:
                    cmd = ["ping", "-c", "1", "-W", "1", ip]
                out = subprocess.check_output(
                    cmd,
                    stderr=subprocess.STDOUT,
                    timeout=1.5,
                    creationflags=CREATION_FLAGS,
                ).decode("utf-8", errors="ignore")

                # Extract actual ping latency from ping output
                latency = None
                for pattern in (r"time[=<]\s*(\d+\.?\d*)", r"time=(\d+\.\d+)\s*ms"):
                    m = re.search(pattern, out, re.IGNORECASE)
                    if m:
                        latency = float(m.group(1))
                        break

                if latency is None:
                    return None  # Ping failed

                try:
                    hostname = socket.gethostbyaddr(ip)[0]
                except OSError:
                    hostname = "—"
                return {
                    "ip": ip,
                    "hostname": hostname,
                    "latency": f"{latency:.1f} ms",
                    "status": "ACTIVE",
                }
            except Exception:
                return None

        active = []
        with ThreadPoolExecutor(max_workers=min(len(ips), 50)) as ex:
            futs = {ex.submit(ping_one, ip): ip for ip in ips}
            for done, fut in enumerate(as_completed(futs), start=1):
                if not self.ip_scan_running:
                    break
                if done % 10 == 0:
                    self._log(self.ips_log, f"  • {done}/{len(ips)} scanned\n")
                res = fut.result()
                if res:
                    active.append(res)
                    self.after(0, lambda r=res: self._ips_add_result(r))

        self._log(
            self.ips_log,
            f"\n[ {'Interrupted' if not self.ip_scan_running else f'{len(active)} host(s) found'} ]\n",
        )
        self.after(0, self._ips_done)
        self.ip_scan_running = False

    def _ips_add_result(self, r: dict):
        self.tv_ips.insert(
            "", "end", values=(r["ip"], r["hostname"], r["latency"], r["status"])
        )
        self._log_write(
            self.ips_log, f"  ✅ {r['ip']} ({r['hostname']}) — {r['latency']}\n"
        )

    def _ips_done(self):
        self.btn_ips_start.configure(state="normal")
        self.btn_ips_stop.configure(state="disabled")

    # ════════════════════════════════════════════════════════════════════════
    #  SYSTEM DATA
    # ════════════════════════════════════════════════════════════════════════
