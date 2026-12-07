"""app4.tabs.tab_capture — packet capture tab (wraps v3's sniffer engine).

Same options as v3.4.5: start/stop raw-socket capture, protocol filter
buttons, search/src/dst/port/min-size filters, live stats and CSV/PCAP
export. Only the UI is new.
"""
import ctypes
import os
import socket
import sys
import time

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from app4.strings import tr

PROTOS = ["ALL", "TCP", "UDP", "ICMP", "DNS", "ARP"]
PROTO_MAP = {"TCP": "TCP", "UDP": "UDP", "ICMP": "ICMP", "DNS": "DNS",
             "ARP": "ARP"}


class CaptureWorker(QThread):
    """Runs the raw-IP capture engine and emits parsed rows."""
    row = Signal(list)          # [no, time, proto, src, sport, dst, dport, len, info]
    count = Signal(int)

    def __init__(self, parent=None, raw_sink: list | None = None):
        super().__init__(parent)
        self._stop = False
        # Raw frames are kept for a real PCAP export: (ts, bytes, linktype).
        # 50k packets ≈ 50 MB worst case — a bounded, still-useful capture.
        self._raw = raw_sink
        self.linktype = 101 if os.name == "nt" else 1   # RAW IP / Ethernet

    def stop(self):
        self._stop = True

    @staticmethod
    def _is_elevated() -> bool:
        """Windows: raw IP sockets require an elevated token.

        Delegates to app4.privilege so the whole app has ONE source of
        truth for elevation (cached per process).
        """
        try:
            from app4.privilege import is_admin
            return is_admin()
        except Exception:
            if sys.platform != "win32":
                return os.geteuid() == 0 if hasattr(os, "geteuid") else True
            try:
                return bool(ctypes.windll.shell32.IsUserAnAdmin())
            except Exception:
                return False

    @classmethod
    def _bind_host(cls) -> str:
        """The interface IP to capture on (raw sockets bind ONE host).

        WinError 10013 / WSAEACCES comes from binding 0.0.0.0 — Windows
        refuses promiscuous mode on the wildcard address. v3 binds the
        primary outbound IP and that is what works.
        """
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("1.1.1.1", 80))
            ip = s.getsockname()[0]
            s.close()
            if ip and not ip.startswith("127."):
                return ip
        except Exception:
            pass
        try:
            import psutil
            for addrs in psutil.net_if_addrs().values():
                for a in addrs:
                    if a.family == socket.AF_INET \
                            and not a.address.startswith("127.") \
                            and not a.address.startswith("169.254."):
                        return a.address
        except Exception:
            pass
        return "127.0.0.1"

    def run(self):
        sock = None
        try:
            from netmon._base import IS_WINDOWS
            if IS_WINDOWS:
                if not self._is_elevated():
                    self.row.emit(["", "", "ERR_ADMIN", "", "", "", "", "", ""])
                    return
                sock = socket.socket(socket.AF_INET, socket.SOCK_RAW,
                                     socket.IPPROTO_IP)
                sock.bind((self._bind_host(), 0))       # NOT 0.0.0.0 → 10013
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
                sock.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
            else:
                sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW,
                                     socket.ntohs(0x0003))
            sock.settimeout(0.5)
        except Exception as exc:
            msg = str(exc)
            if "10013" in msg:
                # WSAEACCES: Windows refused the raw socket. Either the
                # process is not elevated, or security software blocked it.
                self.row.emit(["", "", "ERR_ADMIN", "", "", "", "", "", ""])
            else:
                self.row.emit(["", "", f"ERR: {exc}", "", "", "", "", "", ""])
            return
        n = 0
        while not self._stop:
            try:
                data, _addr = sock.recvfrom(65535)
            except Exception:
                continue
            parsed = self._parse(data)
            if parsed:
                n += 1
                if self._raw is not None and len(self._raw) < 50000:
                    self._raw.append((time.time(), bytes(data), self.linktype))
                self.row.emit([n, time.strftime("%H:%M:%S")] + parsed)
                if n % 10 == 0:
                    self.count.emit(n)
        try:
            if sock is not None:
                try:
                    from netmon._base import IS_WINDOWS as _win
                    if _win:
                        sock.ioctl(socket.SIO_RCVALL, socket.RCVALL_OFF)
                except Exception:
                    pass
                sock.close()
        except Exception:
            pass

    _PORT_LABELS = {
        80: "HTTP", 443: "HTTPS", 53: "DNS", 22: "SSH", 21: "FTP",
        25: "SMTP", 587: "SMTP", 110: "POP3", 143: "IMAP",
        3389: "RDP", 445: "SMB", 139: "NetBIOS", 137: "NetBIOS-NS",
        1900: "SSDP", 5353: "mDNS", 5355: "LLMNR", 123: "NTP",
        8080: "HTTP-alt", 8000: "HTTP-alt", 3306: "MySQL",
        5432: "Postgres", 6379: "Redis", 3478: "STUN", 3074: "Xbox",
        27015: "Game", 9100: "Printer",
    }
    _PROTO_NAMES = {1: "ICMP", 2: "IGMP", 6: "TCP", 17: "UDP", 47: "GRE",
                    50: "ESP", 89: "OSPF", 132: "SCTP"}

    @classmethod
    def _parse(cls, data: bytes):
        """Parse capture bytes — auto-detects Ethernet frame (Linux
        AF_PACKET) vs bare-IP datagram (Windows SIO_RCVALL).

        The previous parser assumed an Ethernet header unconditionally;
        Windows delivers raw IP datagrams WITHOUT the 14-byte Ethernet
        header, so data[12:14] was actually the first two bytes of the
        source IP (e.g. 10.x -> 0x0A0A != 0x0800) and EVERY packet was
        silently dropped — the table stayed empty while the status said
        "capturing". Same detection strategy as the v3 sniffer.
        """
        if len(data) < 20:
            return None
        ip_off = 0
        eth = int.from_bytes(data[12:14], "big") if len(data) >= 14 else None
        if eth in (0x0800, 0x0806, 0x86DD):
            ip_off = 14                       # real Ethernet frame
            if eth == 0x0806 and len(data) >= 42:
                return ["ARP", "", _mac(data[6:12]), "", _mac(data[0:6]),
                        len(data), "ARP packet"]
            if eth == 0x86DD:
                return None                   # IPv6 not shown (like v3)
        elif data[0] >> 4 != 4:
            return None                       # neither Ethernet nor IPv4
        if len(data) < ip_off + 20:
            return None
        ihl = (data[ip_off] & 0x0F) * 4
        if ihl < 20 or len(data) < ip_off + ihl:
            return None
        proto_num = data[ip_off + 9]
        src = socket.inet_ntoa(data[ip_off + 12:ip_off + 16])
        dst = socket.inet_ntoa(data[ip_off + 16:ip_off + 20])
        pname = cls._PROTO_NAMES.get(proto_num, f"Proto-{proto_num}")
        sport = dport = ""
        info = ""
        l4 = ip_off + ihl
        if proto_num == 6 and len(data) >= l4 + 14:       # TCP
            sport = int.from_bytes(data[l4:l4 + 2], "big")
            dport = int.from_bytes(data[l4 + 2:l4 + 4], "big")
            fl_b = data[l4 + 13]
            fl = "".join(c for c, bit in
                         (("F", 1), ("S", 2), ("R", 4), ("P", 8),
                          ("A", 16), ("U", 32)) if fl_b & bit)
            lbl = cls._PORT_LABELS.get(dport) or cls._PORT_LABELS.get(sport, "")
            info = (f"{lbl + ' ' if lbl else ''}{sport} -> {dport} "
                    f"({len(data)} B)" + (f" [{fl}]" if fl else ""))
        elif proto_num == 17 and len(data) >= l4 + 8:     # UDP
            sport = int.from_bytes(data[l4:l4 + 2], "big")
            dport = int.from_bytes(data[l4 + 2:l4 + 4], "big")
            if 53 in (sport, dport):
                pname = "DNS"
            lbl = cls._PORT_LABELS.get(dport) or cls._PORT_LABELS.get(sport, "")
            info = f"{lbl + ' ' if lbl else ''}{sport} -> {dport} ({len(data)} B)"
        elif proto_num == 1 and len(data) > l4 + 1:       # ICMP
            itype = data[l4]
            code = data[l4 + 1] if len(data) > l4 + 2 else 0
            tnames = {0: "Echo Reply", 8: "Echo Request",
                      3: "Dest Unreachable", 11: "Time Exceeded"}
            info = f"{tnames.get(itype, 'Type ' + str(itype))} code {code}"
        else:
            info = f"{src} -> {dst} ({len(data)} B)"
        return [pname, src, sport, dst, dport, len(data), info]


def _mac(b: bytes) -> str:
    return ":".join(f"{x:02x}" for x in b)


class CaptureTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: CaptureWorker | None = None
        self._all_rows: list[list] = []
        self._raw_packets: list = []
        self._proto = "ALL"
        self._auto_scroll = True
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        # control row
        ctrl = QWidget(objectName="Card")
        cl = QHBoxLayout(ctrl)
        self.start_btn = QPushButton("▶ " + t("cap_start"))
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(self._toggle)
        clear = QPushButton("🗑 " + t("cap_clear"))
        clear.clicked.connect(self._clear)
        csv_btn = QPushButton("CSV 📤")
        csv_btn.clicked.connect(self._export_csv)
        pcap_btn = QPushButton("PCAP 💾")
        pcap_btn.clicked.connect(self._export_pcap)
        self.status = QLabel(t("cap_stopped"))
        self.status.setObjectName("Muted")
        # Live admin state shown right in the control row — the user can
        # see WHY capture is (not) allowed before pressing Start.
        try:
            from app4.privilege import is_admin
            self._admin = is_admin()
        except Exception:
            self._admin = CaptureWorker._is_elevated()
        self.admin_lbl = QLabel(t("cap_admin_ok") if self._admin
                                else t("cap_need_admin"))
        self.admin_lbl.setObjectName("Muted")
        self.admin_lbl.setWordWrap(True)
        self.restart_admin_btn = QPushButton("🛡 " + t("cap_restart_admin"))
        self.restart_admin_btn.clicked.connect(self._restart_as_admin)
        self.restart_admin_btn.setVisible(not self._admin)
        for w in (self.start_btn, clear, csv_btn, pcap_btn, self.status,
                  self.admin_lbl, self.restart_admin_btn):
            cl.addWidget(w)
        cl.addStretch(1)
        lay.addWidget(ctrl)

        # filters row
        filters = QWidget(objectName="Card")
        fl = QHBoxLayout(filters)
        self.proto_btns: dict[str, QPushButton] = {}
        for p in PROTOS:
            b = QPushButton(p)
            b.setCheckable(True)
            b.setChecked(p == "ALL")
            b.clicked.connect(lambda _=False, lbl=p: self._set_proto(lbl))
            fl.addWidget(b)
            self.proto_btns[p] = b
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("cap_search"))
        self.search.textChanged.connect(self._apply_filters)
        self.f_src = QLineEdit()
        self.f_src.setPlaceholderText(t("cap_src"))
        self.f_dst = QLineEdit()
        self.f_dst.setPlaceholderText(t("cap_dst"))
        self.f_port = QLineEdit()
        self.f_port.setPlaceholderText(t("cap_port"))
        for w in (self.search, self.f_src, self.f_dst, self.f_port):
            w.textChanged.connect(self._apply_filters)
            fl.addWidget(w)
        lay.addWidget(filters)

        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(
            ["#", t("cap_time"), t("cap_proto"), t("cap_src"), "Port",
             t("cap_dst"), "Port", t("cap_len"), t("cap_info")])
        self.table.verticalHeader().setVisible(False)
        self.table.setColumnWidth(0, 50)
        self.table.setColumnWidth(1, 70)
        self.table.setColumnWidth(4, 60)
        self.table.setColumnWidth(6, 60)
        self.table.setColumnWidth(7, 60)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)

    # ── capture control ───────────────────────────────────────────────────
    def _restart_as_admin(self):
        """UAC-relaunch the whole app so capture can open its raw socket."""
        t = lambda k: tr(self.main.lang, k)
        from PySide6.QtWidgets import QMessageBox
        from app4 import privilege
        if privilege.relaunch_elevated():
            QApplication.quit()          # graceful: stops engine threads
        else:
            QMessageBox.warning(self, t("app_title"), t("admin_elevate_failed"))

    def _toggle(self):
        t = lambda k: tr(self.main.lang, k)
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(1500)
            self._worker = None
            self.start_btn.setText("▶ " + t("cap_start"))
            self.status.setText(t("cap_stopped"))
            return
        self._worker = CaptureWorker(raw_sink=self._raw_packets)
        self._worker.row.connect(self._on_row)
        self.start_btn.setText("⏹ " + t("cap_stop"))
        self.status.setText(t("cap_running"))
        self._worker.start()

    def _on_row(self, row):
        t = lambda k: tr(self.main.lang, k)
        if row[2].startswith("ERR_ADMIN"):
            # Status bar only — a modal here would block headless/CI runs
            # and nag the user on every retry.
            self.status.setText("❌ " + t("cap_need_admin"))
            self.start_btn.setText("▶ " + t("cap_start"))
            return
        if row[2].startswith("ERR"):
            self.status.setText("❌ " + row[2])
            return
        self._all_rows.append(row)
        if self._matches(row):
            r = self.table.rowCount()
            self.table.insertRow(r)
            for c, val in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(str(val)))
        if len(self._all_rows) % 25 == 0:
            self.status.setText(f"🔴 {len(self._all_rows)} " +
                                tr(self.main.lang, "cap_packets"))
        # keep the table viewport at the newest traffic like a live sniffer
        if self._auto_scroll and not self.table.isSortingEnabled():
            self.table.scrollToBottom()

    # ── filters (same semantics as v3) ───────────────────────────────────
    def _set_proto(self, lbl: str):
        self._proto = lbl
        for key, b in self.proto_btns.items():
            b.setChecked(key == lbl)
        self._apply_filters()

    def _matches(self, row) -> bool:
        _no, _ts, proto, src, sport, dst, dport, _ln, info = row
        if self._proto != "ALL":
            if self._proto == "DNS" and proto != "DNS":
                return False
            if self._proto != "DNS" and proto != self._proto:
                return False
        q = self.search.text().lower()
        if q and q not in " ".join(str(x) for x in row).lower():
            return False
        if self.f_src.text() and self.f_src.text() not in str(src):
            return False
        if self.f_dst.text() and self.f_dst.text() not in str(dst):
            return False
        if self.f_port.text():
            p = self.f_port.text()
            if p not in (str(sport), str(dport)):
                return False
        return True

    def _apply_filters(self):
        self.table.setRowCount(0)
        for row in self._all_rows:
            if self._matches(row):
                r = self.table.rowCount()
                self.table.insertRow(r)
                for c, val in enumerate(row):
                    self.table.setItem(r, c, QTableWidgetItem(str(val)))

    def _clear(self):
        self._all_rows.clear()
        self._raw_packets.clear()
        self.table.setRowCount(0)

    # ── exports ───────────────────────────────────────────────────────────
    def _export_csv(self):
        t = lambda k: tr(self.main.lang, k)
        if not self._all_rows:
            QMessageBox.information(self, t("app_title"), t("cap_empty"))
            return
        path, _ = QFileDialog.getSaveFileName(self, "CSV", "capture.csv",
                                              "CSV (*.csv)")
        if not path:
            return
        import csv as _csv
        with open(path, "w", newline="", encoding="utf-8") as fh:
            w = _csv.writer(fh)
            w.writerow(["no", "time", "proto", "src", "sport", "dst",
                        "dport", "len", "info"])
            w.writerows(self._all_rows)
        self.status.setText("✅ " + path)

    def _export_pcap(self):
        """Write a real libpcap file from the raw frames the sniffer kept."""
        t = lambda k: tr(self.main.lang, k)
        if not self._raw_packets:
            QMessageBox.information(
                self, t("app_title"),
                t("cap_empty") if not self._all_rows else t("cap_need_admin"))
            return
        path, _ = QFileDialog.getSaveFileName(self, "PCAP", "capture.pcap",
                                              "PCAP (*.pcap)")
        if not path:
            return
        try:
            self._write_pcap(path, self._raw_packets)
        except Exception as exc:
            QMessageBox.warning(self, t("app_title"), str(exc))
            return
        self.status.setText(f"✅ {path}  ({len(self._raw_packets)} " +
                            tr(self.main.lang, "cap_packets") + ")")

    @staticmethod
    def _write_pcap(path: str, packets: list):
        """PCAP global header + one record per frame.

        Windows RCVALL hands us bare IP datagrams (LINKTYPE_RAW = 101),
        Linux AF_PACKET hands us Ethernet frames (LINKTYPE_ETHERNET = 1) —
        the header must say which, or Wireshark parses every packet wrong.
        """
        import struct
        linktype = packets[0][2] if len(packets[0]) > 2 else 101
        with open(path, "wb") as fh:
            fh.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0,
                                 65535, linktype))
            for item in packets:
                ts, data = item[0], item[1]
                sec = int(ts)
                usec = int((ts - sec) * 1_000_000)
                fh.write(struct.pack("<IIII", sec, usec, len(data),
                                     len(data)))
                fh.write(data)
