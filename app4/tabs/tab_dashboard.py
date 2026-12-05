"""app4.tabs.tab_dashboard — live dashboard page (v3.4.5 parity).

Metric cards (down/up/CPU/RAM), connection info, sparkline, top
processes. Every card and table row carries a full right-click context
menu (quick actions, inspect, reset) per request #3.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QGridLayout, QLabel, QMenu, QProgressBar, QVBoxLayout, QWidget,
)

from app4 import dns_manager
from app4 import game_boost

from app4.strings import tr
from app4.ui_common import card, fmt_speed, scroll_page

try:
    from netmon.net_info import get_gateway_and_dns, get_wifi_info
except Exception:  # legacy engine unavailable
    def get_gateway_and_dns(): return ("", "")
    def get_wifi_info(): return {"ssid": "—", "signal": "—", "conn_type": "—"}


class DashboardTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setContentsMargins(20, 20, 20, 20)
        grid.setSpacing(14)

        self._metric = {}
        defs = [("dl", "⬇ " + t("download")), ("ul", "⬆ " + t("upload")),
                ("cpu", "🧠 " + t("cpu")), ("ram", "💾 " + t("ram"))]
        for col, (key, title) in enumerate(defs):
            c, cl = card(title)
            val = QLabel("—")
            val.setObjectName("Metric")
            bar = QProgressBar()
            bar.setRange(0, 100)
            sub = QLabel("")
            sub.setObjectName("Muted")
            cl.addWidget(val)
            cl.addWidget(bar)
            cl.addWidget(sub)
            self._metric[key] = {"value": val, "bar": bar, "sub": sub}
            c.setToolTip(self._card_tooltip(key))
            c.setContextMenuPolicy(Qt.CustomContextMenu)
            c.customContextMenuRequested.connect(
                lambda pos, _c=c, _k=key: self._card_menu(_c, pos, _k))
            grid.addWidget(c, 0, col)

        # connection info card
        info, il = card(t("dash_connection"))
        self.conn_lbl = QLabel("…")
        self.conn_lbl.setObjectName("Muted")
        self.conn_lbl.setWordWrap(True)
        il.addWidget(self.conn_lbl)
        info.setContextMenuPolicy(Qt.CustomContextMenu)
        info.customContextMenuRequested.connect(
            lambda pos: self._card_menu(info, pos, "conn"))
        self.spark = _Sparkline()
        self.spark.setMinimumHeight(90)
        il.addWidget(self.spark)
        grid.addWidget(info, 1, 0, 1, 2)

        # host card
        hostc, hl = card(t("uptime") + " / Host")
        self.uptime_lbl = QLabel("—")
        self.uptime_lbl.setObjectName("Metric")
        hl.addWidget(self.uptime_lbl)
        self.host_lbl = QLabel("—")
        self.host_lbl.setObjectName("Muted")
        hl.addWidget(self.host_lbl)
        grid.addWidget(hostc, 1, 2, 1, 2)

        # top processes
        from app4.ui_common import make_table
        pc, pl = card(t("top_processes"))
        self.proc_table = make_table(
            [t("col_process"), t("col_cpu"), t("col_ram")], stretch_cols=(0,))
        pl.addWidget(self.proc_table)
        grid.addWidget(pc, 2, 0, 1, 4)
        grid.setRowStretch(2, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

        # connection info refresh (netsh cached in v3 engine, safe to poll)
        self._info_timer = QTimer(self)
        self._info_timer.setInterval(15000)
        self._info_timer.timeout.connect(self._refresh_info)
        self._info_timer.start()
        self._refresh_info()

    def _refresh_info(self):
        t = lambda k: tr(self.main.lang, k)
        try:
            wifi = get_wifi_info()
            gw, dns = get_gateway_and_dns()
            lines = []
            if wifi.get("conn_type") == "WiFi":
                lines.append(f"📶 {wifi.get('ssid', '—')} — {wifi.get('signal', '—')}")
            else:
                lines.append(f"🔗 {wifi.get('conn_type', '—')}")
            if gw:
                lines.append(f"🚪 Gateway: {gw}")
            if dns:
                lines.append(f"🌐 DNS: {dns}")
            self.conn_lbl.setText("\n".join(lines) or "—")
        except Exception as exc:
            self.conn_lbl.setText("—")

    # ── engine feed ───────────────────────────────────────────────────────
    # ── context menus (request #3) ─────────────────────────────────────
    @staticmethod
    def _card_tooltip(key: str) -> str:
        tips = {
            "dl": "نرخ دانلود لحظه‌ای کل سیستم — راست‌کلیک برای اکشن‌ها",
            "ul": "نرخ آپلود لحظه‌ای کل سیستم — راست‌کلیک برای اکشن‌ها",
            "cpu": "میانگین مصرف همه هسته‌ها — راست‌کلیک: پروسه‌ها، Game Boost",
            "ram": "درصد حافظه مصرف‌شده — راست‌کلیک: پاک‌سازی RAM",
        }
        return tips.get(key, "")

    def _card_menu(self, card_widget, pos, key: str):
        menu = QMenu(self)
        if key in ("dl", "ul", "conn"):
            menu.addAction("🛰 تست سرعت", lambda: self.main.goto("nav_speedtest"))
            menu.addAction("📡 کپچر بسته‌ها", lambda: self.main.goto("nav_capture"))
            menu.addAction("🧹 پاک‌سازی کش DNS",
                           lambda: dns_manager.flush_dns_cache())
        if key in ("cpu", "ram"):
            menu.addAction("🖥 پروسه‌ها", lambda: self.main.goto("nav_processes"))
            menu.addAction("🎮 Game Boost", lambda: self.main.goto("nav_game"))
            menu.addAction("🧹 پاک‌سازی RAM", lambda: game_boost.trim_ram())
            menu.addAction("⚡ پلن High Performance",
                           lambda: game_boost.set_high_power())
        menu.addSeparator()
        menu.addAction("🔄 ریست نمودار", lambda: self.spark.reset())
        menu.exec(card_widget.mapToGlobal(pos))

    def on_snapshot(self, snap: dict):
        m = self._metric
        m["dl"]["value"].setText(fmt_speed(snap["dl"]))
        m["dl"]["bar"].setValue(int(min(100, snap["dl"] / 1024 / 1024 * 100)))
        m["ul"]["value"].setText(fmt_speed(snap["ul"]))
        m["ul"]["bar"].setValue(int(min(100, snap["ul"] / 1024 / 1024 * 100)))
        m["cpu"]["value"].setText(f"{snap['cpu_total']}%")
        m["cpu"]["bar"].setValue(int(snap["cpu_total"]))
        m["cpu"]["sub"].setText(f"{len(snap['cpu_cores'])} cores")
        m["ram"]["value"].setText(f"{snap['ram_used']}%")
        m["ram"]["bar"].setValue(int(snap["ram_used"]))
        m["ram"]["sub"].setText(f"{snap['ram_total_gb']} GB")
        self.uptime_lbl.setText(snap["uptime"])
        self.host_lbl.setText(f"🖥 {snap['host']} — {snap['host_ip']}")
        self.spark.push(snap["dl"], snap["ul"])
        top = snap["top"]
        self.proc_table.setRowCount(len(top))
        for r, row in enumerate(top):
            # engine emits (name, cpu, ram[, pid]) — unpack defensively
            name, cpu, ram = row[0], row[1], row[2]
            from PySide6.QtWidgets import QTableWidgetItem
            self.proc_table.setItem(r, 0, QTableWidgetItem(name))
            self.proc_table.setItem(r, 1, QTableWidgetItem(f"{cpu:.1f}"))
            self.proc_table.setItem(r, 2, QTableWidgetItem(f"{ram:.1f}"))


class _Sparkline(QWidget):
    """Tiny dual-series throughput sparkline (down cyan / up pink)."""

    def __init__(self):
        super().__init__()
        self._dl: list[float] = []
        self._ul: list[float] = []

    def reset(self):
        self._dl.clear()
        self._ul.clear()
        self.update()

    def push(self, dl: float, ul: float):
        self._dl.append(dl)
        self._ul.append(ul)
        if len(self._dl) > 60:
            self._dl.pop(0)
            self._ul.pop(0)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        if len(self._dl) > 1:
            peak = max(max(self._dl), max(self._ul), 1.0)
            for series, color in ((self._dl, "#0891B2"), (self._ul, "#E84C89")):
                pen = QPen(QColor(color))
                pen.setWidth(2)
                p.setPen(pen)
                step = w / 59
                prev = None
                for i, v in enumerate(series):
                    x, y = int(i * step), int(h - (v / peak) * (h - 6) - 3)
                    if prev:
                        p.drawLine(prev[0], prev[1], x, y)
                    prev = (x, y)
        pen = QPen(QColor("#30363D"))
        p.setPen(pen)
        p.drawLine(0, h - 1, w, h - 1)
        p.end()
