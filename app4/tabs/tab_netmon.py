"""app4.tabs.tab_netmon — "what is eating my internet" tab.

Live per-app network usage: which process is consuming bandwidth right
now (down/up KB/s), how many sockets it holds and on which NIC — with a
mini sparkline of total traffic so you can correlate "ping went up /
packet loss" with "some app started downloading".

The latency link is shown live: when total traffic crosses a threshold
(configurable), the status turns red with a warning that the line is
saturated — the likely cause of high ping/jitter/loss right now.
"""
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4 import netusage
from app4.strings import tr
from app4.ui_common import card, scroll_page


class _Sparkline(QWidget):
    """Tiny area chart of total down/up over the last N samples."""

    def __init__(self):
        super().__init__()
        self._down: list[float] = []
        self._up: list[float] = []
        self._max_pts = 90
        self.setMinimumHeight(70)

    def push(self, down: float, up: float):
        self._down.append(down)
        self._up.append(up)
        if len(self._down) > self._max_pts:
            self._down = self._down[-self._max_pts:]
            self._up = self._up[-self._max_pts:]
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        peak = max([1e-6] + self._down + self._up)
        for series, color in ((self._down, "#3B82F6"), (self._up, "#22C55E")):
            if len(series) < 2:
                continue
            poly = QPolygon()
            for i, v in enumerate(series):
                x = int(i / (len(series) - 1) * (w - 8)) + 4
                y = int(h - 6 - (v / peak) * (h - 14))
                poly.append(QPoint(x, y))
            pen = QPen(QColor(color), 2)
            p.setPen(pen)
            p.drawPolyline(poly)
        p.setPen(QPen(QColor("#8B949E")))
        p.drawText(8, 14, f"peak {peak / 1024:,.0f} KB/s")
        p.end()


def _fmt_rate(bps: float) -> str:
    v = float(bps)
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if v < 1024 or unit == "GB/s":
            return f"{v:,.0f} {unit}" if unit == "B/s" else f"{v:,.1f} {unit}"
        v /= 1024
    return f"{v:,.1f} GB/s"


def quality_for(total_bps: float, thr_bps: float) -> str:
    """Saturation level for the banner: "ok", "warn" or "bad".

    Pure on purpose — the thresholds live here so they can be tested without
    building a widget (tests/test_helpers.py).
    """
    if thr_bps <= 0:
        return "ok"
    if total_bps > thr_bps * 2:
        return "bad"
    if total_bps > thr_bps:
        return "warn"
    return "ok"


class NetMonTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._sampler = netusage.get_net_sampler(interval=1.0)
        self._build()

    # ── UI ───────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        # headline card: totals + sparkline + saturation warning
        top, tl = card(t("netmon_title"))
        self.totals = QLabel("—")
        self.totals.setObjectName("Metric")
        tl.addWidget(self.totals)
        self.quality = QLabel(t("netmon_quality_ok"))
        self.quality.setObjectName("Muted")
        self.quality.setWordWrap(True)
        tl.addWidget(self.quality)
        self.spark = _Sparkline()
        tl.addWidget(self.spark)
        row = QHBoxLayout()
        thr_lbl = QLabel(t("netmon_threshold"))
        self.thr = QSpinBox()
        self.thr.setRange(64, 1024 * 1024)         # KB/s (up to 1 GB/s)
        self.thr.setValue(2048)
        self.thr.setSuffix(" KB/s")
        self.thr.valueChanged.connect(lambda *_: None)
        row.addWidget(thr_lbl)
        row.addWidget(self.thr)
        row.addStretch(1)
        self.nic_lbl = QLabel("—")
        self.nic_lbl.setObjectName("Muted")
        row.addWidget(self.nic_lbl)
        tl.addLayout(row)
        v.addWidget(top)

        # per-app table
        table_card, tcl = card(t("netmon_apps"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels([
            t("netmon_app"), t("netmon_down"), t("netmon_up"),
            t("netmon_sum"), t("netmon_conns"), "NIC"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setWordWrap(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setStretchLastSection(False)
        self.table.verticalHeader().setDefaultSectionSize(30)
        self.table.setMinimumHeight(320)
        tcl.addWidget(self.table)
        hint = QLabel(t("netmon_hint"))
        hint.setObjectName("Muted")
        tcl.addWidget(hint)
        v.addWidget(table_card, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ── data ─────────────────────────────────────────────────────────────
    def _refresh(self):
        t = lambda k: tr(self.main.lang, k)
        tot = self._sampler.total_rates()
        down, up = tot.get("down_bps", 0.0), tot.get("up_bps", 0.0)
        self.totals.setText(
            f"⬇ {_fmt_rate(down)}   ⬆ {_fmt_rate(up)}")
        self.spark.push(down, up)

        level = quality_for(down + up, self.thr.value() * 1024)
        if level == "bad":
            self.quality.setStyleSheet("color:#F85149; font-weight:700;")
            self.quality.setText(t("netmon_quality_bad"))
        elif level == "warn":
            self.quality.setStyleSheet("color:#D29922; font-weight:700;")
            self.quality.setText(t("netmon_quality_warn"))
        else:
            self.quality.setStyleSheet("")
            self.quality.setText(t("netmon_quality_ok"))

        nics = self._sampler.nic_rates()
        if nics:
            busy = max(nics.items(), key=lambda kv: kv[1]["down_bps"] + kv[1]["up_bps"])
            self.nic_lbl.setText(
                f"🌐 {busy[0]}: ⬇ {_fmt_rate(busy[1]['down_bps'])}  ⬆ "
                f"{_fmt_rate(busy[1]['up_bps'])}")

        rows = self._sampler.snapshot()[:60]
        self.table.setRowCount(0)
        for r in rows:
            i = self.table.rowCount()
            self.table.insertRow(i)
            # "~" = equal-split fallback (no readable IO counters), so several
            # identical rates read as an estimate rather than a measurement.
            mark = "~" if r.get("estimated") else ""
            vals = [f"{r['name']}  (PID {r['pid']})",
                    mark + _fmt_rate(r["down_bps"]),
                    mark + _fmt_rate(r["up_bps"]),
                    mark + _fmt_rate(r["down_bps"] + r["up_bps"]),
                    str(r["conns"]), r.get("nic") or "—"]
            for c, val in enumerate(vals):
                it = QTableWidgetItem(str(val))
                if c in (1, 2, 3):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(i, c, it)
            # highlight the current top consumer
            if i == 0 and (r["down_bps"] + r["up_bps"]) > 0:
                for c in range(6):
                    self.table.item(i, c).setBackground(QColor("#2E1A1D"))
