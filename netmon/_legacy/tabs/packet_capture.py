"""
netmon.tabs.packet_capture
─────────────────────────
Packet Capture tab: a lightweight raw-socket packet sniffer with filters, stats and pcap export.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class PacketCaptureMixin:
    def _pc_friendly(self, proto, src, dst, sport, dport, length):
        pn = self._PC_PROTO_NAMES.get(proto, f"Proto-{proto}")
        if proto == 17 and dport == 53:
            return f"DNS query to {dst}"
        if proto == 17 and sport == 53:
            return f"DNS reply from {src}"
        if proto == 6:
            svc = self._PC_PORT_LABEL.get(dport, "")
            tag = f" {svc}" if svc else ""
            return f"TCP{tag}  {sport}\u2192{dport}  ({length} B)"
        if proto == 1:
            return f"ICMP  {src} \u2192 {dst}"
        if proto == 0x0806:
            return f"ARP  {src} \u2194 {dst}"
        return f"{pn}  {sport}\u2192{dport}  ({length} B)"

    # ── TCP flag helpers ──────────────────────────────────────────────
    @staticmethod
    def _pc_tcp_flags(flags: int) -> str:
        parts = []
        if flags & 0x02: parts.append("SYN")
        if flags & 0x10: parts.append("ACK")
        if flags & 0x01: parts.append("FIN")
        if flags & 0x04: parts.append("RST")
        if flags & 0x08: parts.append("PSH")
        if flags & 0x20: parts.append("URG")
        return ", ".join(parts)

    @staticmethod
    def _pc_flag_explain(fstr: str) -> str:
        if "SYN" in fstr and "ACK" not in fstr:
            return "New connection handshake (step 1/3)"
        if "SYN" in fstr and "ACK" in fstr:
            return "Handshake acknowledgement (step 2/3)"
        if "FIN" in fstr and "ACK" in fstr:
            return "Connection closing gracefully"
        if "RST" in fstr:
            return "Connection forcefully reset (error or refused)"
        if "PSH" in fstr and "ACK" in fstr:
            return "Pushing data to the application now"
        if "ACK" in fstr:
            return "Acknowledging received data"
        return ""

    # ── DNS name extraction ──────────────────────────────────────────
    @staticmethod
    def _pc_dns_name(raw: bytes, offset: int) -> str:
        try:
            pos = offset + 12
            parts = []
            for _ in range(10):
                if pos >= len(raw): break
                ln = raw[pos]
                if ln == 0: break
                if ln >= 192: break
                pos += 1
                if pos + ln > len(raw): break
                parts.append(raw[pos:pos + ln].decode("ascii", errors="ignore"))
                pos += ln
            return ".".join(parts) if parts else ""
        except Exception:
            return ""


    # ── Build the full Packet Capture tab ─────────────────────────────
    def _build_packet_capture(self):
        t = self.t_capture
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(2, weight=1)

        # ═══ ROW 0 — Main Controls ═══════════════════════════════════════
        ctrl = ctk.CTkFrame(t, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        ctrl.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 3))

        # Start / Stop
        self._pc_capturing = False
        self._pc_btn_start = ctk.CTkButton(
            ctrl, text="\u25b6 Start Capture", width=140, height=36,
            fg_color=NEON_GREEN, hover_color="#1B7A35",
            text_color="#FFF", font=ctk.CTkFont(size=15, weight="bold"),
            command=self._pc_toggle)
        self._pc_btn_start.pack(side="left", padx=8, pady=8)

        # Clear
        ctk.CTkButton(
            ctrl, text="\U0001f5d1 Clear", width=72, height=34,
            fg_color=BG_CARD, text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(size=13), command=self._pc_clear
        ).pack(side="left", padx=3)

        # Export CSV
        ctk.CTkButton(
            ctrl, text="CSV \U0001f4e5", width=60, height=34,
            fg_color=BG_CARD, text_color=TEXT_PRIMARY,
            font=ctk.CTkFont(size=12), command=self._pc_export_csv
        ).pack(side="left", padx=2)

        # Export PCAP
        ctk.CTkButton(
            ctrl, text="PCAP \U0001f4be", width=66, height=34,
            fg_color=BG_CARD, text_color=NEON_CYAN,
            font=ctk.CTkFont(size=12), command=self._pc_export_pcap
        ).pack(side="left", padx=2)

        # ── Separator ──
        ctk.CTkFrame(ctrl, width=2, height=24, fg_color=BORDER).pack(
            side="left", padx=8, pady=6)

        # Protocol filter buttons
        self._pc_proto_filter = "ALL"
        self._pc_proto_btns = {}
        for lbl, clr in [("ALL", TEXT_MUTED), ("TCP", NEON_GREEN),
                          ("UDP", NEON_BLUE), ("DNS", NEON_CYAN),
                          ("ICMP", NEON_AMBER), ("ARP", NEON_PURPLE)]:
            b = ctk.CTkButton(
                ctrl, text=lbl, width=44, height=26, corner_radius=8,
                fg_color=BG_CARD, text_color=clr,
                font=ctk.CTkFont(size=11, weight="bold"),
                border_width=1, border_color=clr,
                command=lambda l=lbl: self._pc_set_proto(l))
            b.pack(side="left", padx=2)
            self._pc_proto_btns[lbl] = b

        # ── Separator ──
        ctk.CTkFrame(ctrl, width=2, height=24, fg_color=BORDER).pack(
            side="left", padx=8, pady=6)

        # Auto-scroll toggle
        self._pc_auto_scroll = True
        self._pc_btn_scroll = ctk.CTkButton(
            ctrl, text="\u2b07 Auto-scroll: ON", width=125, height=26,
            fg_color=NEON_GREEN, hover_color="#1B7A35",
            text_color="#FFF", font=ctk.CTkFont(size=11, weight="bold"),
            command=self._pc_toggle_scroll)
        self._pc_btn_scroll.pack(side="left", padx=3)

        # Live stats (right side)
        self._pc_lbl_rate = ctk.CTkLabel(
            ctrl, text="\U0001f4ca 0 pkt/s \u2022 0 KB/s",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=NEON_AMBER)
        self._pc_lbl_rate.pack(side="right", padx=10)

        self._pc_lbl_count = ctk.CTkLabel(
            ctrl, text="0 shown \u2022 0 B total",
            font=ctk.CTkFont(size=13), text_color=TEXT_MUTED)
        self._pc_lbl_count.pack(side="right", padx=10)

        # ═══ ROW 1 — Filter Bar ══════════════════════════════════════════
        filt = ctk.CTkFrame(t, fg_color=BG_CARD, corner_radius=12,
                            border_width=1, border_color=BORDER)
        filt.grid(row=1, column=0, sticky="ew", padx=8, pady=3)

        # Search
        ctk.CTkLabel(filt, text="\U0001f50d", font=ctk.CTkFont(size=14),
                     text_color=NEON_CYAN).pack(side="left", padx=(10, 2), pady=6)
        self._pc_search = ctk.CTkEntry(
            filt, placeholder_text="Search packets...", width=180, height=26,
            font=ctk.CTkFont(size=12))
        self._pc_search.pack(side="left", padx=3, pady=6)
        self._pc_search.bind("<KeyRelease>", lambda e: self._pc_apply_filters())

        # Source IP
        ctk.CTkLabel(filt, text="\U0001f4e1 From:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=NEON_GREEN).pack(side="left", padx=(10, 2), pady=6)
        self._pc_f_src = ctk.CTkEntry(
            filt, placeholder_text="Source IP", width=115, height=26,
            font=ctk.CTkFont(size=12))
        self._pc_f_src.pack(side="left", padx=3, pady=6)
        self._pc_f_src.bind("<KeyRelease>", lambda e: self._pc_apply_filters())

        # Dest IP
        ctk.CTkLabel(filt, text="\U0001f4e5 To:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=NEON_AMBER).pack(side="left", padx=(10, 2), pady=6)
        self._pc_f_dst = ctk.CTkEntry(
            filt, placeholder_text="Dest IP", width=115, height=26,
            font=ctk.CTkFont(size=12))
        self._pc_f_dst.pack(side="left", padx=3, pady=6)
        self._pc_f_dst.bind("<KeyRelease>", lambda e: self._pc_apply_filters())

        # Port
        ctk.CTkLabel(filt, text="\U0001f50c Port:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color=NEON_PURPLE).pack(side="left", padx=(10, 2), pady=6)
        self._pc_f_port = ctk.CTkEntry(
            filt, placeholder_text="Any", width=58, height=26,
            font=ctk.CTkFont(size=12))
        self._pc_f_port.pack(side="left", padx=3, pady=6)
        self._pc_f_port.bind("<KeyRelease>", lambda e: self._pc_apply_filters())

        # Min size
        ctk.CTkLabel(filt, text="\U0001f4cf Min:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="#7C3AED").pack(side="left", padx=(10, 2), pady=6)
        self._pc_f_minsz = ctk.CTkEntry(
            filt, placeholder_text="0", width=50, height=26,
            font=ctk.CTkFont(size=12))
        self._pc_f_minsz.pack(side="left", padx=3, pady=6)
        self._pc_f_minsz.bind("<KeyRelease>", lambda e: self._pc_apply_filters())

        # Clear all filters
        ctk.CTkButton(
            filt, text="\u2715 Clear All", width=78, height=26, corner_radius=6,
            fg_color=BG_CARD, text_color="#EF4444",
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self._pc_clear_filters
        ).pack(side="left", padx=(8, 4), pady=6)

        # Max packets badge
        self._pc_lbl_limit = ctk.CTkLabel(
            filt, text=f"\u26a0 Max: {self._PC_MAX_PACKETS}",
            font=ctk.CTkFont(size=11), text_color=TEXT_MUTED)
        self._pc_lbl_limit.pack(side="right", padx=10, pady=6)

        # ═══ ROW 2 — Body: Table + Detail ════════════════════════════════
        body = ctk.CTkFrame(t, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=8, pady=(3, 6))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        # ── Packet Table ──
        tc = self._card(body, row=0, col=0, padx=(0, 4))
        tc.grid_rowconfigure(1, weight=1)
        self._section_title(tc, "\U0001f4e1 CAPTURED PACKETS", NEON_CYAN, row=0)

        cols = ("#", "Time", "Source", "\u2192", "Destination", "Proto", "Port", "Len", "Info")
        widths = (38, 68, 115, 18, 115, 42, 42, 42, 310)
        self._pc_tree = self._treeview(tc, cols, widths, row=1)

        # Row color tags
        self._pc_tree.tag_configure("t_TCP", foreground="#2EA043")
        self._pc_tree.tag_configure("t_UDP", foreground="#3B82F6")
        self._pc_tree.tag_configure("t_ICMP", foreground="#D97706")
        self._pc_tree.tag_configure("t_ARP", foreground="#A855F7")
        self._pc_tree.tag_configure("t_other", foreground="#E6EAEF")
        self._pc_tree.tag_configure("r0", background="#1A1F2E")
        self._pc_tree.tag_configure("r1", background="#161B22")
        self._pc_tree.bind("<<TreeviewSelect>>", self._pc_on_select)
        self._pc_tree.bind("<Button-3>", self._pc_ctx_menu)
        self._pc_tree.bind("<Button-2>", self._pc_ctx_menu)

        # ── Detail Panel ──
        dc = self._card(body, row=0, col=1, padx=(4, 0))
        dc.grid_rowconfigure(1, weight=1)
        self._section_title(dc, "\U0001f50d PACKET DETAIL", NEON_AMBER, row=0)
        self._pc_detail = ctk.CTkTextbox(
            dc, fg_color=BG_HEADER, font=(mono_family(), 13),
            text_color=NEON_CYAN, wrap="word")
        self._pc_detail.grid(row=1, column=0, sticky="nsew", padx=12, pady=(4, 12))
        self._pc_detail.configure(state="disabled")

        self._pc_detail_welcome()

        # ═══ Internal State ══════════════════════════════════════════════
        self._pc_sock = None
        self._pc_packets = []
        self._pc_id = 0
        self._pc_total_bytes = 0
        self._pc_rate_n = 0
        self._pc_rate_b = 0
        self._pc_rate_t = time.time()
        self._pc_ctx_menu_w = None

        # Kick off stats updater
        self._pc_stats_tick()
        self._pc_set_proto("ALL")

    def _pc_detail_welcome(self):
        self._pc_write(
            "\U0001f4e1 Packet Capture \u2014 Quick Guide\n"
            "\u2500" * 32 + "\n\n"
            "1) Press \u25b6 Start Capture (top-left)\n"
            "   All network traffic appears instantly.\n\n"
            "2) Use filter buttons to focus:\n"
            "   ALL | TCP | UDP | DNS | ICMP | ARP\n\n"
            "3) Type in the search bar to find\n"
            "   specific IPs, ports, or keywords.\n\n"
            "4) Click a packet \u2192 full detail appears\n"
            "   here on the right.\n\n"
            "5) Right-click any packet for:\n"
            "   \u2022 Copy IP  \u2022 Filter by IP\n"
            "   \u2022 Ping  \u2022 Traceroute\n"
            "   \u2022 Connection stats\n\n"
            "\U0001f7e2 GREEN = TCP (web, chat, games)\n"
            "\U0001f535 BLUE  = UDP (streaming, DNS)\n"
            "\U0001f7e0 ORANGE= ICMP (ping)\n"
            "\U0001f7e3 PURPLE= ARP (local discovery)\n\n"
            f"\u26a0\u0fe0f Memory limit: {self._PC_MAX_PACKETS} packets\n"
        )


    # ── Filter logic ──────────────────────────────────────────────────
    def _pc_set_proto(self, label):
        self._pc_proto_filter = label
        for n, b in self._pc_proto_btns.items():
            b.configure(border_width=2 if n == label else 1)
        self._pc_apply_filters()

    def _pc_matches(self, p) -> bool:
        # Protocol
        pf = self._pc_proto_filter
        if pf != "ALL":
            if pf == "DNS":
                if p.get("dport") != 53 and p.get("sport") != 53:
                    return False
            elif p.get("proto") != pf:
                return False
        # Source IP (substring)
        sf = self._pc_f_src.get().strip()
        if sf and sf not in p.get("src", ""):
            return False
        # Dest IP (substring)
        df = self._pc_f_dst.get().strip()
        if df and df not in p.get("dst", ""):
            return False
        # Port
        port_f = self._pc_f_port.get().strip()
        if port_f:
            try:
                pn = int(port_f)
                if p.get("sport") != pn and p.get("dport") != pn:
                    return False
            except ValueError:
                pass
        # Min size
        minsz = self._pc_f_minsz.get().strip()
        if minsz:
            try:
                if p.get("len", 0) < int(minsz):
                    return False
            except ValueError:
                pass
        # Search text
        q = self._pc_search.get().strip().lower()
        if q:
            hay = f"{p.get('src','')} {p.get('dst','')} {p.get('info','')} {p.get('proto','')}".lower()
            if q not in hay:
                return False
        return True

    def _pc_apply_filters(self):
        self._pc_tree.delete(*self._pc_tree.get_children())
        shown = 0
        for p in self._pc_packets:
            if self._pc_matches(p):
                self._pc_insert(p, shown)
                shown += 1
        self._pc_lbl_count.configure(
            text=f"{shown} shown \u2022 {self._fmt(self._pc_total_bytes)} total")

    def _pc_clear_filters(self):
        self._pc_search.delete(0, ctk.END)
        self._pc_f_src.delete(0, ctk.END)
        self._pc_f_dst.delete(0, ctk.END)
        self._pc_f_port.delete(0, ctk.END)
        self._pc_f_minsz.delete(0, ctk.END)
        self._pc_set_proto("ALL")

    # ── Insert a row into the treeview ───────────────────────────────
    def _pc_insert(self, p, idx=0):
        pn = p.get("proto", "")
        tag_p = f"t_{pn}" if pn in self._PC_PROTO_COLORS else "t_other"
        tag_r = "r0" if idx % 2 == 0 else "r1"
        dport = p.get("dport", 0) or 0
        self._pc_tree.insert("", "end", values=(
            p["id"], p["time"], p["src"], "\u2192", p["dst"],
            pn, str(dport) if dport else "", str(p["len"]), p["info"]),
            tags=(tag_p, tag_r))

    # ── Write to detail panel ────────────────────────────────────────
    def _pc_write(self, text):
        self._pc_detail.configure(state="normal")
        self._pc_detail.delete("1.0", "end")
        self._pc_detail.insert("1.0", text)
        self._pc_detail.configure(state="disabled")

    # ── Live stats ticker ────────────────────────────────────────────
    def _pc_stats_tick(self):
        now = time.time()
        dt = now - self._pc_rate_t
        if dt >= 1.0:
            pps = self._pc_rate_n / dt
            bps = self._pc_rate_b / dt
            self._pc_lbl_rate.configure(
                text=f"\U0001f4ca {pps:.0f} pkt/s \u2022 {self._fmt(bps)}/s")
            self._pc_rate_n = 0
            self._pc_rate_b = 0
            self._pc_rate_t = now
        # Refresh count
        shown = sum(1 for p in self._pc_packets if self._pc_matches(p))
        self._pc_lbl_count.configure(
            text=f"{shown} shown \u2022 {self._fmt(self._pc_total_bytes)} total")
        if self._pc_capturing:
            self.after(1000, self._pc_stats_tick)

    # ── Auto-scroll toggle ───────────────────────────────────────────
    def _pc_toggle_scroll(self):
        self._pc_auto_scroll = not self._pc_auto_scroll
        if self._pc_auto_scroll:
            self._pc_btn_scroll.configure(
                text="\u2b07 Auto-scroll: ON",
                fg_color=NEON_GREEN, hover_color="#1B7A35")
        else:
            self._pc_btn_scroll.configure(
                text="\u23f8 Auto-scroll: OFF",
                fg_color="#7F1D1D", hover_color="#991B1B")

    # ── Start / Stop / Toggle ────────────────────────────────────────
    def _pc_toggle(self):
        if self._pc_capturing:
            self._pc_stop()
        else:
            self._pc_start()

    def _pc_start(self):
        try:
            if IS_WINDOWS:
                s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
                s.bind((local_ip(), 0))
                s.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
                s.ioctl(0x98000001, socket.RCVALL_ON)  # SIO_RCVALL
            elif IS_LINUX:
                s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.ntohs(0x0003))
            else:
                s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
        except OSError as exc:
            messagebox.showerror("Capture Error",
                f"Could not open capture socket:\n{exc}\n\n"
                "Make sure the app is running as Administrator.")
            return

        self._pc_sock = s
        self._pc_capturing = True
        self._pc_rate_n = 0
        self._pc_rate_b = 0
        self._pc_rate_t = time.time()
        self._pc_btn_start.configure(
            text="\u23f9 Stop Capture", fg_color="#7F1D1D", hover_color="#991B1B")
        self._pc_write(
            "\U0001f534 Capturing...\n"
            "\u2500" * 32 + "\n\n"
            "All network packets will appear\n"
            "in the table on the left.\n\n"
            "Click any packet for full details.\n"
            "Right-click for quick actions.\n\n"
            "Tip: Use the filters above to\n"
            "narrow down results in real-time.\n")
        self._pc_stats_tick()
        threading.Thread(target=self._pc_loop, daemon=True).start()

    def _pc_stop(self):
        self._pc_capturing = False
        if self._pc_sock:
            try:
                if IS_WINDOWS:
                    self._pc_sock.ioctl(0x98000001, socket.RCVALL_OFF)
            except Exception:
                pass
            try:
                self._pc_sock.close()
            except Exception:
                pass
            self._pc_sock = None
        self._pc_btn_start.configure(
            text="\u25b6 Start Capture", fg_color=NEON_GREEN, hover_color="#1B7A35")
        self._pc_lbl_rate.configure(text="\U0001f4ca 0 pkt/s \u2022 0 KB/s (stopped)")

    def _pc_clear(self):
        self._pc_packets.clear()
        self._pc_id = 0
        self._pc_total_bytes = 0
        self._pc_rate_n = 0
        self._pc_rate_b = 0
        self._pc_tree.delete(*self._pc_tree.get_children())
        self._pc_lbl_count.configure(text="0 shown \u2022 0 B total")
        self._pc_lbl_rate.configure(text="\U0001f4ca 0 pkt/s \u2022 0 KB/s")
        self._pc_detail_welcome()

    # ── Capture loop (background thread) ─────────────────────────────
    def _pc_loop(self):
        """Capture loop running in a background thread."""
        while self._pc_capturing:
            try:
                if self._pc_sock is None:
                    break
                raw, _ = self._pc_sock.recvfrom(65535)
            except OSError:
                if not self._pc_capturing:
                    break
                time.sleep(0.05)
                continue
            except Exception:
                continue

            pkt = self._pc_parse(raw)
            if not pkt:
                continue

            self._pc_id += 1
            pkt["id"] = self._pc_id

            if len(self._pc_packets) >= self._PC_MAX_PACKETS:
                self._pc_packets.pop(0)

            self._pc_packets.append(pkt)
            self._pc_total_bytes += pkt["len"]
            self._pc_rate_n += 1
            self._pc_rate_b += pkt["len"]

            self.after(0, lambda p=pkt: self._pc_on_packet(p))

    def _pc_on_packet(self, p):
        if self._pc_matches(p):
            idx = len(self._pc_tree.get_children())
            self._pc_insert(p, idx)
            if self._pc_auto_scroll:
                kids = self._pc_tree.get_children()
                if kids:
                    self._pc_tree.see(kids[-1])

    @staticmethod
    def _fmt(b):
        if b < 1024: return f"{b:.0f} B"
        if b < 1048576: return f"{b/1024:.1f} KB"
        return f"{b/1048576:.1f} MB"

    # ── Raw packet parser ────────────────────────────────────────────
    def _pc_parse(self, raw):
        """Parse raw packet — supports Ethernet frames (Linux AF_PACKET) and raw IP (Windows)."""
        if len(raw) < 20:
            return None
        try:
            # Detect Ethernet header (Linux AF_PACKET captures include it)
            eth_type = None
            ip_offset = 0
            if len(raw) >= 14:
                possible_ethertype = struct.unpack("!H", raw[12:14])[0]
                if possible_ethertype in (0x0800, 0x0806, 0x86DD):
                    eth_type = possible_ethertype
                    ip_offset = 14

            # ARP (only with Ethernet header)
            if eth_type == 0x0806:
                return self._pc_parse_arp(raw, ip_offset)

            # IPv6 — not yet supported, skip cleanly
            if eth_type == 0x86DD:
                return None

            # IPv4
            if len(raw) < ip_offset + 20:
                return None
            ihl = (raw[ip_offset] & 0x0F) * 4
            proto_num = raw[ip_offset + 9]
            src = socket.inet_ntoa(raw[ip_offset + 12:ip_offset + 16])
            dst = socket.inet_ntoa(raw[ip_offset + 16:ip_offset + 20])
            proto = self._PC_PROTO_NAMES.get(proto_num, str(proto_num))
            sport = dport = 0
            info = ""
            dns_name = ""
            payload = b""

            if proto_num == 6 and len(raw) > ip_offset + ihl + 13:  # TCP
                sport, dport = struct.unpack("!HH", raw[ip_offset + ihl:ip_offset + ihl + 4])
                flags_byte = raw[ip_offset + ihl + 13]
                flags = []
                if flags_byte & 0x02: flags.append("SYN")
                if flags_byte & 0x10: flags.append("ACK")
                if flags_byte & 0x01: flags.append("FIN")
                if flags_byte & 0x04: flags.append("RST")
                if flags_byte & 0x08: flags.append("PSH")
                if flags_byte & 0x20: flags.append("URG")
                payload_start = ip_offset + ihl + ((flags_byte >> 4) & 0x0F) * 4
                payload = raw[payload_start:payload_start + 64]
                port_name = self._PC_PORT_LABEL.get(dport, self._PC_PORT_LABEL.get(sport, ""))
                flag_str = " [" + ", ".join(flags) + "]" if flags else ""
                info = f"{port_name} {sport}\u2192{dport} ({len(raw)} bytes){flag_str}"
                if dport == 53 or sport == 53:
                    dns_name = self._pc_dns_name(raw[ip_offset + ihl:])
            elif proto_num == 17 and len(raw) > ip_offset + ihl + 3:  # UDP
                sport, dport = struct.unpack("!HH", raw[ip_offset + ihl:ip_offset + ihl + 4])
                payload = raw[ip_offset + ihl + 8:ip_offset + ihl + 72]
                port_name = self._PC_PORT_LABEL.get(dport, self._PC_PORT_LABEL.get(sport, ""))
                info = f"{port_name} {sport}\u2192{dport} ({len(raw)} bytes)"
                if dport == 53 or sport == 53:
                    dns_name = self._pc_dns_name(raw[ip_offset + ihl + 8:])
                    if dns_name:
                        info = f"DNS {sport}\u2192{dport}: {dns_name}"
            elif proto_num == 1:  # ICMP
                if len(raw) > ip_offset + ihl + 1:
                    icmp_type = raw[ip_offset + ihl]
                    icmp_code = raw[ip_offset + ihl + 1] if len(raw) > ip_offset + ihl + 2 else 0
                    type_names = {0: "Echo Reply", 8: "Echo Request", 3: "Destination Unreachable", 11: "Time Exceeded"}
                    info = f"ICMP {type_names.get(icmp_type, 'Type ' + str(icmp_type))} (code {icmp_code}) {src}\u2192{dst}"
            else:
                info = f"{proto} {src}\u2192{dst} ({len(raw)} bytes)"

            if not info:
                info = f"{proto} {src}\u2192{dst} ({len(raw)} bytes)"

            return {
                "time": time.strftime("%H:%M:%S"),
                "capture_ts": time.time(),
                "src": src, "dst": dst, "proto": proto, "len": len(raw),
                "sport": sport, "dport": dport,
                "dns_name": dns_name, "info": info,
                "raw": raw, "payload": payload,
                "ip_offset": ip_offset,
            }
        except Exception:
            return None

    @staticmethod
    def _pc_parse_arp(raw, offset=14):
        """Parse ARP packet with Ethernet header."""
        if len(raw) < offset + 28:
            return None
        try:
            op = struct.unpack("!H", raw[offset + 6:offset + 8])[0]
            plen = raw[offset + 5]
            if plen != 4:
                return None
            sender_ip = socket.inet_ntoa(raw[offset + 14:offset + 18])
            target_ip = socket.inet_ntoa(raw[offset + 24:offset + 28])
            src_mac = ":".join(f"{b:02x}" for b in raw[6:12])
            op_str = "Request" if op == 1 else "Reply" if op == 2 else f"Op{op}"
            if op == 1:
                info = f"Who has {target_ip}? Tell {sender_ip}"
            elif op == 2:
                info = f"{sender_ip} is at {src_mac}"
            else:
                info = f"ARP {op_str}: {sender_ip}\u2192{target_ip}"
            return {
                "time": time.strftime("%H:%M:%S"),
                "capture_ts": time.time(),
                "src": sender_ip, "dst": target_ip, "proto": "ARP",
                "len": len(raw), "info": info, "sport": 0, "dport": 0,
                "dns_name": "", "raw": raw, "payload": b"",
            }
        except Exception:
            return None

    def _pc_on_select(self, _evt=None):
        sel = self._pc_tree.selection()
        if not sel:
            return
        vals = self._pc_tree.item(sel[0], "values")
        pid = int(vals[0])
        pkt = next((p for p in self._pc_packets if p["id"] == pid), None)
        if not pkt:
            return

        em = self._PC_PROTO_EMOJI.get(pkt["proto"], "\u26aa")
        L = []
        L.append(f"{em}  Packet #{pkt['id']}")
        L.append("\u2500" * 32)
        L.append("")

        # ── WHERE ──
        L.append("\U0001f4cd WHERE IS IT GOING?")
        L.append(f"   From:  {pkt['src']}")
        L.append(f"   To:    {pkt['dst']}")
        L.append("")

        # ── PROTOCOL ──
        L.append("\U0001f4e6 WHAT PROTOCOL?")
        proto = pkt["proto"]
        if proto == "TCP":
            L.append("   Type:  TCP (\U0001f7e2 reliable, ordered)")
            svc_from = self._PC_PORT_LABEL.get(pkt["sport"], "")
            svc_to = self._PC_PORT_LABEL.get(pkt["dport"], "")
            L.append(f"   From port: {pkt['sport']}" + (f" ({svc_from})" if svc_from else ""))
            L.append(f"   To port:   {pkt['dport']}" + (f" ({svc_to})" if svc_to else ""))
            # TCP flags
            raw = pkt.get("raw", b"")
            ip_off = pkt.get("ip_offset", 0)
            ihl = (raw[ip_off] & 0x0F) * 4 if len(raw) >= ip_off + 20 else 0
            if len(raw) > ip_off + ihl + 13:
                flags = raw[ip_off + ihl + 13]
                fs = self._pc_tcp_flags(flags)
                if fs:
                    L.append(f"   Flags: {fs}")
                    L.append(f"   \U0001f4a1 {self._pc_flag_explain(fs)}")
        elif proto == "UDP":
            L.append("   Type:  UDP (\U0001f535 fast, lightweight)")
            L.append(f"   From port: {pkt['sport']}")
            svc_to = self._PC_PORT_LABEL.get(pkt["dport"], "")
            L.append(f"   To port:   {pkt['dport']}" + (f" ({svc_to})" if svc_to else ""))
        elif proto == "ICMP":
            L.append("   Type:  ICMP (\U0001f7e0 network diagnostic)")
        elif proto == "ARP":
            L.append("   Type:  ARP (\U0001f7e3 local discovery)")
        else:
            L.append(f"   Type:  {proto}")
        L.append("")

        # ── SIZE ──
        sz = pkt["len"]
        L.append(f"\U0001f4cf SIZE: {sz} bytes" + (f" ({self._fmt(sz)})" if sz > 1024 else ""))
        L.append("")

        # ── DNS ──
        if pkt.get("dns_name"):
            L.append(f"\U0001f50d DNS QUERY: {pkt['dns_name']}")
            L.append("   \U0001f4a1 Your computer wants to find the IP")
            L.append("      address of this website/service.")
            L.append("")

        # ── QUICK ACTIONS hint ──
        L.append("\U0001f4a1 QUICK ACTIONS (right-click any packet)")
        L.append("   \u2022 Copy IP to clipboard")
        L.append("   \u2022 Filter by this IP")
        L.append("   \u2022 Ping this host")
        L.append("   \u2022 Traceroute to destination")
        L.append("   \u2022 View connection stats")
        L.append("")

        # ── SUMMARY ──
        L.append("\U0001f4dd SUMMARY")
        L.append(f"   {pkt['info']}")
        L.append("")

        # ── HEX DUMP ──
        raw = pkt.get("raw", b"")
        if raw:
            L.append("\U0001f52c RAW DATA (hex)")
            L.append("\u2500" * 32)
            for i in range(0, min(128, len(raw)), 16):
                chunk = raw[i:i+16]
                hx = " ".join(f"{b:02X}" for b in chunk)
                asc = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
                L.append(f"  {i:04X}  {hx:<48s}  {asc}")

        self._pc_write("\n".join(L))

    # ══════════════════════════════════════════════════════════════════════
    #  RIGHT-CLICK CONTEXT MENU
    # ══════════════════════════════════════════════════════════════════════
    def _pc_ctx_menu(self, event):
        item = self._pc_tree.identify_row(event.y)
        if not item:
            return
        self._pc_tree.selection_set(item)
        vals = self._pc_tree.item(item, "values")
        if not vals or len(vals) < 3:
            return
        pid = int(vals[0])
        pkt = next((p for p in self._pc_packets if p["id"] == pid), None)
        if not pkt:
            return

        if self._pc_ctx_menu_w:
            self._pc_ctx_menu_w.destroy()

        from tkinter import Menu
        m = Menu(self, tearoff=0, bg="#161B22", fg="#E6EAEF",
                 activebackground="#1F2937", activeforeground="#E6EAEF",
                 font=("Segoe UI", 12))

        m.add_command(label=f"\U0001f4cb Copy Source IP: {pkt['src']}",
                       command=lambda: self._pc_copy(pkt["src"]))
        m.add_command(label=f"\U0001f4cb Copy Dest IP: {pkt['dst']}",
                       command=lambda: self._pc_copy(pkt["dst"]))
        m.add_separator()
        m.add_command(label=f"\U0001f4e1 Filter by Source: {pkt['src']}",
                       command=lambda: self._pc_filter_ip("src", pkt["src"]))
        m.add_command(label=f"\U0001f4e5 Filter by Dest: {pkt['dst']}",
                       command=lambda: self._pc_filter_ip("dst", pkt["dst"]))
        m.add_separator()
        m.add_command(label=f"\U0001f7e2 Show only TCP to {pkt['dst']}",
                       command=lambda: self._pc_combo_filter("TCP", pkt["dst"]))
        m.add_command(label=f"\U0001f535 Show only UDP to {pkt['dst']}",
                       command=lambda: self._pc_combo_filter("UDP", pkt["dst"]))
        if pkt.get("dport"):
            m.add_command(label=f"\U0001f50c Filter by port: {pkt['dport']}",
                           command=lambda: self._pc_filter_port(pkt["dport"]))
        m.add_separator()
        m.add_command(label=f"\U0001f3d3 Ping {pkt['src']}",
                       command=lambda: self._pc_ping(pkt["src"]))
        m.add_command(label=f"\U0001f5fa Traceroute to {pkt['dst']}",
                       command=lambda: self._pc_traceroute(pkt["dst"]))
        m.add_separator()
        m.add_command(label="\U0001f4ca Show connection stats for this IP",
                       command=lambda: self._pc_conn_stats(pkt))

        self._pc_ctx_menu_w = m
        try:
            m.tk_popup(event.x_root, event.y_root)
        finally:
            m.grab_release()

    def _pc_copy(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)

    def _pc_filter_ip(self, field, ip):
        tgt = self._pc_f_src if field == "src" else self._pc_f_dst
        tgt.delete(0, ctk.END)
        tgt.insert(0, ip)
        self._pc_apply_filters()

    def _pc_combo_filter(self, proto, ip):
        self._pc_set_proto(proto)
        self._pc_f_dst.delete(0, ctk.END)
        self._pc_f_dst.insert(0, ip)
        self._pc_apply_filters()

    def _pc_filter_port(self, port):
        self._pc_f_port.delete(0, ctk.END)
        self._pc_f_port.insert(0, str(port))
        self._pc_apply_filters()

    def _pc_ping(self, ip):
        import subprocess
        self._pc_write(f"\U0001f3d3 Pinging {ip}...\n")
        def go():
            try:
                r = subprocess.run(["ping", "-n", "4", ip],
                    capture_output=True, text=True, timeout=15)
                self.after(0, lambda: self._pc_write(
                    f"\U0001f3d3 PING {ip}\n\u2500"*32 + f"\n\n{r.stdout}\n"
                    + (f"\u26a0\ufe0f {r.stderr}" if r.stderr else "")))
            except Exception as e:
                self.after(0, lambda: self._pc_write(
                    f"\U0001f3d3 PING {ip}\n\u2500"*32 + f"\n\nError: {e}"))
        threading.Thread(target=go, daemon=True).start()

    def _pc_traceroute(self, ip):
        import subprocess
        self._pc_write(f"\U0001f5fa Tracerouting to {ip}...\n")
        def go():
            try:
                r = subprocess.run(["tracert", "-d", "-w", "2000", "-h", "15", ip],
                    capture_output=True, text=True, timeout=60)
                self.after(0, lambda: self._pc_write(
                    f"\U0001f5fa TRACEROUTE to {ip}\n\u2500"*32 + f"\n\n{r.stdout}\n"
                    + (f"\u26a0\ufe0f {r.stderr}" if r.stderr else "")))
            except Exception as e:
                self.after(0, lambda: self._pc_write(
                    f"\U0001f5fa TRACEROUTE to {ip}\n\u2500"*32 + f"\n\nError: {e}"))
        threading.Thread(target=go, daemon=True).start()

    def _pc_conn_stats(self, pkt):
        ip = pkt["src"]
        from_ip = [p for p in self._pc_packets if p["src"] == ip]
        to_ip = [p for p in self._pc_packets if p["dst"] == ip]
        b_from = sum(p["len"] for p in from_ip)
        b_to = sum(p["len"] for p in to_ip)

        proto_c = {}
        for p in from_ip + to_ip:
            proto_c[p["proto"]] = proto_c.get(p["proto"], 0) + 1
        port_c = {}
        for p in from_ip + to_ip:
            if p.get("dport"):
                port_c[p["dport"]] = port_c.get(p["dport"], 0) + 1
        top_ports = sorted(port_c.items(), key=lambda x: -x[1])[:8]

        L = [
            f"\U0001f4ca CONNECTION STATS: {ip}",
            "\u2500" * 32, "",
            f"\U0001f4e1 Sent TO this IP:      {len(from_ip)} packets  ({self._fmt(b_from)})",
            f"\U0001f4e5 Received FROM this IP: {len(to_ip)} packets  ({self._fmt(b_to)})",
            "", "\U0001f4e6 Protocol breakdown:",
        ]
        for pr, c in sorted(proto_c.items(), key=lambda x: -x[1]):
            L.append(f"   {pr}: {c}")
        if top_ports:
            L += ["", "\U0001f50c Top ports used:"]
            for port, c in top_ports:
                svc = self._PC_PORT_LABEL.get(port, "")
                L.append(f"   Port {port}" + (f" ({svc})" if svc else "") + f": {c} pkts")
        self._pc_write("\n".join(L))

    # ══════════════════════════════════════════════════════════════════════
    #  EXPORT — CSV and PCAP
    # ══════════════════════════════════════════════════════════════════════
    def _pc_export_csv(self):
        if not self._pc_packets:
            messagebox.showinfo("Export", "No packets to export.")
            return
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            title="Export as CSV")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("#,Time,Source,Destination,Protocol,Port,Length,Info\n")
                for p in self._pc_packets:
                    info = p["info"].replace('"', '""')
                    port = p.get("dport", "")
                    f.write(f'{p["id"]},{p["time"]},{p["src"]},{p["dst"]},'
                            f'{p["proto"]},{port},{p["len"]},"{info}"\n')
            messagebox.showinfo("Export", f"\u2705 Exported {len(self._pc_packets)} packets to:\n{path}")
        except Exception as e:
            messagebox.showerror("Export Error", str(e))

    def _pc_export_pcap(self):
        if not self._pc_packets:
            messagebox.showinfo("Export", "No packets to export.")
            return
        from tkinter import filedialog
        path = filedialog.asksaveasfilename(
            defaultextension=".pcap",
            filetypes=[("PCAP files", "*.pcap"), ("All files", "*.*")],
            title="Export as PCAP (Wireshark)")
        if not path:
            return
        try:
            with open(path, "wb") as f:
                # PCAP global header
                f.write(struct.pack("<IHHiIII",
                    0xA1B2C3D4, 2, 4, 0, 0, 65535, 1))
                for p in self._pc_packets:
                    raw = p.get("raw", b"")
                    if not raw:
                        continue
                    # Add Ethernet header only if raw starts at IP (Windows).
                    # Linux AF_PACKET packets already include the Ethernet header.
                    ip_off = p.get("ip_offset", 0)
                    if ip_off == 0:
                        frame = b'\x00'*6 + b'\x00'*6 + b'\x08\x00' + raw
                    else:
                        frame = raw
                    now = p.get("capture_ts", time.time())
                    ts_s = int(now)
                    ts_u = int((now - ts_s) * 1000000)
                    f.write(struct.pack("<IIII", ts_s, ts_u, len(frame), len(frame)))
                    f.write(frame)
            messagebox.showinfo("PCAP Export",
                f"\u2705 Exported {len(self._pc_packets)} packets to:\n{path}\n\n"
                "Open this file in Wireshark!")
        except Exception as e:
            messagebox.showerror("Export Error", str(e))


