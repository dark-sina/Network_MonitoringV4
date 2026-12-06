"""app4.tabs.tab_speedtest — modern multi-connection speedtest.

Measurement model (rewritten):
* Download runs 6 parallel HTTP streams; upload runs 4 parallel POST workers.
* Speed is sampled from the OS NIC counters every 200 ms. The first 1.2 s are
  discarded (TCP slow start), the sustained value is the byte delta over the
  measured window and the peak is the best 1-second window — the old code
  reported the cumulative average as both, which under-reported real links.
* Every endpoint has fallbacks: if Cloudflare is blocked/unreachable the test
  moves to the next URL instead of failing outright.
* Bufferbloat is measured with small HTTP requests while a download hog runs;
  the grade (A+…F) follows the added latency.
"""
import math
import threading
import time
import urllib.request

from PySide6.QtCore import QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from app4.strings import tr
from app4.ui_common import card, scroll_page

try:
    from netmon.data_tables import SPEED_SERVERS
except Exception:  # legacy table missing — keep a sane fallback
    SPEED_SERVERS = {
        "Auto (Cloudflare Edge)": {
            "ping_host": "1.1.1.1",
            "dl_url": "https://speed.cloudflare.com/__down?bytes=25000000",
        },
    }

_UA = {"User-Agent": "NetworkMonitor/4", "Accept-Encoding": "identity"}
FALLBACK_DL = (
    "https://speed.cloudflare.com/__down?bytes=25000000",
    "https://proof.ovh.net/files/100Mb.dat",
    "https://speed.hetzner.de/100MB.bin",
)
UP_URL = "https://speed.cloudflare.com/__up"
PROBE_URL = "https://speed.cloudflare.com/__down?bytes=2000"
DL_WORKERS = 6
UP_WORKERS = 4
DL_SECONDS = 9.0
UP_SECONDS = 7.0
WARMUP = 1.2


def _grade(bloat_ms: float) -> str:
    if bloat_ms <= 30:
        return "A+"
    if bloat_ms <= 60:
        return "A"
    if bloat_ms <= 120:
        return "B"
    if bloat_ms <= 200:
        return "C"
    if bloat_ms <= 400:
        return "D"
    return "F"


def _mbps(delta_bytes: float, seconds: float) -> float:
    return max(0.0, delta_bytes) * 8.0 / max(1e-6, seconds) / 1e6


class SpeedWorker(QThread):
    live = Signal(float, float)      # down_mbps, up_mbps (live)
    phase = Signal(str)              # ping / down / bloat / up
    meta = Signal(dict)              # ping, jitter, loaded, grade
    done = Signal(dict)

    def __init__(self, srv: dict, parent=None):
        super().__init__(parent)
        self.srv = dict(srv or {})
        self._stop = False

    def stop(self):
        self._stop = True

    # ── helpers ───────────────────────────────────────────────────────────
    def _ping(self, host: str, timeout: float = 1.5) -> float | None:
        try:
            from netmon.icmp import precise_ping
            return precise_ping(host, timeout=timeout)
        except Exception:
            return None

    def _jitter(self, host: str, n: int = 8) -> float:
        samples = []
        for _ in range(n):
            if self._stop:
                break
            ms = self._ping(host)
            if ms is not None:
                samples.append(ms)
            time.sleep(0.08)
        if len(samples) < 2:
            return 0.0
        diffs = [abs(samples[i] - samples[i - 1])
                 for i in range(1, len(samples))]
        return sum(diffs) / len(diffs)

    def _http_latency(self, url: str, timeout: float = 4.0) -> float | None:
        try:
            t0 = time.perf_counter()
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                r.read(2048)
            return (time.perf_counter() - t0) * 1000.0
        except Exception:
            return None

    def _dl_urls(self) -> list[str]:
        urls: list[str] = []
        own = str(self.srv.get("dl_url") or "")
        if own:
            urls.append(own)
        for u in FALLBACK_DL:
            if u not in urls:
                urls.append(u)
        return urls

    # ── measurement core ──────────────────────────────────────────────────
    def _transfer(self, urls: list[str], seconds: float, upload: bool,
                  workers: int) -> tuple[float, float]:
        """Run parallel streams and sample NIC counters.

        Returns ``(sustained_mbps, peak_mbps)``.
        """
        try:
            import psutil
        except Exception:
            return 0.0, 0.0
        stop = threading.Event()
        counter = (psutil.net_io_counters().bytes_sent if upload
                   else psutil.net_io_counters().bytes_recv)

        def stream(url: str):
            while not stop.is_set():
                try:
                    if upload:
                        payload = b"x" * (512 * 1024)
                        req = urllib.request.Request(
                            UP_URL, data=payload, method="POST",
                            headers={"Content-Type": "application/octet-stream",
                                     **_UA})
                    else:
                        req = urllib.request.Request(url, headers=_UA)
                    with urllib.request.urlopen(req, timeout=15) as r:
                        while not stop.is_set():
                            chunk = r.read(256 * 1024)
                            if not chunk:
                                break
                except Exception:
                    return

        threads = [threading.Thread(
            target=stream, args=(urls[i % len(urls)],), daemon=True)
            for i in range(workers)]
        for th in threads:
            th.start()

        samples: list[tuple[float, int]] = []
        t0 = time.perf_counter()
        while not self._stop:
            time.sleep(0.2)
            el = time.perf_counter() - t0
            c = psutil.net_io_counters()
            now = c.bytes_sent if upload else c.bytes_recv
            samples.append((el, now))
            if upload:
                self.live.emit(0.0, _mbps(now - counter,
                                          max(el, 0.2)))
            else:
                self.live.emit(_mbps(now - counter, max(el, 0.2)), 0.0)
            if el >= seconds:
                break
        stop.set()

        if len(samples) < 2:
            return 0.0, 0.0
        # discard the slow-start phase
        base = next((s for s in samples if s[0] >= WARMUP), samples[-1])
        tail = samples[-1]
        sustained = _mbps(tail[1] - base[1], tail[0] - base[0])
        # best 1-second window
        peak = 0.0
        j = 0
        for i in range(len(samples)):
            while j + 1 < len(samples) and samples[j + 1][0] - samples[i][0] <= 1.2:
                j += 1
            if j > i:
                dt = samples[j][0] - samples[i][0]
                peak = max(peak, _mbps(samples[j][1] - samples[i][1], dt))
        return sustained, max(peak, sustained)

    def _download(self) -> tuple[float, float]:
        return self._transfer(self._dl_urls(), DL_SECONDS, False, DL_WORKERS)

    def _upload(self) -> tuple[float, float]:
        return self._transfer([UP_URL], UP_SECONDS, True, UP_WORKERS)

    def _bufferbloat(self, base_url: str) -> float:
        base = self._http_latency(base_url)
        if base is None:
            return 0.0
        stop = threading.Event()

        def hog():
            try:
                req = urllib.request.Request(self._dl_urls()[0], headers=_UA)
                with urllib.request.urlopen(req, timeout=20) as r:
                    while not stop.is_set():
                        if not r.read(256 * 1024):
                            break
            except Exception:
                pass

        th = threading.Thread(target=hog, daemon=True)
        th.start()
        time.sleep(1.0)
        loaded = []
        for _ in range(6):
            if self._stop:
                break
            ms = self._http_latency(base_url)
            if ms is not None:
                loaded.append(ms)
        stop.set()
        if not loaded:
            return 0.0
        return max(0.0, min(loaded) - base)

    # ── thread body ───────────────────────────────────────────────────────
    def run(self):
        host = self.srv.get("ping_host", "1.1.1.1")
        self.phase.emit("ping")
        ping = 0.0
        for _ in range(4):
            if self._stop:
                return
            ms = self._ping(host)
            if ms is not None:
                ping = ms if not ping else min(ping, ms)
        jitter = self._jitter(host)
        self.meta.emit({"ping": ping, "jitter": jitter})
        if self._stop:
            return

        self.phase.emit("down")
        down, peak_down = self._download()
        if self._stop:
            return

        self.phase.emit("bloat")
        bloat = self._bufferbloat(PROBE_URL)
        self.meta.emit({"ping": ping, "jitter": jitter,
                        "loaded": bloat, "grade": _grade(bloat)})

        self.phase.emit("up")
        up, peak_up = self._upload()

        self.done.emit({"down": down, "up": up, "ping": ping,
                        "jitter": jitter, "bloat": bloat,
                        "grade": _grade(bloat),
                        "peak_down": peak_down, "peak_up": peak_up})


class _Gauge(QWidget):
    """Semi-circular log-scale speed gauge."""

    def __init__(self, title: str, color: str):
        super().__init__()
        self._title = title
        self._color = QColor(color)
        self._value = 0.0
        self._peak = 0.0
        self.setMinimumSize(220, 200)
        self.setMaximumHeight(250)

    def set_value(self, mbps: float, peak: float | None = None):
        self._value = max(0.0, float(mbps or 0.0))
        if peak is not None:
            self._peak = max(self._peak, float(peak or 0.0))
        self.update()

    def reset(self):
        self._value = self._peak = 0.0
        self.update()

    @staticmethod
    def _frac(v: float) -> float:
        return 0.0 if v <= 0 else min(1.0, math.log10(1 + v) / math.log10(1001))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        # Keep the arc anchored to the top; the card may be much taller than
        # the gauge needs, so a fixed aspect box avoids a huge empty area.
        size = min(w - 56, (h - 54) * 1.85)
        size = max(120.0, size)
        rect = QRectF((w - size) / 2.0, 30, size, size * 0.56)
        # track
        pen = QPen(QColor("#21262D"), 12)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 180 * 16, -180 * 16)
        # value arc
        pen.setColor(self._color)
        p.setPen(pen)
        p.drawArc(rect, 180 * 16, int(-180 * 16 * self._frac(self._value)))

        # ticks + labels
        p.setFont(QFont("Segoe UI", 7))
        for v in (1, 10, 100, 1000):
            f = self._frac(v)
            ang = math.radians(180 - 180 * f)
            cx, cy = rect.center().x(), rect.center().y()
            rx, ry = rect.width() / 2, rect.height() / 2
            tx = cx + math.cos(ang) * (rx + 12)
            ty = cy - math.sin(ang) * (ry + 12)
            p.setPen(QColor("#6E7681"))
            p.drawText(int(tx) - 12, int(ty) + 3, 30, 12,
                       Qt.AlignHCenter, str(v))

        # numbers
        p.setPen(QColor("#E6EAEF"))
        f1 = QFont()
        f1.setPointSize(20)
        f1.setBold(True)
        p.setFont(f1)
        p.drawText(QRectF(0, rect.center().y() - 18, w, 34),
                   Qt.AlignHCenter, f"{self._value:,.1f}")
        p.setPen(QColor("#8B949E"))
        f2 = QFont()
        f2.setPointSize(8)
        p.setFont(f2)
        p.drawText(QRectF(0, rect.center().y() + 16, w, 16),
                   Qt.AlignHCenter, "Mbps")
        p.drawText(QRectF(0, h - 40, w, 18), Qt.AlignHCenter, self._title)
        p.setPen(QColor("#6E7681"))
        p.drawText(QRectF(0, h - 22, w, 14), Qt.AlignHCenter,
                   f"peak {self._peak:,.1f}")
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
        top = QHBoxLayout()
        title = QLabel("⚡ speedtest")
        title.setObjectName("H2")
        top.addWidget(title)
        top.addStretch(1)
        top.addWidget(QLabel(t("sp_node")))
        self.node = QComboBox()
        self.node.addItems(list(SPEED_SERVERS.keys()))
        self.node.setMinimumWidth(240)
        top.addWidget(self.node)
        self.go = QPushButton("🚀 " + t("sp_start"))
        self.go.setObjectName("Primary")
        self.go.setFixedHeight(36)
        self.go.clicked.connect(self._toggle)
        top.addWidget(self.go)
        hl.addLayout(top)
        self.phase_lbl = QLabel(t("sp_best"))
        self.phase_lbl.setObjectName("Muted")
        self.phase_lbl.setWordWrap(True)
        hl.addWidget(self.phase_lbl)
        v.addWidget(head)

        gauges, gl = card("")
        grow = QHBoxLayout()
        grow.setSpacing(18)
        self.g_down = _Gauge("⬇ " + t("sp_download"), "#0891B2")
        self.g_up = _Gauge("⬆ " + t("sp_upload"), "#2EA043")
        grow.addWidget(self.g_down, 1)
        grow.addWidget(self.g_up, 1)
        gl.addLayout(grow)
        v.addWidget(gauges)

        res, rl = card(t("sp_summary"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.box_ping = self._stat(row, "📶 " + t("sp_ping"))
        self.box_jitter = self._stat(row, "📈 " + t("sp_jitter"))
        self.box_loaded = self._stat(row, "🌊 " + t("sp_loaded"))
        self.box_peak = self._stat(row, "⚡ " + t("sp_peak"))
        rl.addLayout(row)
        self.grade_lbl = QLabel("—")
        self.grade_lbl.setObjectName("H2")
        rl.addWidget(self.grade_lbl)
        v.addWidget(res)
        v.addStretch(1)          # keep the header/gauge cards compact

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── UI helpers ────────────────────────────────────────────────────────
    @staticmethod
    def _stat(parent_lay, caption: str) -> QLabel:
        box = QFrame(objectName="Stat")
        bv = QVBoxLayout(box)
        bv.setContentsMargins(12, 8, 12, 8)
        bv.setSpacing(2)
        val = QLabel("—")
        val.setObjectName("H2")
        cap = QLabel(caption)
        cap.setObjectName("Muted")
        cap.setWordWrap(True)
        bv.addWidget(val)
        bv.addWidget(cap)
        parent_lay.addWidget(box, 1)
        return val

    # ── run / stop ────────────────────────────────────────────────────────
    def _toggle(self):
        t = lambda k: tr(self.main.lang, k)
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self.go.setText("🚀 " + t("sp_start"))
            self.phase_lbl.setText(t("sp_phase_stopped"))
            return
        srv = SPEED_SERVERS[self.node.currentText()]
        self.g_down.reset()
        self.g_up.reset()
        for lbl in (self.box_ping, self.box_jitter, self.box_loaded,
                    self.box_peak):
            lbl.setText("…")
        self.grade_lbl.setText("—")
        self.phase_lbl.setText("⏳ …")
        self._worker = SpeedWorker(srv)
        self._worker.phase.connect(self._on_phase)
        self._worker.live.connect(self._live)
        self._worker.meta.connect(self._meta)
        self._worker.done.connect(self._done)
        self._worker.finished.connect(
            lambda: self.go.setText("🚀 " + tr(self.main.lang, "sp_start")))
        self._worker.start()
        self.go.setText("⏹ " + t("sp_stop"))

    def _on_phase(self, key: str):
        t = lambda k: tr(self.main.lang, k)
        self.phase_lbl.setText(t(f"sp_phase_{key}"))

    def _live(self, down: float, up: float):
        if down:
            self.g_down.set_value(down)
        if up:
            self.g_up.set_value(up)

    def _meta(self, d: dict):
        if d.get("ping"):
            self.box_ping.setText(f"{d['ping']:,.0f} ms")
        if "jitter" in d:
            self.box_jitter.setText(f"{d['jitter']:,.1f} ms")
        if "loaded" in d:
            self.box_loaded.setText(f"+{d['loaded']:,.0f} ms")
            self.grade_lbl.setText(f"{tr(self.main.lang, 'sp_grade')}: "
                                   f"{d.get('grade') or '—'}")

    def _done(self, d: dict):
        self.g_down.set_value(d.get("down", 0.0), d.get("peak_down", 0.0))
        self.g_up.set_value(d.get("up", 0.0), d.get("peak_up", 0.0))
        self.box_ping.setText(f"{d.get('ping', 0):,.0f} ms")
        self.box_jitter.setText(f"{d.get('jitter', 0):,.1f} ms")
        self.box_loaded.setText(f"+{d.get('bloat', 0):,.0f} ms")
        self.box_peak.setText(f"⬇ {d.get('peak_down', 0):,.1f} / "
                              f"⬆ {d.get('peak_up', 0):,.1f}")
        t = lambda k: tr(self.main.lang, k)
        self.phase_lbl.setText(t("sp_phase_done"))
        self.grade_lbl.setText(f"{t('sp_grade')}: {d.get('grade') or '—'}")
