"""app4.tabs.tab_ping — ping monitor, fully rebuilt (request #1).

* Never auto-pings 127.0.0.1 — the default suggestion is the detected
  gateway, falling back to the default DNS, falling back to 1.1.1.1.
* Custom targets persist in settings["ping_hosts"] (restored on launch,
  only those the user explicitly added).
* Continuous per-host metrics: last/avg/min/max + jitter (mean |Δ|) and
  packet-loss %.
* Smooth responsive chart: fixed-window painter with x-interpolation so
  resizing never distorts the series.
"""
import socket
import time

from PySide6.QtCore import QMutex, QThread, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from app4 import settings as settings_mod
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page

try:
    from netmon.icmp import precise_ping
except Exception:
    def precise_ping(host, timeout=1.0):
        return None

MAX_POINTS = 90


def suggest_target() -> str:
    """Intelligent default target: gateway → system DNS → 1.1.1.1."""
    # 1) default gateway from the routing table
    try:
        import subprocess
        CREATE = 0x08000000
        res = subprocess.run(["route", "print", "0.0.0.0"], capture_output=True,
                             text=True, timeout=6, creationflags=CREATE)
        import re
        m = re.search(r"0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)",
                      res.stdout or "")
        if m:
            return m.group(1)
    except Exception:
        pass
    # 2) system DNS via netsh
    try:
        import subprocess
        res = subprocess.run(["netsh", "interface", "ip", "show", "dns"],
                             capture_output=True, text=True, timeout=6,
                             creationflags=0x08000000)
        for line in (res.stdout or "").splitlines():
            if line.strip() and line.count(".") == 3:
                cand = line.strip().split()[-1]
                if cand.count(".") == 3 and not cand.startswith("127."):
                    return cand
    except Exception:
        pass
    return "1.1.1.1"


class PingWorker:
    """One host sampled on the shared UI timer — cheap, thread-free."""

    def __init__(self, host: str):
        self.host = host
        self.last = None
        self.n = 0
        self.fails = 0
        self.sum = 0.0
        self.min = None
        self.max = None
        self.jitter = 0.0
        self._prev_ms = None
        self.series: list[float | None] = []

    def sample(self):
        ms = precise_ping(self.host, timeout=1.0)
        if ms is None:
            self.fails += 1
            self.last = None
            self.series.append(None)
        else:
            self.last = ms
            self.n += 1
            self.sum += ms
            self.min = ms if self.min is None else min(self.min, ms)
            self.max = ms if self.max is None else max(self.max, ms)
            if self._prev_ms is not None:
                d = abs(ms - self._prev_ms)
                self.jitter = (self.jitter * (self.n - 1) + d) / self.n
            self._prev_ms = ms
            self.series.append(ms)
        if len(self.series) > MAX_POINTS:
            self.series.pop(0)
        return ms


class _Sampler(QThread):
    """Pings every host off the GUI thread.

    ``precise_ping`` blocks for its whole timeout on an unreachable host
    (measured ~1.7 s), and it used to run inside a 1 s UI timer — the window
    froze on every tick while any host was down.
    """

    tick = Signal()

    def __init__(self, tab: "PingTab", parent=None):
        super().__init__(parent)
        self.tab = tab
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        while not self._stop:
            started = time.monotonic()
            for w in self.tab.snapshot_workers():
                if self._stop:
                    break
                try:
                    w.sample()
                except Exception:
                    pass
            if not self._stop:
                self.tick.emit()
            remaining = 1.0 - (time.monotonic() - started)
            while remaining > 0 and not self._stop:
                step = min(0.1, remaining)
                self.msleep(int(step * 1000))
                remaining -= step


class PingTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._workers: dict[str, PingWorker] = {}
        self._lock = QMutex()
        self._sampler: _Sampler | None = None
        self._build()
        self._restore_hosts()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        add_card, al = row_card()
        self.host_input = QLineEdit()
        self.host_input.setPlaceholderText(
            t("pm_placeholder") + f"  (⏎ = {t('add')})")
        self.host_input.returnPressed.connect(self._add_host)
        suggest = QPushButton("🎯 " + t("pm_suggest"))
        suggest.setToolTip(t("pm_suggest_tip"))
        suggest.clicked.connect(self._use_suggestion)
        add = QPushButton(t("add"))
        add.setObjectName("Primary")
        add.clicked.connect(self._add_host)
        rm = QPushButton(t("pm_remove_selected"))
        rm.setObjectName("Danger")
        rm.clicked.connect(self._remove_selected)
        al.addWidget(self.host_input, 1)
        al.addWidget(suggest)
        al.addWidget(add)
        al.addWidget(rm)
        v.addWidget(add_card)

        chart_card, chart_lay = card(t("pm_chart"))
        self._chart = _LatencyChart(self)
        chart_lay.addWidget(self._chart)
        v.addWidget(chart_card, 2)

        stats_card, sl = card(t("pm_stats"))
        self.table = make_table(
            [t("pm_host"), t("pm_last"), t("pm_avg"), t("pm_min"),
             t("pm_max"), t("pm_jitter"), t("pm_loss")],
            stretch_cols=(0,))
        sl.addWidget(self.table)
        v.addWidget(stats_card, 3)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── hosts ─────────────────────────────────────────────────────────────
    def _restore_hosts(self):
        """Only user-saved hosts — never 127.0.0.1 by default."""
        for host in self.main.settings.get("ping_hosts", []):
            if host and host not in ("127.0.0.1", "localhost", "::1"):
                self._start_worker(host)
        if self._workers:
            self._ensure_sampler()

    def _use_suggestion(self):
        self.host_input.setText(suggest_target())
        self.host_input.setFocus()

    def _start_worker(self, host: str):
        self._lock.lock()
        try:
            self._workers[host] = PingWorker(host)
        finally:
            self._lock.unlock()
        self._sync_rows()

    def _add_host(self):
        t = lambda k: tr(self.main.lang, k)
        host = self.host_input.text().strip()
        if not host or host in self._workers:
            return
        if host.startswith("127.") or host in ("localhost", "::1"):
            QMessageBox.information(self, t("app_title"), t("pm_no_loopback"))
            return
        self._start_worker(host)
        hosts = self.main.settings.setdefault("ping_hosts", [])
        if host not in hosts:
            hosts.append(host)
            settings_mod.save_settings(self.main.settings)
        self.host_input.clear()
        self._ensure_sampler()

    def _remove_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        host = self.table.item(row, 0).text()
        self._lock.lock()
        try:
            self._workers.pop(host, None)
        finally:
            self._lock.unlock()
        self._series_pop(host)
        hosts = self.main.settings.setdefault("ping_hosts", [])
        if host in hosts:
            hosts.remove(host)
            settings_mod.save_settings(self.main.settings)
        self._sync_rows()
        self._stop_sampler_if_idle()

    def _series_pop(self, host: str):
        if hasattr(self, "_series"):
            self._series.pop(host, None)

    # ── sampling thread / table ───────────────────────────────────────────
    def snapshot_workers(self) -> list[PingWorker]:
        """Copy of the host workers, safe to walk from the sampler thread."""
        self._lock.lock()
        try:
            return list(self._workers.values())
        finally:
            self._lock.unlock()

    def _ensure_sampler(self):
        if self._sampler is not None and self._sampler.isRunning():
            return
        self._sampler = _Sampler(self)
        self._sampler.tick.connect(self._on_sample)
        self._sampler.start()

    def _stop_sampler_if_idle(self):
        if not self._workers:
            self._stop_sampler()

    def _stop_sampler(self):
        if self._sampler is None:
            return
        self._sampler.stop()
        self._sampler.wait(3000)
        self._sampler = None

    def _on_sample(self):
        self._chart.update()
        self._refresh_table()

    def _sync_rows(self):
        self.table.setRowCount(len(self._workers))
        for r, h in enumerate(self._workers):
            from PySide6.QtWidgets import QTableWidgetItem
            self.table.setItem(r, 0, QTableWidgetItem(h))
            for c in range(1, 7):
                self.table.setItem(r, c, QTableWidgetItem("—"))

    def _refresh_table(self):
        t = lambda k: tr(self.main.lang, k)
        for r, (host, w) in enumerate(self._workers.items()):
            def fmt(v):
                return "—" if v is None else f"{v:.1f}"
            sent = w.n + w.fails
            loss = (100.0 * w.fails / sent) if sent else 0.0
            vals = [
                "✖ " + t("pm_timeout") if w.last is None and w.fails and not w.n
                else fmt(w.last),
                fmt(w.sum / w.n if w.n else None),
                fmt(w.min), fmt(w.max), fmt(w.jitter), f"{loss:.0f}%",
            ]
            for c, val in enumerate(vals, start=1):
                it = self.table.item(r, c)
                if it is not None:
                    it.setText(val)

    def closeEvent(self, event):
        self._stop_sampler()


class _LatencyChart(QWidget):
    """Smooth, resize-proof latency chart for all hosts."""

    def __init__(self, tab: "PingTab"):
        super().__init__()
        self.tab = tab
        self.setMinimumHeight(180)
        self._colors = ["#0891B2", "#E84C89", "#2EA043", "#D97706", "#A855F7",
                        "#3B82F6", "#EF4444", "#14B8A6"]

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        pad = 26
        axis = QColor("#30363D")
        textc = QColor("#8B949E")

        p.setPen(textc)
        p.drawLine(pad, h - pad, w - 4, h - pad)
        p.drawLine(pad, 4, pad, h - pad)
        p.setPen(axis)
        for frac in (0.25, 0.5, 0.75):
            y = pad + (h - 2 * pad) * frac
            p.drawLine(pad, int(y), w - 4, int(y))

        max_ms = 10.0
        for w8 in self.tab._workers.values():
            vals = [v for v in w8.series if v is not None]
            if vals:
                max_ms = max(max_ms, max(vals) * 1.15)

        p.setPen(textc)
        p.drawText(2, pad + 8, f"{max_ms:.0f}")
        p.drawText(2, h - pad - 2, "0")

        step = (w - pad - 8) / (MAX_POINTS - 1)
        for i, (host, w8) in enumerate(self.tab._workers.items()):
            color = QColor(self._colors[i % len(self._colors)])
            pen = QPen(color)
            pen.setWidth(2)
            p.setPen(pen)
            prev = None
            for j, ms in enumerate(w8.series):
                if ms is None:
                    prev = None
                    continue
                x = int(pad + j * step)
                y = int(h - pad - (ms / max_ms) * (h - 2 * pad))
                if prev:
                    p.drawLine(prev[0], prev[1], x, y)
                prev = (x, y)
            p.setBrush(color)
            p.drawEllipse(4, 6 + i * 16, 8, 8)
            p.drawText(16, 15 + i * 16, host)
        p.end()
