"""app4.tabs.tab_portscan — deep port scanner (request #4).

Custom ranges + well-known port groups (1-1024 / top gaming / enterprise),
service identification, banner grabbing, timeout config, progress bar and
CSV export. Open ports appear immediately; banners fill in as they arrive.
"""
import csv

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QProgressBar, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from app4 import scanners
from app4.strings import tr


class PortScanWorker(QThread):
    row = Signal(dict)            # {"port","service","banner"}
    banner = Signal(int, str, str)   # port, service, banner
    progress = Signal(int, int)
    finished_scan = Signal(int)

    def __init__(self, host: str, ports: list[int], timeout: float,
                 grab: bool, parent=None):
        super().__init__(parent)
        self.host = host
        self.ports = ports
        self.timeout = timeout
        self.grab = grab
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        found = 0
        try:
            for ev in scanners.deep_port_scan(
                    self.host, self.ports, timeout=self.timeout,
                    grab=self.grab, should_stop=lambda: self._stop):
                if self._stop:
                    break
                if "update" in ev:
                    up = ev["update"]
                    self.banner.emit(up["port"], up["service"],
                                     up.get("banner", ""))
                    continue
                self.progress.emit(ev["done"], ev["total"])
                if ev["open"]:
                    found += 1
                    self.row.emit({"port": ev["port"], "service": ev["service"],
                                   "banner": ev["banner"]})
        except Exception:
            pass
        self.finished_scan.emit(found)


class PortScanTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: PortScanWorker | None = None
        self._rows: list[list[str]] = []
        self._row_by_port: dict[int, int] = {}
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        cardw = QWidget()
        form = QHBoxLayout(cardw)
        self.host = QLineEdit()
        self.host.setPlaceholderText(t("ps_host"))
        self.ports = QLineEdit()
        self.ports.setPlaceholderText(t("ps_ports"))
        self.group_box = QComboBox()
        self.group_box.addItem(t("ps_group_custom"), "custom")
        self.group_box.addItem(t("ps_group_wk") + " (1-1024)", "wk")
        self.group_box.addItem(t("ps_group_gaming"), "gaming")
        self.group_box.addItem(t("ps_group_ent"), "ent")
        self.group_box.setToolTip(t("ps_group_tip"))
        self.timeout_in = QLineEdit("0.6")
        self.timeout_in.setFixedWidth(60)
        self.timeout_in.setToolTip(t("ps_timeout_tip"))
        go = QPushButton(t("ps_start"))
        go.setObjectName("Primary")
        go.clicked.connect(self._start)
        stop_btn = QPushButton(t("ips_stop"))
        stop_btn.setObjectName("Danger")
        stop_btn.clicked.connect(lambda: self._worker and self._worker.stop())
        export_btn = QPushButton("💾 CSV")
        export_btn.clicked.connect(self._export)
        form.addWidget(self.host, 2)
        form.addWidget(self.ports, 2)
        form.addWidget(self.group_box, 2)
        form.addWidget(self.timeout_in)
        form.addWidget(go)
        form.addWidget(stop_btn)
        form.addWidget(export_btn)
        lay.addWidget(cardw)

        self.progress = QProgressBar()
        self.progress.setRange(0, 1)
        lay.addWidget(self.progress)

        self.status = QLabel(t("ips_idle"))
        self.status.setObjectName("Muted")
        lay.addWidget(self.status)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(
            [t("ps_port"), t("ps_service"), t("ps_banner")])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        lay.addWidget(self.table, 1)

    def _start(self):
        if self._worker and self._worker.isRunning():
            return
        t = lambda k: tr(self.main.lang, k)
        host = self.host.text().strip()
        if not host:
            return
        mode = self.group_box.currentData() or "custom"
        if mode == "wk":
            ports = scanners.GROUP_WELL_KNOWN
        elif mode == "gaming":
            ports = scanners.GROUP_TOP_GAMING
        elif mode == "ent":
            ports = scanners.GROUP_ENTERPRISE
        else:
            ports = scanners.parse_ports(self.ports.text().strip() or "20-1024")
        if not ports:
            self.status.setText("❌ " + t("ps_bad_ports"))
            return
        try:
            timeout = max(0.1, min(5.0, float(self.timeout_in.text() or 0.6)))
        except ValueError:
            timeout = 0.6
        self._rows.clear()
        self._row_by_port.clear()
        self.table.setRowCount(0)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.status.setText("⏳ …")
        self._worker = PortScanWorker(host, ports, timeout, grab=True)
        self._worker.row.connect(self._row)
        self._worker.banner.connect(self._banner)
        self._worker.progress.connect(self._progress)
        self._worker.finished_scan.connect(
            lambda n: self.status.setText(f"✅ {n} open"))
        self._worker.start()

    def _row(self, row: dict):
        port = int(row["port"])
        self._row_by_port[port] = len(self._rows)
        self._rows.append([str(port), row["service"], "…"])
        r = self.table.rowCount()
        self.table.insertRow(r)
        for c, val in enumerate(self._rows[-1]):
            self.table.setItem(r, c, QTableWidgetItem(str(val)))

    def _banner(self, port: int, service: str, banner: str):
        idx = self._row_by_port.get(int(port))
        if idx is None:
            return
        self._rows[idx][2] = banner or "—"
        if service:
            self._rows[idx][1] = service
        for c, val in ((1, self._rows[idx][1]), (2, self._rows[idx][2])):
            item = self.table.item(idx, c)
            if item is not None:
                item.setText(str(val))

    def _progress(self, done, total):
        if total:
            self.progress.setValue(int(done * 100 / total))

    def _export(self):
        if not self._rows:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "CSV", "portscan.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["port", "service", "banner"])
                w.writerows(self._rows)
        except Exception:
            pass
