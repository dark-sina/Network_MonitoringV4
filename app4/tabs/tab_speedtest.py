"""app4.tabs.tab_speedtest — modern multi-threaded speedtest (request #4).

* Download: 6 parallel HTTP range-request chunks (urllib).
* Upload: parallel Cloudflare POST workers.
* Metrics: peak / sustained bandwidth, unloaded vs loaded latency
  (bufferbloat ms + A+/A/B/C/D/F grade), jitter from ICMP samples.
* Gauge panel with live counters; engine runs fully inside a QThread.
"""
import threading
import time
import urllib.request

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from app4.strings import tr
from app4.ui_common import card
from PySide6.QtWidgets import QScrollArea


def _scroll(inner: QWidget) -> QWidget:
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setWidget(inner)
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(sc)
    return page

try:
    from netmon.data_tables import SPEED_SERVERS
except Exception:  # legacy engine missing — keep a sane fallback
    SPEED_SERVERS = {
        "Auto (Cloudflare Edge)": {
            "ping_host": "1.1.1.1",
            "dl_url": "https://speed.cloudflare.com/__down?bytes=100000000",
        },
    }

UP_URL = "https://speed.cloudflare.com/__up"
DL_CHUNK = "https://speed.cloudflare.com/__down?bytes=10000000"
WORKERS = 6


def _bufferbloat_grade(ms: float) -> str:
    if ms <= 30:
        return "A+"
    if ms <= 60:
        return "A"
    if ms <= 120:
        return "B"
    if ms <= 200:
        return "C"
    if ms <= 400:
        return "D"
    return "F"


class SpeedWorker(QThread):
    live = Signal(float, float)              # down_mbps, up_mbps
    ping_ready = Signal(float)               # unloaded ms
    loaded_latency = Signal(float, str)      # loaded ms, grade
    jitter_ready = Signal(float)
    peak_ready = Signal(float, float)        # peak down, peak up
    phase = Signal(str)
    done = Signal(float, float, float, float, float, float)
    # down_sustained, up_sustained, ping, jitter, bufferbloat_ms, peak_down

    def __init__(self, srv: dict, parent=None):
        super().__init__(parent)
        self.srv = srv
        self._stop = False

    def stop(self):
        self._stop = True

    # ── helpers ───────────────────────────────────────────────────────────
    def _iccmp_ping_ms(self, host: str) -> float | None:
        try:
            from netmon.icmp import precise_ping
            return precise_ping(host, timeout=1.5)
        except Exception:
            return None

    def _measure_jitter(self, host: str, n: int = 8) -> float:
        samples = []
        for _ in range(n):
            if self._stop:
                break
            ms = self._iccmp_ping_ms(host)
            if ms is not None:
                samples.append(ms)
            time.sleep(0.1)
        if len(samples) < 2:
            return 0.0
        diffs = [abs(samples[i] - samples[i - 1])
                 for i in range(1, len(samples))]
        return sum(diffs) / len(diffs)

    def _http_latency(self, url: str, timeout: float = 4.0) -> float | None:
        try:
            t0 = time.perf_counter()
            req = urllib.request.Request(url, method="HEAD",
                                         headers={"User-Agent": "NM/4"})
            urllib.request.urlopen(req, timeout=timeout).read()
            return (time.perf_counter() - t0) * 1000
        except Exception:
            try:
                t0 = time.perf_counter()
                req = urllib.request.Request(
                    DL_CHUNK.replace("10000000", "1000"),
                    headers={"User-Agent": "NM/4"})
                urllib.request.urlopen(req, timeout=timeout).read()
                return (time.perf_counter() - t0) * 1000
            except Exception:
                return None

    # ── phases ────────────────────────────────────────────────────────────
    def run(self):
        ua = {"User-Agent": "NetworkMonitor/4"}

        # 1) unloaded latency + jitter (ICMP)
        self.phase.emit("ping")
        ping = 0.0
        for _ in range(3):
            if self._stop:
                return
            ms = self._iccmp_ping_ms(self.srv.get("ping_host", "1.1.1.1"))
            if ms is not None:
                if not ping:
                    ping = ms
                else:
                    ping = min(ping, ms)
        self.ping_ready.emit(ping)
        jitter = self._measure_jitter(self.srv.get("ping_host", "1.1.1.1"))
        self.jitter_ready.emit(jitter)

        # 2) multi-threaded download
        self.phase.emit("down")
        down_sustained, peak_down = self._download(ua)
        if self._stop:
            return

        # 3) loaded latency (bufferbloat) during a parallel download
        self.phase.emit("bufferbloat")
        bloat = self._bufferbloat(ua)

        # 4) multi-threaded upload
        self.phase.emit("up")
        up_sustained, peak_up = self._upload(ua)

        self.peak_ready.emit(peak_down, peak_up)
        self.done.emit(down_sustained, up_sustained, ping, jitter, bloat,
                       peak_down)

    def _download(self, ua) -> tuple[float, float]:
        """WORKERS parallel chunk downloads; returns (sustained, peak) Mbps.

        Bandwidth is measured from psutil NIC counters (all interfaces) —
        robust even when urllib buffers internally.
        """
        try:
            import psutil
        except Exception:
            return 0.0, 0.0
        errors = [0]

        def worker():
            try:
                req = urllib.request.Request(
                    DL_CHUNK, headers={"User-Agent": "NM/4",
                                       "Accept-Encoding": "identity"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    while not self._stop:
                        if not r.read(256 * 1024):
                            break
            except Exception:
                errors[0] += 1

        threads = [threading.Thread(target=worker, daemon=True)
                   for _ in range(WORKERS)]
        t0 = time.perf_counter()
        base = psutil.net_io_counters().bytes_recv
        peak = [0.0]
        last_emit = 0.0
        for th in threads:
            th.start()
        while any(th.is_alive() for th in threads) and not self._stop:
            time.sleep(0.3)
            el = time.perf_counter() - t0
            got = psutil.net_io_counters().bytes_recv - base
            mbps = got * 8 / max(1e-6, el) / 1e6
            if mbps > peak[0]:
                peak[0] = mbps
            if el - last_emit > 0.5:
                last_emit = el
                self.live.emit(mbps, 0.0)
            if el > 12:
                break
        el = max(1e-6, time.perf_counter() - t0)
        got = psutil.net_io_counters().bytes_recv - base
        sustained = got * 8 / el / 1e6
        return sustained, peak[0]

    def _bufferbloat(self, ua) -> float:
        """Loaded latency minus unloaded latency while a chunk downloads."""
        base = self._http_latency(DL_CHUNK.replace("10000000", "1000"))
        if base is None:
            return 0.0
        stop_dl = [False]

        def hog():
            try:
                req = urllib.request.Request(
                    DL_CHUNK, headers={"User-Agent": "NM/4",
                                       "Accept-Encoding": "identity"})
                with urllib.request.urlopen(req, timeout=25) as r:
                    while not stop_dl[0]:
                        if not r.read(256 * 1024):
                            break
            except Exception:
                pass

        th = threading.Thread(target=hog, daemon=True)
        th.start()
        time.sleep(1.0)                       # let the download saturate
        loaded_samples = []
        for _ in range(6):
            if self._stop:
                break
            ms = self._http_latency(DL_CHUNK.replace("10000000", "1000"))
            if ms is not None:
                loaded_samples.append(ms)
        stop_dl[0] = True
        if not loaded_samples:
            return 0.0
        loaded = min(loaded_samples)
        bloat = max(0.0, loaded - base)
        self.loaded_latency.emit(loaded, _bufferbloat_grade(bloat))
        return bloat

    def _upload(self, ua) -> tuple[float, float]:
        payload = b"x" * (512 * 1024)
        sent_total = [0]
        peak = [0.0]
        lock = threading.Lock()
        t0 = time.perf_counter()

        def worker():
            while not self._stop:
                try:
                    req = urllib.request.Request(
                        UP_URL, data=payload, method="POST",
                        headers={"Content-Type": "application/octet-stream",
                                 "User-Agent": "NM/4"})
                    with urllib.request.urlopen(req, timeout=20) as r:
                        r.read()
                    with lock:
                        sent_total[0] += len(payload)
                except Exception:
                    break

        threads = [threading.Thread(target=worker, daemon=True)
                   for _ in range(3)]
        for th in threads:
            th.start()
        last = 0.0
        while any(th.is_alive() for th in threads) and not self._stop:
            time.sleep(0.3)
            with lock:
                mbps = sent_total[0] * 8 / max(1e-6, time.perf_counter() - t0) / 1e6
            if mbps > peak[0]:
                peak[0] = mbps
            if mbps - last > 0.5 or last == 0.0:
                last = mbps
                self.live.emit(0.0, mbps)
            if time.perf_counter() - t0 > 8:
                self._stop_ref_stop()
                break
        el = max(1e-6, time.perf_counter() - t0)
        with lock:
            sustained = sent_total[0] * 8 / el / 1e6
        return sustained, peak[0]

    def _stop_ref_stop(self):
        self._stop = True


class _Gauge(QWidget):
    """Semi-circular bandwidth gauge with live Mbps text."""

    def __init__(self, title: str, color: str):
        super().__init__()
        self._title = title
        self._color = QColor(color)
        self._value = 0.0
        self._peak = 0.0
        self.setMinimumSize(200, 150)

    def set_value(self, mbps: float, peak: float = 0.0):
        self._value = mbps
        if peak:
            self._peak = peak
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        rect = self.rect().adjusted(12, 12, -12, -24)

        # track
        pen = QPen(QColor("#21262D"), 10)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 180 * 16, 180 * 16)
        # value
        frac = max(0.0, min(1.0, self._value / 1000.0 if self._value <= 1000
                            else 1.0))
        # log-ish scale: 1000 Mbps spans the dial
        import math
        frac = 0 if self._value <= 0 else min(
            1.0, math.log10(1 + self._value) / math.log10(1 + 1000))
        pen.setColor(self._color)
        p.setPen(pen)
        p.drawArc(rect, 180 * 16, int(-180 * 16 * frac))

        p.setPen(QColor("#E6EAEF"))
        f = QFont()
        f.setPointSize(16)
        f.setBold(True)
        p.setFont(f)
        txt = f"{self._value:,.1f}"
        p.drawText(rect.adjusted(0, 10, 0, 0), Qt.AlignHCenter | Qt.AlignVCenter,
                   txt)
        f2 = QFont()
        f2.setPointSize(8)
        p.setFont(f2)
        p.setPen(QColor("#8B949E"))
        p.drawText(rect.adjusted(0, 42, 0, 0),
                   Qt.AlignHCenter | Qt.AlignVCenter, "Mbps")
        p.drawText(self.rect().adjusted(0, 0, 0, -6),
                   Qt.AlignHCenter | Qt.AlignBottom,
                   f"{self._title}  ·  peak {self._peak:,.0f}")
        p.end()


class SpeedtestTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: SpeedWorker | None = None
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(16)

        head, hl = card("")
        hl.addWidget(QLabel("🎯 " + t("sp_node")))
        self.node = QComboBox()
        self.node.addItems(list(SPEED_SERVERS.keys()))
        self.node.setCurrentIndex(0)
        self.node.setMinimumWidth(260)
        self.go = QPushButton("🚀 " + t("sp_start"))
        self.go.setObjectName("Primary")
        self.go.setFixedHeight(36)
        self.go.clicked.connect(self._toggle)
        hl.addWidget(self.node)
        hl.addWidget(self.go)
        hl.addStretch(1)
        v.addWidget(head)

        gauges, gl = card("")
        grow = QHBoxLayout()
        grow.setSpacing(18)
        self.g_down = _Gauge("⬇ " + t("sp_download"), "#0891B2")
        self.g_up = _Gauge("⬆ " + t("sp_upload"), "#2EA043")
        grow.addWidget(self.g_down, 1)
        grow.addWidget(self.g_up, 1)
        gl.addLayout(grow)
        v.addWidget(gauges, 2)

        stats, stats_lay = card(t("sp_stats"))
        from PySide6.QtWidgets import QFormLayout
        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        self.lbl_ping = self._metric(form, "📶 " + t("sp_ping"))
        self.lbl_jitter = self._metric(form, "📈 " + t("sp_jitter"))
        self.lbl_bloat = self._metric(form, "🌊 Bufferbloat")
        self.lbl_peak = self._metric(form, "⚡ Peak")
        stats_lay.addLayout(form)
        v.addWidget(stats)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(_scroll(inner))

    @staticmethod
    def _metric(form, label: str) -> QLabel:
        lbl = QLabel("—")
        lbl.setObjectName("Metric")
        form.addRow(label, lbl)
        return lbl

    def _toggle(self):
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self.go.setText("🚀 " + tr(self.main.lang, "sp_start"))
            return
        t = lambda k: tr(self.main.lang, k)
        srv = SPEED_SERVERS[self.node.currentText()]
        for lbl in (self.lbl_ping, self.lbl_jitter, self.lbl_bloat,
                    self.lbl_peak):
            lbl.setText("…")
        self.g_down.set_value(0.0, 0.0)
        self.g_up.set_value(0.0, 0.0)
        self._worker = SpeedWorker(srv)
        self._worker.live.connect(self._live)
        self._worker.ping_ready.connect(
            lambda ms: self.lbl_ping.setText(f"{ms:,.0f} ms"))
        self._worker.jitter_ready.connect(
            lambda j: self.lbl_jitter.setText(f"{j:,.1f} ms"))
        self._worker.loaded_latency.connect(
            lambda ms, g: self.lbl_bloat.setText(f"+{ms:,.0f} ms  [{g}]"))
        self._worker.peak_ready.connect(self._peak)
        self._worker.done.connect(self._done)
        self._worker.finished.connect(
            lambda: self.go.setText("🚀 " + tr(self.main.lang, "sp_start")))
        self._worker.start()
        self.go.setText("⏹ " + tr(self.main.lang, "ips_stop"))

    def _live(self, down: float, up: float):
        if down:
            self.g_down.set_value(down)
        if up:
            self.g_up.set_value(up)

    def _peak(self, peak_down: float, peak_up: float):
        self.g_down.set_value(self.g_down._value, peak_down)
        self.g_up.set_value(self.g_up._value, peak_up)
        self.lbl_peak.setText(
            f"⬇ {peak_down:,.1f} / ⬆ {peak_up:,.1f} Mbps")

    def _done(self, down, up, ping, jitter, bloat, peak_down):
        self.g_down.set_value(down, peak_down)
        self.g_up.set_value(up)
        self.lbl_ping.setText(f"{ping:,.0f} ms")
        self.lbl_jitter.setText(f"{jitter:,.1f} ms")
        self.lbl_bloat.setText(f"+{bloat:,.0f} ms  "
                               f"[{_bufferbloat_grade(bloat)}]")
        self.lbl_peak.setText(f"⬇ {peak_down:,.1f} Mbps")
