"""app4.tabs.tab_dns — DNS toolkit: resolve, reverse lookup, benchmark."""
import socket

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QTableWidget, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget,
)

from app4.strings import tr

BENCH_SERVERS = [
    ("Shecan (ایران)", "178.22.122.100"),
    ("Electro (ایران)", "78.157.42.100"),
    ("Radar Game (ایران)", "10.202.10.202"),
    ("Cloudflare", "1.1.1.1"),
    ("Google", "8.8.8.8"),
    ("Quad9", "9.9.9.9"),
]


class DnsWorker(QThread):
    done = Signal(str, object)   # mode, payload
    failed = Signal(str)

    def __init__(self, mode: str, target: str, parent=None):
        super().__init__(parent)
        self.mode = mode
        self.target = target

    def run(self):
        try:
            if self.mode == "resolve":
                out = []
                try:
                    infos = socket.getaddrinfo(self.target, None)
                    seen = set()
                    for fam, _typ, _proto, _cn, sa in infos:
                        ip = sa[0]
                        if ip not in seen:
                            seen.add(ip)
                            famname = "IPv4" if fam == socket.AF_INET else "IPv6"
                            out.append((ip, famname))
                except socket.gaierror as exc:
                    self.failed.emit(str(exc))
                    return
                self.done.emit("resolve", out)
            elif self.mode == "reverse":
                try:
                    host, _alias, _ips = socket.gethostbyaddr(self.target)
                except Exception:
                    host = "—"
                self.done.emit("reverse", [(self.target, host)])
            elif self.mode == "bench":
                rows = []
                for name, ip in BENCH_SERVERS:
                    times = []
                    for _ in range(3):
                        try:
                            import time
                            t0 = time.perf_counter()
                            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                            s.settimeout(1.5)
                            # simple DNS query for example.com A record
                            q = bytes.fromhex("abcd01000001000000000000" +
                                              "076578616d706c6503636f6d0000010001")
                            s.sendto(q, (ip, 53))
                            s.recvfrom(512)
                            s.close()
                            times.append((time.perf_counter() - t0) * 1000)
                        except Exception:
                            times.append(None)
                    ok = [x for x in times if x is not None]
                    rows.append((name, ip,
                                 f"{min(ok):.0f}" if ok else "—"))
                self.done.emit("bench", rows)
        except Exception as exc:
            self.failed.emit(str(exc))


class DnsTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: DnsWorker | None = None
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        card = QWidget()
        form = QHBoxLayout(card)
        self.target = QLineEdit()
        self.target.setPlaceholderText(t("dns_placeholder"))
        self.action = QComboBox()
        self.action.addItems([t("dns_resolve"), t("dns_reverse"), t("dns_bench")])
        go = QPushButton(t("dns_run"))
        go.setObjectName("Primary")
        go.clicked.connect(self._run)
        form.addWidget(self.target, 1)
        form.addWidget(self.action)
        form.addWidget(go)
        lay.addWidget(card)

        self.table = QTableWidget(0, 2)
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)

        self.log = QTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(120)
        self.log.setPlaceholderText(t("dns_log"))
        lay.addWidget(self.log)

    def _run(self):
        t = lambda k: tr(self.main.lang, k)
        mode = ("resolve", "reverse", "bench")[self.action.currentIndex()]
        target = self.target.text().strip() or "example.com"
        if self._worker and self._worker.isRunning():
            return
        self._worker = DnsWorker(mode, target)
        self._worker.done.connect(self._done)
        self._worker.failed.connect(lambda e: self.log.append("❌ " + e))
        self._worker.start()

    def _done(self, mode, rows):
        t = lambda k: tr(self.main.lang, k)
        if mode == "bench":
            self.table.setColumnCount(3)
            self.table.setHorizontalHeaderLabels(
                [t("dns_server"), t("dns_ip"), t("dns_ms")])
        elif mode == "resolve":
            self.table.setColumnCount(2)
            self.table.setHorizontalHeaderLabels([t("dns_ip"), t("dns_family")])
        else:
            self.table.setColumnCount(2)
            self.table.setHorizontalHeaderLabels([t("dns_ip"), t("dns_host")])
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                self.table.setItem(r, c, QTableWidgetItem(str(val)))
        self.log.append(f"✅ {mode}: {len(rows)} " + t("dns_rows"))
