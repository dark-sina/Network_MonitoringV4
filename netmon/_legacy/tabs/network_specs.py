"""
netmon.tabs.network_specs
────────────────────────
Interfaces/Network-Specs tab and the raw OS network config dump.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class NetworkSpecsMixin:
    def _build_network_specs(self):
        t = self.t_specs
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=2)
        t.grid_rowconfigure(2, weight=1)

        # Adapters table
        adapt = self._card(t, row=0, padx=6, pady=4)
        adapt.grid_rowconfigure(1, weight=1)
        self._section_title(adapt, "🔌 ACTIVE NETWORK ADAPTERS", NEON_CYAN, row=0)
        self.tv_active_adapters = self._treeview(
            adapt,
            ("Adapter", "Status", "IPv4", "MAC", "Speed", "MTU", "Sent", "Received"),
            (200, 70, 150, 170, 90, 70, 120, 120),
            row=1,
        )
        # Column sizing: EVERY column stretches, so extra width spreads
        # across the whole table instead of ballooning the Adapter column
        # (previously only Adapter had stretch=True and absorbed ALL the
        # extra space, pushing the rightmost columns off the edge on narrow
        # windows). The min widths are tuned so the full table — every
        # column fully visible — fits even the smallest supported window.
        tv_a = self.tv_active_adapters
        tv_a.column("Adapter", width=250, minwidth=130, anchor="w", stretch=True)
        tv_a.column("Status", width=75, minwidth=60, stretch=True)
        tv_a.column("IPv4", width=160, minwidth=110, anchor="w", stretch=True)
        tv_a.column("MAC", width=180, minwidth=130, anchor="w", stretch=True)
        tv_a.column("Speed", width=95, minwidth=70, stretch=True)
        tv_a.column("MTU", width=75, minwidth=55, stretch=True)
        tv_a.column("Sent", width=110, minwidth=80, stretch=True)
        tv_a.column("Received", width=120, minwidth=85, stretch=True)

        # Quick info row
        qf = ctk.CTkFrame(t, fg_color="transparent")
        qf.grid(row=1, column=0, sticky="nsew", padx=6, pady=4)
        qf.grid_columnconfigure(0, weight=1)
        qf.grid_columnconfigure(1, weight=1)
        qf.grid_rowconfigure(0, weight=1)

        mac_card = self._card(qf, row=0, col=0)
        mac_card.grid_rowconfigure(1, weight=1)
        self._section_title(mac_card, "🏷️  PRIMARY ADAPTER INFO", NEON_AMBER, row=0)
        inf = ctk.CTkFrame(mac_card, fg_color="transparent")
        inf.grid(row=1, column=0, sticky="nsew", padx=14, pady=12)
        self.lbl_mac = ctk.CTkLabel(
            inf,
            text="MAC: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
        )
        self.lbl_mac.pack(anchor="w", pady=4)
        self.lbl_local_ip = ctk.CTkLabel(
            inf,
            text="Local IP: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=NEON_GREEN,
            justify="left",
        )
        self.lbl_local_ip.pack(anchor="w", pady=4)
        self.lbl_gateway = ctk.CTkLabel(
            inf,
            text="Gateway: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
        )
        self.lbl_gateway.pack(anchor="w", pady=4)
        self.lbl_dns_info = ctk.CTkLabel(
            inf,
            text="DNS: —",
            font=ctk.CTkFont(size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
            anchor="w",
            wraplength=480,  # full DNS list wraps instead of being cut off
        )
        self.lbl_dns_info.pack(anchor="w", pady=4)

        sig_card = self._card(qf, row=0, col=1)
        sig_card.grid_rowconfigure(1, weight=1)
        self._section_title(sig_card, "📶 CONNECTION STATUS", NEON_GREEN, row=0)
        sf2 = ctk.CTkFrame(sig_card, fg_color="transparent")
        sf2.grid(row=1, column=0, sticky="nsew", padx=14, pady=12)
        self.lbl_signal = ctk.CTkLabel(
            sf2,
            text="Signal: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=NEON_GREEN,
            justify="left",
        )
        self.lbl_signal.pack(anchor="w", pady=4)
        self.lbl_conn_st = ctk.CTkLabel(
            sf2,
            text="Status: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
        )
        self.lbl_conn_st.pack(anchor="w", pady=4)
        self.lbl_ssid = ctk.CTkLabel(
            sf2,
            text="SSID: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
        )
        self.lbl_ssid.pack(anchor="w", pady=4)
        self.lbl_conn_type = ctk.CTkLabel(
            sf2,
            text="Type: —",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color=TEXT_PRIMARY,
            justify="left",
        )
        self.lbl_conn_type.pack(anchor="w", pady=4)

        # Live speeds
        live = self._card(t, row=2, padx=6, pady=4)
        live.grid_columnconfigure(0, weight=1)
        live.grid_columnconfigure(1, weight=1)
        self._section_title(
            live, "📊 LIVE SEND / RECEIVE SPEEDS", NEON_PINK, row=0, colspan=2
        )

        for col, label, attr, color in (
            (0, "📤 SEND LIVE", "lbl_send_live", NEON_PINK),
            (1, "📥 RECEIVE LIVE", "lbl_recv_live", NEON_CYAN),
        ):
            fr = ctk.CTkFrame(live, fg_color="transparent")
            fr.grid(row=1, column=col, sticky="nsew", padx=14, pady=14)
            ctk.CTkLabel(
                fr,
                text=label,
                font=ctk.CTkFont(size=14, weight="bold"),
                text_color=color,
            ).pack(anchor="w", pady=(0, 8))
            lbl = ctk.CTkLabel(
                fr,
                text="0.00 MB/s",
                font=ctk.CTkFont(size=24, weight="bold"),
                text_color=color,
            )
            lbl.pack(anchor="w", pady=4)
            setattr(self, attr, lbl)

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 3 — SPEEDTEST (با upload واقعی)
    # ════════════════════════════════════════════════════════════════════════
    def _build_network_config(self):
        t = self.t_config
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(1, weight=1)

        hdr_f = ctk.CTkFrame(t, fg_color="transparent")
        hdr_f.grid(row=0, column=0, sticky="ew", padx=10, pady=10)
        hdr_f.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr_f,
            text="🌐 NETWORK CONFIGURATION",
            font=ctk.CTkFont(family=ui_family(), size=18, weight="bold"),
            text_color=NEON_CYAN,
        ).pack(anchor="w", side="left")
        ctk.CTkButton(
            hdr_f,
            text="🔄 Refresh",
            width=100,
            height=32,
            fg_color=NEON_AMBER,
            text_color="#000",
            command=self._refresh_netconfig,
        ).pack(side="right", padx=5)

        sf = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        sf.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.netconfig_text = ctk.CTkTextbox(
            sf, fg_color=BG_HEADER, font=(mono_family(), 14), text_color=TEXT_PRIMARY
        )
        self.netconfig_text.pack(fill="both", expand=True, padx=12, pady=12)
        self._refresh_netconfig()

    def _refresh_netconfig(self):
        """Fetch network config cross-platform in a background thread."""
        self.netconfig_text.configure(state="normal")
        self.netconfig_text.delete("0.0", "end")
        self.netconfig_text.insert("0.0", "Fetching network configuration...")
        self.netconfig_text.configure(state="disabled")

        def worker():
            output = ""
            try:
                if IS_WINDOWS:
                    result = subprocess.run(
                        ["ipconfig", "/all"],
                        capture_output=True,
                        text=True,
                        creationflags=CREATION_FLAGS,
                        timeout=8,
                        check=False,
                    )
                    output = result.stdout
                else:
                    cmds = (
                        [["ip", "addr"], ["ip", "route"], ["cat", "/etc/resolv.conf"]]
                        if IS_LINUX
                        else [["ifconfig"], ["netstat", "-rn"]]
                    )
                    parts = []
                    for cmd in cmds:
                        try:
                            out = subprocess.check_output(
                                cmd, timeout=4, stderr=subprocess.DEVNULL
                            ).decode()
                            parts.append(f"─── {' '.join(cmd)} ───\n{out}")
                        except Exception:
                            pass
                    output = "\n\n".join(parts)
            except Exception as exc:
                output = f"Error fetching network config: {exc}"
                log.warning("netconfig error: %s", exc)

            self.after(0, lambda: self._update_netconfig_ui(output))

        threading.Thread(target=worker, daemon=True).start()

    def _update_netconfig_ui(self, output: str):
        self.netconfig_text.configure(state="normal")
        self.netconfig_text.delete("0.0", "end")
        self.netconfig_text.insert("0.0", output or "(no output)")
        self.netconfig_text.configure(state="disabled")

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 10 — HELP
    # ════════════════════════════════════════════════════════════════════════
    def _get_network_specs(self) -> dict:
        specs = {
            "adapters": [],
            "mac": "—",
            "local_ip": local_ip(),
            "gateway": "—",
            "dns": "—",
            "signal": "—",
            "status": "—",
            "ssid": "—",
            "conn_type": "—",
        }
        try:
            if_addrs = psutil.net_if_addrs()
            if_stats = psutil.net_if_stats()
            if_io = psutil.net_io_counters(pernic=True)

            for name, st in if_stats.items():
                ip = "—"
                mac = "—"
                for a in if_addrs.get(name, []):
                    if a.family == socket.AF_INET:
                        ip = a.address
                    # Windows: family = -1, Unix: family = 17/18 or by name
                    fam_name = (
                        a.family.name if hasattr(a.family, "name") else str(a.family)
                    )
                    if (
                        a.family in (-1, 17, 18, 33)
                        or "LINK" in fam_name
                        or "PACKET" in fam_name
                    ):
                        mac = a.address
                        # Normalize: convert dashes to colons
                        if mac and "-" in mac:
                            mac = mac.replace("-", ":")
                nio = if_io.get(name)
                specs["adapters"].append(
                    {
                        "name": name,
                        "status": "UP" if st.isup else "DOWN",
                        "isup": st.isup,
                        "ip": ip,
                        "mac": mac,
                        "speed": f"{st.speed} Mbps" if st.speed > 0 else "—",
                        "mtu": f"{st.mtu} B" if st.mtu > 0 else "—",
                        "sent": fmt_bytes(nio.bytes_sent) if nio else "—",
                        "recv": fmt_bytes(nio.bytes_recv) if nio else "—",
                    }
                )

            # Get primary adapter MAC
            if specs["adapters"]:
                specs["mac"] = specs["adapters"][0]["mac"]

            # Fallback to system command if psutil didn't find MAC
            if specs["mac"] == "—":
                specs["mac"] = get_mac_address()
                if specs["mac"] != "—" and specs["adapters"]:
                    specs["adapters"][0]["mac"] = specs["mac"]

            gw, dns = get_gateway_and_dns()
            specs["gateway"] = gw
            specs["dns"] = dns

            wifi = get_wifi_info()
            specs.update(wifi)
            specs["status"] = (
                "Connected" if specs["local_ip"] not in ("—", "Disconnected") else "Disconnected"
            )
        except Exception as exc:
            log.warning("get_network_specs: %s", exc)
        return specs

    def _update_network_specs(self, specs: dict, dl: float, ul: float):
        try:
            self.lbl_mac.configure(text=f"MAC: {specs['mac']}")
            self.lbl_local_ip.configure(text=f"Local IP: {specs['local_ip']}")
            self.lbl_gateway.configure(text=f"Gateway: {specs['gateway']}")
            # Full DNS list — no truncation; the label wraps if needed.
            self.lbl_dns_info.configure(text=f"DNS: {specs.get('dns', '—')}")
            self.lbl_signal.configure(
                text=f"Signal: {specs['signal']}",
                text_color=NEON_GREEN if specs["signal"] != "—" else TEXT_PRIMARY,
            )
            self.lbl_conn_st.configure(text=f"Status: {specs['status']}")
            self.lbl_ssid.configure(text=f"SSID: {specs['ssid']}")
            self.lbl_conn_type.configure(
                text=f"Type: {specs.get('conn_type') or 'Ethernet'}"
            )

            self.tv_active_adapters.delete(*self.tv_active_adapters.get_children())
            for i, a in enumerate(specs["adapters"]):
                tag = "zebra" if i % 2 else ""
                self.tv_active_adapters.insert(
                    "",
                    "end",
                    values=(
                        a["name"],
                        ("✓ UP" if a["isup"] else "✗ DOWN"),
                        a["ip"],
                        a["mac"],
                        a["speed"],
                        a["mtu"],
                        a["sent"],
                        a["recv"],
                    ),
                    tags=(tag,),
                )
            self.tv_active_adapters.tag_configure("zebra", background=self._tv_zebra_bg)

            self.lbl_send_live.configure(text=f"{ul:.2f} MB/s")
            self.lbl_recv_live.configure(text=f"{dl:.2f} MB/s")
        except Exception as exc:
            log.debug("update_network_specs: %s", exc)

    # ════════════════════════════════════════════════════════════════════════
    #  GLOBAL CONTROLS
    # ════════════════════════════════════════════════════════════════════════
    def _update_link_speed(self):
        """Finds the active network adapter and updates the link speed."""
        try:
            stats = psutil.net_if_stats()
            # Find the fastest active, non-loopback interface
            fastest_speed = 0
            active_iface = None
            for iface, stat in stats.items():
                if (
                    stat.isup
                    and stat.speed > fastest_speed
                    and "loopback" not in iface.lower()
                ):
                    fastest_speed = stat.speed
                    active_iface = iface

            if active_iface and fastest_speed > 0:
                self.link_speed_bps = fastest_speed * 1_000_000
                log.debug(
                    f"Updated link speed for '{active_iface}' to {fastest_speed} Mbps"
                )
        except Exception as e:
            log.warning(f"Could not determine link speed: {e}")

