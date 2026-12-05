"""
netmon.tabs.dns_toolkit
──────────────────────
DNS Toolkit tab: DNS server benchmarking, resolve/reverse lookups and the system DNS setter.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class DnsToolkitMixin:
    def _build_dns(self):  # Rewritten for Tasks 1, 2, 3, 4
        t = self.t_dns
        t.grid_columnconfigure((0, 1), weight=1, uniform="dns_tools")
        t.grid_rowconfigure(0, weight=1)

        # --- Left Column: Advanced Tools (NSLookup) ---
        left_panel = self._card(t, row=0, col=0, padx=(8, 4), pady=8)
        left_panel.grid_rowconfigure(2, weight=1)
        self._section_title(left_panel, "🛠️ ADVANCED DNS TOOLS", NEON_PURPLE, row=0)

        lookup_frame = ctk.CTkFrame(left_panel, fg_color="transparent")
        lookup_frame.grid(row=1, column=0, sticky="ew", padx=14, pady=4)
        lookup_frame.grid_columnconfigure(0, weight=1)

        self.dns_lookup_entry = ctk.CTkEntry(
            lookup_frame, placeholder_text="Enter domain or IP...", height=34
        )
        self.dns_lookup_entry.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        btn_frame = ctk.CTkFrame(lookup_frame, fg_color="transparent")
        btn_frame.grid(row=1, column=0, sticky="ew")
        btn_frame.grid_columnconfigure((0, 1), weight=1)
        ctk.CTkButton(
            btn_frame,
            text="Resolve (A/AAAA)",
            height=32,
            command=self._dns_tool_resolve,
        ).grid(row=0, column=0, padx=(0, 4), sticky="ew")
        ctk.CTkButton(
            btn_frame,
            text="Reverse Lookup (PTR)",
            height=32,
            command=self._dns_tool_reverse,
        ).grid(row=0, column=1, padx=(4, 0), sticky="ew")

        self.dns_lookup_output = ctk.CTkTextbox(
            left_panel, fg_color=BG_HEADER, font=(mono_family(), 14)
        )
        self.dns_lookup_output.grid(row=2, column=0, sticky="nsew", padx=14, pady=8)
        self._log_write(self.dns_lookup_output, "[ Lookup results will appear here ]\n")

        # --- Right Column: DNS Speed Test ---
        right_panel = self._card(t, row=0, col=1, padx=(4, 8), pady=8)
        right_panel.grid_rowconfigure(2, weight=1)

        header_right = ctk.CTkFrame(right_panel, fg_color="transparent")
        header_right.grid(row=0, column=0, sticky="ew", padx=14, pady=10)
        self._section_title_inline(header_right, "🌐 DNS Speed Test", NEON_BLUE)
        self.btn_dns_test_start = ctk.CTkButton(
            header_right,
            text="🚀 Start Full Test",
            width=150,
            height=34,
            fg_color=NEON_GREEN,
            text_color="#000",
            hover_color="#38b259",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._dns_test_start,
        )
        self.btn_dns_test_start.pack(side="right")

        self.dns_suggestion_frame = ctk.CTkFrame(
            right_panel, fg_color=BG_SIDEBAR, corner_radius=8
        )

        self.dns_results_tv = self._treeview(
            right_panel,
            (" ", "Server Name", "Primary IP", "Latency", "Status"),
            (30, 180, 140, 80, 100),
            row=2,
        )
        self.dns_results_tv.column("Latency", anchor="e")  # Right-align latency
        self.dns_results_tv.column(" ", anchor="center")
        # Item tags must be configured on the Treeview widget itself (not on
        # ttk.Style) — previously done via self.tv_style.configure(...), which
        # created a bogus style and never colored the DNS test rows.
        self.dns_results_tv.tag_configure("ok", foreground=NEON_GREEN)
        self.dns_results_tv.tag_configure("timeout", foreground=NEON_AMBER)
        self.dns_results_tv.tag_configure("error", foreground=NEON_PINK)

        self.dns_test_running = False
        self.dns_test_results_data = []
        self.dns_test_best_result = None

        # Display current system DNS
        sys_dns_frame = ctk.CTkFrame(left_panel, fg_color=BG_SIDEBAR, corner_radius=8)
        sys_dns_frame.grid(row=3, column=0, sticky="ew", padx=14, pady=(4, 14))
        self.dns_sys_label = ctk.CTkLabel(
            sys_dns_frame,
            text="System DNS: Detecting...",
            font=ctk.CTkFont(size=13),
            text_color=TEXT_MUTED,
            anchor="w",
        )
        self.dns_sys_label.pack(padx=10, pady=8, fill="x")
        self._dns_tool_get_system_dns()

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 8 — IP SCANNER
    # ════════════════════════════════════════════════════════════════════════
    def _apply_dns_silent(self, dns1: str, dns2: str = "") -> bool:
        """Apply DNS without confirmation dialogs (for automation)."""
        if not self._is_admin():
            return False
        interfaces = self._get_configurable_interfaces()
        if not interfaces:
            return False
        iface = list(interfaces.keys())[0]
        try:
            if IS_WINDOWS:
                self._set_dns_windows(iface, dns1, dns2)
            elif IS_LINUX:
                self._set_dns_linux(iface, dns1, dns2, silent=True)
            elif IS_MACOS:
                self._set_dns_macos(iface, dns1, dns2, silent=True)
            else:
                return False
            return True
        except Exception as exc:
            log.debug("_apply_dns_silent failed: %s", exc)
            return False

    # ════════════════════════════════════════════════════════════════════════
    #  MONITORING LOOP
    # ════════════════════════════════════════════════════════════════════════
    def _dns_test_start(self):
        """Start testing all DNS servers from the predefined list."""
        if self.dns_test_running:
            return

        # Get all unique DNS IPs from the main server list
        self.dns_test_running = True
        self.dns_test_results_data = []
        self.dns_test_best_result = None

        # Clear UI
        self.dns_suggestion_frame.grid_forget()
        self.dns_results_tv.delete(*self.dns_results_tv.get_children())
        self.btn_dns_test_start.configure(state="disabled", text="Testing...")

        # Collect all servers to test
        all_servers = []
        for category, servers in self.DNS_SERVERS_LIST.items():
            for dns1, dns2, name, flag in servers:
                all_servers.append(
                    {"name": name, "dns1": dns1, "dns2": dns2, "flag": flag}
                )

        threading.Thread(
            target=self._dns_test_worker, args=(all_servers,), daemon=True
        ).start()

    def _dns_test_worker(self, servers: list[dict]):
        """Worker thread to test DNS servers."""

        def test_one_dns(server_info: dict):
            try:
                ip = server_info["dns1"]
                t0 = time.perf_counter()
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.settimeout(2.0)
                dns_query = b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x06google\x03com\x00\x00\x01\x00\x01"
                sock.sendto(dns_query, (ip, 53))
                sock.recvfrom(512)
                sock.close()
                latency = int((time.perf_counter() - t0) * 1000)
                return {**server_info, "latency": latency, "status": "OK"}
            except socket.timeout:
                return {**server_info, "latency": -1, "status": "Timeout"}
            except Exception as exc:
                log.debug("dns test error: %s", exc)
                return {**server_info, "latency": -1, "status": "Error"}

        with ThreadPoolExecutor(max_workers=16) as ex:
            futs = {ex.submit(test_one_dns, s): s for s in servers}
            for fut in as_completed(futs):
                result = fut.result()
                if result:
                    self.dns_test_results_data.append(result)
                    self.after(0, lambda r=result: self._dns_add_result_to_tv(r))

        self.after(0, self._dns_test_finished)

    def _dns_add_result_to_tv(self, result: dict):
        """Adds a single DNS test result to the results Treeview."""
        latency_str = f"{result['latency']} ms" if result["status"] == "OK" else "—"
        status_str = (
            f"✅ {result['status']}"
            if result["status"] == "OK"
            else f"❌ {result['status']}"
        )

        tag = "ok" if result["status"] == "OK" else "error"

        self.dns_results_tv.insert(
            "",
            "end",
            values=(
                result["flag"],
                result["name"],
                result["dns1"],
                latency_str,
                status_str,
            ),
            tags=(tag,),
        )

    def _dns_test_finished(self):
        """Called on the main thread after all DNS tests are complete."""
        self.dns_test_running = False
        self.btn_dns_test_start.configure(state="normal", text="🚀 Start Full Test")

        ok_results = [r for r in self.dns_test_results_data if r["status"] == "OK"]
        if not ok_results:
            return

        self.dns_test_best_result = min(ok_results, key=lambda x: x["latency"])

        # Clear and populate the suggestion frame
        for widget in self.dns_suggestion_frame.winfo_children():
            widget.destroy()

        best = self.dns_test_best_result
        label_text = f"🏆 Fastest DNS: {best['name']} ({best['latency']}ms)"
        ctk.CTkLabel(
            self.dns_suggestion_frame,
            text=label_text,
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=NEON_GREEN,
        ).pack(side="left", padx=12, pady=8)
        ctk.CTkButton(
            self.dns_suggestion_frame,
            text="Apply this DNS",
            height=30,
            command=self._apply_fastest_dns,
            fg_color=NEON_GREEN,
            text_color="#000",
        ).pack(side="right", padx=12, pady=8)

        self.dns_suggestion_frame.grid(
            row=1, column=0, sticky="ew", padx=14, pady=(0, 8)
        )

    def _apply_fastest_dns(self):
        """Applies the best DNS found during the test."""
        if not self.dns_test_best_result:
            return

        dns_info = self.dns_test_best_result
        dns1 = dns_info["dns1"]
        dns2 = dns_info["dns2"]

        interfaces = self._get_configurable_interfaces()
        if not interfaces:
            messagebox.showerror("Error", "No configurable network interfaces found.")
            return

        iface = list(interfaces.keys())[0]
        self._apply_dns_logic(iface, dns1, dns2)

    # ════════════════════════════════════════════════════════════════════════
    #  SET DNS — DNS Configuration & Setting Tab
    # ════════════════════════════════════════════════════════════════════════

    DNS_SERVERS_LIST = {  # Expanded for Task 2
        "⭐ Recommended": [
            ("1.1.1.1", "1.0.0.1", "Cloudflare", "🇺🇸"),
            ("8.8.8.8", "8.8.4.4", "Google", "🇺🇸"),
            ("9.9.9.9", "149.112.112.112", "Quad9 (Malware Blocking)", "🇨🇭"),
            ("94.140.14.14", "94.140.15.15", "AdGuard (Ad Blocking)", "🇨🇾"),
        ],
        "🇮🇷 Iran (Anti-Sanction / Gaming)": [
            ("178.22.122.100", "185.51.200.2", "Shecan", "🇮🇷"),
            ("78.157.42.100", "78.157.42.101", "Electro", "🇮🇷"),
            ("10.202.10.10", "10.202.10.11", "Radar Game", "🇮🇷"),
            ("185.231.182.126", "37.152.182.112", "403.online", "🇮🇷"),
        ],
        "🌍 Global Alternatives": [
            ("208.67.222.222", "208.67.220.220", "OpenDNS", "🇺🇸"),
            ("8.26.56.26", "8.20.247.20", "Comodo Secure", "🇺🇸"),
            ("156.154.70.1", "156.154.71.1", "Neustar UltraDNS", "🇺🇸"),
            ("77.88.8.8", "77.88.8.1", "Yandex", "🇷🇺"),
            ("64.6.64.6", "64.6.65.6", "Verisign", "🇺🇸"),
        ],
    }

    def _build_dns_setter(self):
        """Build the DNS Setting tab with server list, test, and configuration."""
        t = self.t_setter
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        # This method is rewritten for clarity, robustness, and better UI.
        # It now uses a 2-column layout instead of 3.
        self._build_dns_setter_new()

    def _populate_dns_interfaces(self):
        """Scan for network adapters and fill the DNS setter's dropdown.

        The scan runs in a worker thread but is raced against a watchdog, so the
        UI can never stay on "Detecting…" forever (a hung netsh/WMI call used to
        leave the placeholder in the dropdown permanently, and picking it just
        produced "Could not detect a valid network interface"). The ⟳ button
        re-runs the scan at any time.
        """
        if getattr(self, "_iface_scan_running", False):
            return  # a scan is already in flight
        self._iface_scan_running = True
        self._iface_scan_result = {}
        combo, status, spin = self._dns_iface_widgets()
        if combo is not None:
            try:
                combo.configure(values=[self._IFACE_SCANNING])
                combo.set(self._IFACE_SCANNING)
            except Exception as exc:
                log.debug("interface combo update failed: %s", exc)
        if status is not None:
            try:
                status.configure(
                    text="⏳ در حال شناسایی کارت‌های شبکه…", text_color=TEXT_MUTED
                )
            except Exception:
                pass
        if spin is not None:
            try:
                spin.configure(state="disabled")
            except Exception:
                pass
        try:
            self._iface_scan_job = self.after(
                self._IFACE_SCAN_TIMEOUT_MS, self._iface_scan_watchdog
            )
        except Exception:
            self._iface_scan_job = None
        threading.Thread(target=self._iface_scan_worker, daemon=True).start()

    def _dns_iface_widgets(self):
        """(combo, status label, refresh button) — any of them may be missing
        when this runs before/after the tab was built."""
        return (
            getattr(self, "setter_iface_combo", None),
            getattr(self, "setter_iface_status", None),
            getattr(self, "btn_iface_refresh", None),
        )

    def _iface_scan_worker(self):
        try:
            self._iface_scan_result = self._get_configurable_interfaces()
        except Exception as exc:
            log.debug("interface scan failed: %s", exc)
            self._iface_scan_result = {}
        self._safe_after(0, self._iface_scan_finished)

    def _iface_scan_watchdog(self):
        """The worker never reported back in time — stop waiting on it and show
        an honest, retryable state instead of a permanent placeholder."""
        self._iface_scan_job = None
        log.warning("Network interface detection timed out")
        self._iface_scan_timed_out = True
        self._iface_scan_finished()

    def _iface_scan_finished(self, timed_out: bool = False):
        """Apply the scan result exactly once (the worker and the watchdog
        race each other; the first one in wins)."""
        if not getattr(self, "_iface_scan_running", False):
            return
        self._iface_scan_running = False
        timed_out = timed_out or getattr(self, "_iface_scan_timed_out", False)
        self._iface_scan_timed_out = False
        job = getattr(self, "_iface_scan_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._iface_scan_job = None

        interfaces = getattr(self, "_iface_scan_result", None) or {}
        combo, status, spin = self._dns_iface_widgets()
        if spin is not None:
            try:
                spin.configure(state="normal")
            except Exception:
                pass

        if interfaces and combo is not None:
            self._dns_iface_names = list(interfaces.keys())
            try:
                combo.configure(values=self._dns_iface_names)
                # Entry 0 is the best adapter (the one carrying our traffic) —
                # never the loopback pseudo-interface like it used to be.
                combo.set(self._dns_iface_names[0])
            except Exception as exc:
                log.debug("interface combo update failed: %s", exc)
            if status is not None:
                try:
                    status.configure(
                        text=f"✅ {len(self._dns_iface_names)} کارت شبکه شناسایی شد",
                        text_color=NEON_GREEN,
                    )
                except Exception:
                    pass
            self._on_iface_selected(combo.get())
            return

        # Nothing usable: make the state explicit and actionable.
        if combo is not None:
            try:
                combo.configure(values=[self._IFACE_NONE])
                combo.set(self._IFACE_NONE)
            except Exception as exc:
                log.debug("interface combo update failed: %s", exc)
        if status is not None:
            text = (
                "⌛ شناسایی طول کشید و بی‌نتیجه ماند — دکمه ⟳ را بزنید"
                if timed_out
                else "⚠ کارت شبکه‌ای پیدا نشد (دسترسی محدود شده؟) — دکمه ⟳ را بزنید"
            )
            try:
                status.configure(text=text, text_color=NEON_AMBER)
            except Exception:
                pass

    def _on_iface_selected(self, name: str | None = None):
        """Describe the selected adapter (state, IP, link speed).

        The dropdown values must stay the exact netsh adapter name — that is
        what gets passed to `netsh ... name=...` — so all the human-friendly
        detail is shown in the label underneath instead of beautifying the list.
        """
        combo, status, _ = self._dns_iface_widgets()
        if combo is None or status is None:
            return
        name = (name or combo.get() or "").strip()
        details = (getattr(self, "_dns_iface_details", None) or {}).get(name)
        if not details:
            return  # placeholder/unknown text: the scan itself sets that label
        bits = ["متصل ✅" if details.get("connected") else "قطع ⛔"]
        if details.get("active"):
            bits.insert(0, "کارت فعال اینترنت 🌐")
        if details.get("ipv4"):
            bits.append(f"IP: {details['ipv4'][0]}")
        if details.get("speed"):
            bits.append(f"{details['speed']} Mbps")
        if details.get("virtual"):
            bits.append("مجازی")
        try:
            status.configure(
                text=" · ".join(bits),
                text_color=NEON_GREEN if details.get("connected") else NEON_AMBER,
            )
        except Exception:
            pass

    @classmethod
    def _is_iface_placeholder(cls, value: str) -> bool:
        """True for every non-selectable placeholder the dropdown can show.

        Placeholders are NOT valid netsh interface names, and passing one on to
        `netsh` is what produced the confusing "Could not detect a valid network
        interface" warning when the combo still read "Detecting..."."""
        text = (value or "").strip()
        low = text.lower()
        if not low or "..." in low or "…" in low:
            return True
        return (
            "detecting" in low
            or "no interfaces found" in low
            or "found" in low
            or text.startswith("⏳")
            or text.startswith("⌛")
            or text.startswith("⚠")
            or text == cls._IFACE_NONE
        )

    # ── Interface discovery ───────────────────────────────────────────────
    # Adapter name fragments that mean "not a real NIC": the loopback
    # pseudo-interface, tunnels, VPN/TAP and virtual-switch adapters, Bluetooth
    # PAN, container bridges... Listing these (and worse, *preselecting* the
    # loopback) is why "Apply DNS" failed for everyone out of the box.
    _IFACE_SKIP_HINTS = (
        "loopback", "pseudo", "teredo", "isatap", "6to4", "tunnel",
        "bluetooth", "virtual", "vmware", "vbox", "hyper-v", "vethernet",
        "wan miniport", "docker", "wsl", "zerotier", "tailscale", "tap-",
        "npcap", "openvpn", "proton", "wireguard",
    )
    _IFACE_SCAN_TIMEOUT_MS = 8000
    _IFACE_SCANNING = "⏳ در حال شناسایی…"
    _IFACE_NONE = "— کارت شبکه‌ی قابل تنظیمی پیدا نشد —"

    @staticmethod
    def _decode_console_output(raw: bytes) -> str:
        """Decode console output that may use any legacy code page.

        `subprocess(..., text=True)` decodes with the *locale* encoding, so a
        non-English netsh output could raise UnicodeDecodeError — which threw
        the whole adapter listing away. Trying the likely encodings and
        degrading to a lossy decode keeps the listing alive.
        """
        for encoding in (
            "utf-8",
            locale.getpreferredencoding(False),
            "cp1256",
            "cp437",
            "cp1252",
            "mbcs",
        ):
            try:
                return raw.decode(encoding)
            except (UnicodeDecodeError, LookupError, TypeError):
                continue
        return raw.decode("latin-1", errors="replace")

    @classmethod
    def _run_console(cls, cmd: list[str], timeout: float = 6.0) -> str:
        """Run a console tool and return its output as text. Never raises."""
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                timeout=timeout,
                creationflags=CREATION_FLAGS,
                check=False,
            )
            return cls._decode_console_output(proc.stdout or b"")
        except (OSError, subprocess.SubprocessError) as exc:
            log.debug("console command %s failed: %s", cmd, exc)
            return ""

    def _windows_netsh_names(self) -> list[str]:
        """Adapter names exactly as netsh addresses them, from the name column
        of `netsh interface ipv4 show interfaces`.

        Data rows always start with the numeric interface index, so this works
        on a localized Windows too (the old code guessed at English column
        headers and skipped lines starting with a letter).
        """
        out = self._run_console(["netsh", "interface", "ipv4", "show", "interfaces"])
        names: list[str] = []
        for line in out.splitlines():
            parts = line.split()
            # Idx  Met  MTU  State  Name...   (name may contain spaces)
            if len(parts) < 5 or not parts[0].isdigit():
                continue
            name = " ".join(parts[4:]).strip()
            if name and name not in names:
                names.append(name)
        return names

    def _interface_entries(self) -> list[dict]:
        """Every known adapter with the metadata the DNS UI needs, ordered so
        the adapter carrying our traffic comes first.

        Connectivity/speed/IPs come from psutil rather than the netsh text: a
        localized Windows prints the state word translated ("متصل"), so parsing
        that text is exactly the kind of thing that silently breaks.
        """
        stats: dict = {}
        addrs: dict = {}
        try:
            stats = psutil.net_if_stats()
        except Exception as exc:
            log.debug("net_if_stats failed: %s", exc)
        try:
            addrs = psutil.net_if_addrs()
        except Exception as exc:
            log.debug("net_if_addrs failed: %s", exc)

        names: list[str] = []
        if IS_WINDOWS:
            names = self._windows_netsh_names()
        for name in stats:
            if name not in names:
                names.append(name)

        try:
            active_ip = local_ip()
        except Exception:
            active_ip = ""

        entries: list[dict] = []
        for name in names:
            st = stats.get(name)
            ipv4 = [
                a.address
                for a in addrs.get(name, []) or []
                if getattr(a, "family", None) == socket.AF_INET
            ]
            low = name.lower()
            is_loopback = any(h in low for h in ("loopback", "pseudo")) or any(
                ip.startswith("127.") for ip in ipv4
            )
            is_virtual = any(h in low for h in self._IFACE_SKIP_HINTS)
            connected = bool(st.isup) if st is not None else False
            ipv4 = [ip for ip in ipv4 if not ip.startswith("127.")]
            entries.append(
                {
                    "name": name,
                    "ipv4": ipv4,
                    "connected": connected,
                    "speed": int(getattr(st, "speed", 0) or 0) if st is not None else 0,
                    "loopback": is_loopback,
                    "virtual": is_virtual,
                    "active": bool(active_ip and active_ip in ipv4),
                    "usable": (
                        not is_loopback and not is_virtual and (connected or bool(ipv4))
                    ),
                }
            )

        entries.sort(
            key=lambda e: (
                0 if e["active"] else 1,
                0 if (e["usable"] and e["connected"]) else 1,
                0 if e["usable"] else 1,
                -e["speed"],
                e["name"].lower(),
            )
        )
        # Publish the details for _on_iface_selected() (same thread that filled
        # the dropdown, so the UI always has the matching table).
        self._dns_iface_details = {e["name"]: e for e in entries}
        return entries

    def _windows_dns_interfaces(self) -> dict[str, str]:
        """{adapter name: adapter name} for the DNS setter, best adapter first."""
        try:
            entries = self._interface_entries()
        except Exception as exc:
            log.warning("Could not list interfaces for DNS: %s", exc)
            return {}
        usable = [e for e in entries if e["usable"]]
        # Prefer real, usable NICs; fall back to every non-loopback adapter (a
        # VM/hypervisor host may only have "virtual" ones); last resort: all.
        pool = usable or [e for e in entries if not e["loopback"]] or entries
        return {e["name"]: e["name"] for e in pool}

    def _get_configurable_interfaces(self) -> dict[str, str]:
        """Returns a dict of {interface_name: description} for DNS configuration."""
        interfaces = {}
        try:
            if IS_WINDOWS:
                # Windows: netsh expects the adapter name exactly as shown by
                # `netsh interface ipv4 show interfaces`.
                interfaces = self._windows_dns_interfaces()
            elif IS_LINUX:
                # For Linux, we need the device name for nmcli/systemd-resolve
                stats = psutil.net_if_stats()
                for name, st in stats.items():
                    if st.isup and name.lower() not in ("loopback", "lo"):
                        interfaces[name] = name
            elif IS_MACOS:
                # For macOS, we need the "service name" for networksetup
                result = subprocess.run(
                    ["networksetup", "-listallnetworkservices"],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                services = [
                    s for s in result.stdout.splitlines() if not s.startswith("*")
                ]
                for service in services:
                    # A simple way to check if a service is active is to see if it has an IP.
                    # This is a heuristic.
                    interfaces[service] = service
        except Exception as e:
            log.warning(f"Could not list interfaces for DNS: {e}")
        return interfaces

    @staticmethod
    def _is_admin() -> bool:
        """Runtime admin check — delegates to module-level _runtime_is_admin."""
        return _runtime_is_admin()

    def _set_dns_windows(self, iface: str, dns1: str, dns2: str = ""):
        """Set DNS on Windows for a specific interface using netsh."""
        # Using explicit 'address=' parameter is more robust and avoids parsing issues that cause timeouts
        cmd_primary = [
            "netsh",
            "interface",
            "ipv4",
            "set",
            "dnsservers",
            f'name="{iface}"',
            "source=static",
            f"address={dns1}",
            "validate=no",
        ]
        res1 = subprocess.run(
            cmd_primary,
            capture_output=True,
            text=True,
            creationflags=CREATION_FLAGS,
            timeout=8,
            check=False,
        )

        if res1.returncode != 0:
            raise Exception(f"Failed to set primary DNS: {res1.stderr or res1.stdout}")

        # Set secondary DNS if provided
        if dns2:
            cmd_secondary = [
                "netsh",
                "interface",
                "ipv4",
                "add",
                "dnsserver",
                f'name="{iface}"',
                f"address={dns2}",
                "index=2",
            ]
            res2 = subprocess.run(
                cmd_secondary,
                capture_output=True,
                text=True,
                creationflags=CREATION_FLAGS,
                timeout=8,
                check=False,
            )
            if res2.returncode != 0:
                # Log a warning but also raise an exception to notify the user.
                log.warning(
                    f"Failed to set secondary DNS for '{iface}', but primary was set. Error: {res2.stderr or res2.stdout}"
                )
                raise Exception(
                    f"Primary DNS set, but failed to set secondary DNS: {res2.stderr or res2.stdout}"
                )

    def _set_dns_linux(self, iface: str, dns1: str, dns2: str = "", silent: bool = False):
        """Set DNS on Linux using nmcli or systemd."""
        dns_servers = [dns1]
        if dns2:
            dns_servers.append(dns2)

        # Prefer systemd-resolved if available
        if shutil.which("systemd-resolve"):
            cmd = [
                "sudo",
                "systemd-resolve",
                "--interface",
                iface,
                *[f"--set-dns={dns}" for dns in dns_servers],
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
            if res.returncode != 0:
                raise Exception(f"systemd-resolve failed: {res.stderr}")
            # Flush cache
            subprocess.run(
                ["sudo", "systemd-resolve", "--flush-caches"],
                capture_output=True,
                check=False,
            )

        # Fallback to nmcli for NetworkManager
        elif shutil.which("nmcli"):
            dns_str = " ".join(dns_servers)
            cmd = ["sudo", "nmcli", "con", "modify", iface, "ipv4.dns", dns_str]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=8, check=False)
            if res.returncode != 0:
                raise Exception(f"nmcli failed: {res.stderr}")
        else:
            raise Exception(
                "No known DNS management tool (systemd-resolve, nmcli) found."
            )

        # Only show the dialog on the main-thread (UI) path — when called from
        # the automation engine (worker thread), a messagebox here could raise
        # TclError ("main thread is not in main loop") and crash the app.
        if not silent:
            messagebox.showinfo(
                "DNS Applied",
                f"DNS for '{iface}' set successfully.\nIt may take a moment to apply.",
            )

    def _set_dns_macos(self, service: str, dns1: str, dns2: str = "", silent: bool = False):
        """Set DNS on macOS for a specific service."""
        dns_servers = [dns1]
        if dns2:
            dns_servers.append(dns2)
        else:
            dns_servers.append("Empty")  # networksetup needs a value for empty

        cmd = ["sudo", "networksetup", "-setdnsservers", service, *dns_servers]
        res = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        if res.returncode != 0:
            raise Exception(f"networksetup failed: {res.stderr}")

        # Flush DNS cache
        subprocess.run(
            ["sudo", "killall", "-HUP", "mDNSResponder"],
            capture_output=True,
            check=False,
        )
        if not silent:
            messagebox.showinfo("DNS Applied", f"DNS for '{service}' set successfully.")

    # ════════════════════════════════════════════════════════════════════════
    #  IP SCANNER
    # ════════════════════════════════════════════════════════════════════════
    def _build_dns_setter_new(self):
        """Build the DNS Setting tab with a cleaner 2-column layout."""
        t = self.t_setter
        t.grid_columnconfigure(0, weight=3, uniform="dns_setter")
        t.grid_columnconfigure(1, weight=4, uniform="dns_setter")
        t.grid_rowconfigure(0, weight=1)

        # --- Left Column: Server List ---
        left = self._card(t, row=0, col=0, padx=(8, 4), pady=8)
        left.grid_rowconfigure(1, weight=1)
        self._section_title(left, "📋 DNS SERVER LIST", NEON_PURPLE, row=0)

        server_list_frame = ctk.CTkScrollableFrame(
            left, fg_color=BG_HEADER, corner_radius=8
        )
        server_list_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        server_list_frame.grid_columnconfigure(0, weight=1)

        # Populate server list
        row = 0
        for category, servers in self.DNS_SERVERS_LIST.items():
            ctk.CTkLabel(
                server_list_frame,
                text=category,
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=NEON_PURPLE,
            ).grid(row=row, column=0, sticky="w", pady=(8, 4) if row > 0 else (0, 4))
            row += 1
            for dns1, dns2, name, _ in servers:  # Ignore the flag
                btn = ctk.CTkButton(
                    server_list_frame,
                    text=f"{name}\n{dns1}, {dns2}",
                    height=40,
                    fg_color=BG_CARD,
                    hover_color=BORDER,
                    text_color=TEXT_PRIMARY,
                    anchor="w",
                    corner_radius=6,
                    font=ctk.CTkFont(size=12),
                    command=lambda d1=dns1, d2=dns2: self._setter_select_dns(d1, d2),
                )
                btn.grid(row=row, column=0, sticky="ew", pady=2, padx=2)
                row += 1

        # --- Right Column: Configuration and Actions ---
        right = self._card(t, row=0, col=1, padx=(4, 8), pady=8)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)
        self._section_title(right, "⚙️ CONFIGURATION", NEON_AMBER, row=0)

        # Config Frame
        config_frame = ctk.CTkFrame(right, fg_color="transparent")
        config_frame.grid(row=1, column=0, sticky="ew", padx=14, pady=4)
        config_frame.grid_columnconfigure(1, weight=1)

        # Interface Selector — combo + ⟳ rescan + a details line underneath.
        # The combo values are the raw netsh adapter names (that is what gets
        # passed to `netsh ... name=...`), and the label below explains which
        # one is chosen; the placeholder text is never a selectable value.
        ctk.CTkLabel(
            config_frame, text="Network Interface:", font=ctk.CTkFont(size=14)
        ).grid(row=0, column=0, padx=(0, 10), pady=8, sticky="nw")
        iface_row = ctk.CTkFrame(config_frame, fg_color="transparent")
        iface_row.grid(row=0, column=1, sticky="ew", pady=(8, 2))
        iface_row.grid_columnconfigure(0, weight=1)
        self.setter_iface_combo = ctk.CTkComboBox(
            iface_row,
            values=[self._IFACE_SCANNING],
            height=32,
            command=self._on_iface_selected,
        )
        self.setter_iface_combo.grid(row=0, column=0, sticky="ew")
        self.btn_iface_refresh = ctk.CTkButton(
            iface_row,
            text="⟳",
            width=36,
            height=32,
            fg_color=BG_SIDEBAR,
            hover_color=BG_CARD,
            text_color=NEON_CYAN,
            font=ctk.CTkFont(size=17, weight="bold"),
            command=self._populate_dns_interfaces,
        )
        self.btn_iface_refresh.grid(row=0, column=1, padx=(6, 0))
        self.setter_iface_status = ctk.CTkLabel(
            config_frame,
            text="",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            anchor="w",
            justify="left",
            wraplength=300,
        )
        self.setter_iface_status.grid(row=1, column=1, sticky="ew", pady=(0, 4))
        self._populate_dns_interfaces()

        # Custom DNS Inputs
        ctk.CTkLabel(config_frame, text="Primary DNS:", font=ctk.CTkFont(size=14)).grid(
            row=2, column=0, padx=(0, 10), pady=8, sticky="w"
        )
        self.setter_custom_dns1 = ctk.CTkEntry(
            config_frame, placeholder_text="e.g., 8.8.8.8", height=32
        )
        self.setter_custom_dns1.grid(row=2, column=1, sticky="ew", pady=8)

        ctk.CTkLabel(
            config_frame, text="Secondary DNS:", font=ctk.CTkFont(size=14)
        ).grid(row=3, column=0, padx=(0, 10), pady=8, sticky="w")
        self.setter_custom_dns2 = ctk.CTkEntry(
            config_frame, placeholder_text="(optional)", height=32
        )
        self.setter_custom_dns2.grid(row=3, column=1, sticky="ew", pady=8)

        # Action Buttons
        action_frame = ctk.CTkFrame(right, fg_color="transparent")
        action_frame.grid(row=2, column=0, sticky="s", padx=14, pady=20)

        self.btn_setter_apply = ctk.CTkButton(
            action_frame,
            text="✅ Apply DNS",
            width=150,
            height=36,
            fg_color=NEON_BLUE,
            hover_color="#1A60DD",
            text_color="#FFF",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._setter_apply_dns,
        )
        self.btn_setter_apply.pack(side="left", padx=6)

        self.btn_setter_clear = ctk.CTkButton(
            action_frame,
            text="🔄 Restore to DHCP",
            width=150,
            height=36,
            fg_color=NEON_AMBER,
            hover_color="#D97706",
            text_color="#000",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._setter_clear_dns,
        )
        self.btn_setter_clear.pack(side="left", padx=6)

        self.btn_setter_flush = ctk.CTkButton(
            action_frame,
            text="💧 Flush DNS Cache",
            width=150,
            height=36,
            fg_color="#581c87",
            hover_color="#6b21a8",
            text_color="#FFF",
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._setter_flush_dns_cache,
        )
        self.btn_setter_flush.pack(side="left", padx=6)

    def _setter_select_dns(self, dns1: str, dns2: str):
        """Populate the custom DNS fields when a preset is clicked."""
        self.setter_custom_dns1.delete(0, ctk.END)
        self.setter_custom_dns1.insert(0, dns1)
        self.setter_custom_dns2.delete(0, ctk.END)
        self.setter_custom_dns2.insert(0, dns2)

    def _setter_apply_dns(self):
        """UI handler for the 'Set DNS' tab to apply DNS settings."""
        dns1 = self.setter_custom_dns1.get().strip()
        dns2 = self.setter_custom_dns2.get().strip()
        iface = self.setter_iface_combo.get().strip()

        if not dns1:
            messagebox.showwarning(
                "Missing DNS", "Please enter at least a Primary DNS server."
            )
            return
        try:
            ipaddress.ip_address(dns1)
            if dns2:
                ipaddress.ip_address(dns2)
        except ValueError:
            messagebox.showerror(
                "Invalid IP", "Please enter valid IP addresses for the DNS servers."
            )
            return

        self._apply_dns_logic(iface, dns1, dns2)

    def _apply_dns_logic(self, iface: str, dns1: str, dns2: str):
        """Generic helper to apply DNS settings to a specific interface."""
        iface = iface.strip()
        if self._is_iface_placeholder(iface):
            messagebox.showwarning(
                "No Interface",
                "No usable network adapter is selected.\n\n"
                "Click ⟳ next to the interface box to scan again, then pick "
                "your real adapter (e.g. Wi-Fi or Ethernet) from the list.",
            )
            self._populate_dns_interfaces()
            return

        if not self._is_admin():
            messagebox.showwarning(
                "Admin Required",
                "Administrator/root privileges are required to change DNS settings.",
            )
            return

        if not messagebox.askyesno(
            "Confirm DNS Change",
            f"Set DNS for '{iface}' to:\n\nPrimary: {dns1}\nSecondary: {dns2 or '(none)'}\n\nContinue?",
        ):
            return

        try:
            if IS_WINDOWS:
                self._set_dns_windows(iface, dns1, dns2)
            elif IS_LINUX:
                self._set_dns_linux(iface, dns1, dns2)
            elif IS_MACOS:
                self._set_dns_macos(
                    iface, dns1, dns2
                )  # 'iface' is the service name on macOS
            else:
                messagebox.showerror(
                    "Unsupported OS",
                    "DNS setting is not supported on this operating system.",
                )
                return

            threading.Thread(
                target=self._flush_dns_worker, args=(True,), daemon=True
            ).start()
            messagebox.showinfo(
                "Success",
                f"DNS for '{iface}' set successfully.\nIt may take a moment for changes to apply.",
            )
        except Exception as exc:
            log.exception("_setter_apply_dns: %s", exc)
            messagebox.showerror("Error", f"Failed to set DNS:\n{exc}")

    def _setter_clear_dns(self):
        """Restore the selected interface to use DHCP for DNS."""
        iface = self.setter_iface_combo.get().strip()
        if self._is_iface_placeholder(iface):
            messagebox.showwarning(
                "No Interface",
                "Please select a valid network interface (click ⟳ to rescan).",
            )
            self._populate_dns_interfaces()
            return

        if not self._is_admin():
            messagebox.showwarning(
                "Admin Required",
                "Administrator/root privileges are required to change DNS settings.",
            )
            return

        if not messagebox.askyesno(
            "Confirm DNS Restore",
            f"Restore DNS settings for '{iface}' to automatic (DHCP)?",
        ):
            return

        try:
            if IS_WINDOWS:
                cmd = [
                    "netsh",
                    "interface",
                    "ipv4",
                    "set",
                    "dnsservers",
                    f'name="{iface}"',
                    "source=dhcp",
                ]
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    creationflags=CREATION_FLAGS,
                    timeout=8,
                    check=False,
                )
                if res.returncode != 0:
                    raise Exception(res.stderr or res.stdout)

            elif IS_LINUX:
                if shutil.which("systemd-resolve"):
                    cmd = ["sudo", "systemd-resolve", "--interface", iface, "--revert"]
                    res = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                    )
                    if res.returncode != 0:
                        raise Exception(res.stderr)
                elif shutil.which("nmcli"):
                    # Re-apply the connection to get DHCP settings
                    cmd = ["sudo", "nmcli", "con", "up", iface]
                    res = subprocess.run(
                        cmd,
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                    )
                    if res.returncode != 0:
                        raise Exception(res.stderr)
                else:
                    raise Exception("No known DNS management tool found.")

            elif IS_MACOS:
                cmd = ["sudo", "networksetup", "-setdnsservers", iface, "Empty"]
                res = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=8,
                    check=False,
                )
                if res.returncode != 0:
                    raise Exception(res.stderr)

            else:
                raise Exception("Unsupported OS")

            # --- Auto-flush DNS (Task 2) ---
            threading.Thread(
                target=self._flush_dns_worker, args=(True,), daemon=True
            ).start()
        except Exception as exc:
            log.exception("_setter_clear_dns: %s", exc)
            messagebox.showerror("Error", f"Failed to restore DNS:\n{exc}")

    def _setter_flush_dns_cache(self):
        """UI-facing method to trigger DNS cache flush."""
        if not self._is_admin():
            messagebox.showwarning(
                "Admin Required",
                "Administrator/root privileges are required to flush the DNS cache.",
            )
            return

        self.btn_setter_flush.configure(state="disabled", text="Flushing...")
        threading.Thread(target=self._flush_dns_worker, daemon=True).start()

    def _flush_dns_worker(self, silent=False):
        """Worker to flush DNS cache cross-platform."""
        success = False
        err_msg = ""
        try:
            if IS_WINDOWS:
                res = subprocess.run(
                    ["ipconfig", "/flushdns"],
                    capture_output=True,
                    text=True,
                    creationflags=CREATION_FLAGS,
                    timeout=8,
                    check=False,
                )
                if res.returncode == 0:
                    success = True
                else:
                    err_msg = res.stdout or res.stderr
            elif IS_MACOS:
                res1 = subprocess.run(
                    ["sudo", "dscacheutil", "-flushcache"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    check=False,
                )
                res2 = subprocess.run(
                    ["sudo", "killall", "-HUP", "mDNSResponder"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                    check=False,
                )
                if res1.returncode == 0 and res2.returncode == 0:
                    success = True
                else:
                    err_msg = (res1.stderr or res2.stderr).strip()
            elif IS_LINUX:
                if shutil.which("systemd-resolve") and os.path.exists(
                    "/run/systemd/resolve/stub-resolv.conf"
                ):
                    res = subprocess.run(
                        ["sudo", "systemd-resolve", "--flush-caches"],
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                    )
                elif shutil.which("resolvectl"):
                    res = subprocess.run(
                        ["sudo", "resolvectl", "flush-caches"],
                        capture_output=True,
                        text=True,
                        timeout=8,
                        check=False,
                    )
                else:
                    res = None
                    err_msg = "No known DNS flush tool found."
                if res and res.returncode == 0:
                    success = True
                elif res:
                    err_msg = res.stderr

            if not silent:
                msg = (
                    "DNS cache flushed successfully."
                    if success
                    else f"Could not flush DNS cache.\n\nError: {err_msg}"
                )
                self.after(0, lambda: messagebox.showinfo("DNS Flush", msg))
        except Exception as exc:
            log.exception("DNS flush worker error: %s", exc)
            if not silent:
                self.after(
                    0,
                    lambda e=exc: messagebox.showerror(
                        "Flush Failed", f"An unexpected error occurred:\n{e}"
                    ),
                )
        finally:
            if not silent:
                self.after(
                    0,
                    lambda: self.btn_setter_flush.configure(
                        state="normal", text="💧 Flush DNS Cache"
                    ),
                )

    def _dns_tool_get_system_dns(self):
        """Fetches and displays the current system DNS servers.

        The worker never leaves the label on "Detecting...": if the lookup
        fails (or returns nothing) it says so, instead of looking like it is
        still working forever.
        """

        def worker():
            try:
                _, dns = get_gateway_and_dns()
            except Exception as exc:
                log.debug("system DNS lookup failed: %s", exc)
                dns = ""
            text = f"System DNS: {dns}" if dns else "System DNS: unavailable (retry)"
            self._safe_after(0, lambda: self.dns_sys_label.configure(text=text))

        threading.Thread(target=worker, daemon=True).start()

    def _dns_tool_resolve(self):
        """Handler for the 'Resolve' button in the DNS Tools tab."""
        target = self.dns_lookup_entry.get().strip()
        if not target:
            return
        self._log(self.dns_lookup_output, f"\n▶ Resolving: {target}\n")
        threading.Thread(
            target=self._dns_tool_resolve_worker, args=(target,), daemon=True
        ).start()

    def _dns_tool_reverse(self):
        """Handler for the 'Reverse Lookup' button."""
        target = self.dns_lookup_entry.get().strip()
        if not target:
            return
        self._log(self.dns_lookup_output, f"\n▶ Reverse lookup for: {target}\n")
        threading.Thread(
            target=self._dns_tool_reverse_worker, args=(target,), daemon=True
        ).start()

    def _dns_tool_resolve_worker(self, domain: str):
        """Worker to resolve A and AAAA records for a domain."""
        output = []
        try:
            # getaddrinfo is more modern and can get both IPv4 and IPv6
            results = socket.getaddrinfo(domain, None)
            ipv4 = {res[4][0] for res in results if res[0] == socket.AF_INET}
            ipv6 = {res[4][0] for res in results if res[0] == socket.AF_INET6}

            if ipv4:
                output.append("  A (IPv4) Records:")
                output.extend([f"    → {ip}" for ip in sorted(list(ipv4))])
            if ipv6:
                output.append("\n  AAAA (IPv6) Records:")
                output.extend([f"    → {ip}" for ip in sorted(list(ipv6))])

            if not output:
                output.append("  No A or AAAA records found.")

        except socket.gaierror as e:
            output.append(f"  ❌ Error: {e}")
        self._log(self.dns_lookup_output, "\n".join(output) + "\n")

    def _dns_tool_reverse_worker(self, ip: str):
        """Worker to perform a reverse DNS lookup."""
        try:
            hostname, _, _ = socket.gethostbyaddr(ip)
            self._log(self.dns_lookup_output, f"  ✅ Hostname: {hostname}\n")
        except (socket.herror, socket.gaierror) as e:
            self._log(self.dns_lookup_output, f"  ❌ Error: {e}\n")


