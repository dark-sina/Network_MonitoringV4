"""app4.tabs.tab_ipscan — LAN IP / subnet scanner (request #4).

Concurrent discovery with a live progress bar: rows appear the moment a host
answers, hostnames stream in afterwards (reverse DNS never blocks the scan),
RTT is shown per host and the result can be exported to CSV.
"""
import csv
import socket

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QProgressBar,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4 import scanners
from app4.strings import tr


class IpScanWorker(QThread):
    row = Signal(dict)            # {"ip","hostname","rtt","online"}
    host = Signal(str, str)       # ip, hostname (late reverse-DNS update)
    progress = Signal(int, int)
    finished_scan = Signal(int)

    def __init__(self, cidr: str, parent=None):
        super().__init__(parent)
        self.cidr = cidr
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        found = 0
        try:
            for ev in scanners.subnet_scan(self.cidr,
                                           should_stop=lambda: self._stop):
                if self._stop:
                    break
                if "update" in ev:
                    up = ev["update"]
                    if up.get("hostname"):
                        self.host.emit(up["ip"], up["hostname"])
                    continue
                self.progress.emit(ev["done"], ev["total"])
                row = ev["row"]
                if row["online"]:
                    found += 1
                    rtt = "—" if row["rtt"] is None else f"{row['rtt']:.1f}"
                    self.row.emit({"ip": row["ip"], "hostname": row["hostname"],
                                   "rtt": rtt, "online": True})
        except ValueError as exc:
            self.row.emit({"ip": f"❌ {exc}", "hostname": "", "rtt": "",
                           "online": False})
        self.finished_scan.emit(found)


class IpScanTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: IpScanWorker | None = None
        self._rows: list[list[str]] = []
        self._row_by_ip: dict[str, int] = {}
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        cardw = QWidget()
        form = QHBoxLayout(cardw)
        self.range_input = QLineEdit()
        self.range_input.setPlaceholderText(t("ips_placeholder"))
        self.range_input.returnPressed.connect(self._start)
        go = QPushButton(t("ips_start"))
        go.setObjectName("Primary")
        go.clicked.connect(self._start)
        stop_btn = QPushButton(t("ips_stop"))
        stop_btn.setObjectName("Danger")
        stop_btn.clicked.connect(lambda: self._worker and self._worker.stop())
        export_btn = QPushButton("💾 CSV")
        export_btn.setToolTip(t("ips_export_tip"))
        export_btn.clicked.connect(self._export)
        form.addWidget(self.range_input, 1)
        form.addWidget(go)
        form.addWidget(stop_btn)
        form.addWidget(export_btn)
        lay.addWidget(cardw)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        lay.addWidget(self.progress)

        self.status = QLabel(t("ips_idle"))
        self.status.setObjectName("Muted")
        lay.addWidget(self.status)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [t("ips_ip"), t("ips_host"), t("ips_rtt")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(0, 140)
        lay.addWidget(self.table, 1)

    def _start(self):
        if self._worker and self._worker.isRunning():
            return
        t = lambda k: tr(self.main.lang, k)
        cidr = self.range_input.text().strip()
        if not cidr:
            cidr = self._guess_cidr()
            if not cidr:
                self.status.setText("❌ " + t("ips_bad_range"))
                return
            self.range_input.setText(cidr)
        if "/" not in cidr:
            # Allow "192.168.1.1-50" as a shorthand for a small range.
            if "-" in cidr:
                base, _, tail = cidr.rpartition(".")
                try:
                    a, b = tail.split("-", 1)
                    cidr = f"{base}.{int(a)}-{int(b)}"
                except ValueError:
                    cidr += "/24"
            else:
                cidr += "/24"
        self._rows.clear()
        self._row_by_ip.clear()
        self.table.setRowCount(0)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status.setText("⏳ …")
        self._worker = IpScanWorker(cidr)
        self._worker.row.connect(self._row)
        self._worker.host.connect(self._hostname)
        self._worker.progress.connect(self._progress)
        self._worker.finished_scan.connect(
            lambda n: self.status.setText(f"✅ {n} " + t("ips_found")))
        self._worker.start()

    def _guess_cidr(self) -> str:
        """Detect the local /24 from the active IPv4 address."""
        try:
            import psutil
            for _, addrs in psutil.net_if_addrs().items():
                for a in addrs:
                    if a.family == socket.AF_INET and a.address.startswith(
                            ("192.168.", "10.", "172.")):
                        return f"{a.address}/24"
        except Exception:
            pass
        return ""

    def _row(self, row: dict):
        vals = [row["ip"], row["hostname"] or "—", row["rtt"]]
        self._row_by_ip[row["ip"]] = len(self._rows)
        self._rows.append(vals)
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, val in enumerate(vals):
            self.table.setItem(r, c, QTableWidgetItem(str(val)))

    def _hostname(self, ip: str, name: str):
        idx = self._row_by_ip.get(ip)
        if idx is None or not name:
            return
        self._rows[idx][1] = name
        item = self.table.item(idx, 1)
        if item is not None:
            item.setText(name)

    def _progress(self, done, total):
        if total:
            self.progress.setValue(int(done * 100 / total))

    def _export(self):
        if not self._rows:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "CSV", "ipscan.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["ip", "hostname", "rtt_ms"])
                w.writerows(self._rows)
        except Exception:
            pass
