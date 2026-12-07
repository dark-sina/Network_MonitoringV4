"""app4.tabs.tab_wifi — advanced Wi-Fi management tab (request #4).

Live adapter card (signal % + dBm, band, channel, auth/cipher), nearby
networks with security audit markers, quick connect/disconnect, profile
export/import and adapter reset — all via app4.wifi_manager.
"""
import os

from PySide6.QtCore import QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QPushButton, QVBoxLayout,
    QWidget,
)

from app4 import wifi_manager as wm
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page, fill_row


class WifiWorker(QThread):
    data = Signal(list, list)     # interfaces, networks

    def run(self):
        self.data.emit(wm.interfaces(), wm.networks())


class ActionWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, fn, args=(), parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            ok, msg = self.fn(*self.args)
        except Exception as exc:
            ok, msg = False, str(exc)
        self.done.emit(bool(ok), str(msg))


class WifiTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: WifiWorker | None = None
        self._nets: list[dict] = []
        self._ifaces: list[dict] = []
        self._build()
        self.refresh()
        # dynamic refresh: 5 s while visible; also a guaranteed first scan
        # 1.5 s after show so netsh has time to warm up (auto-discovery fix)
        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self.refresh)
        QTimer.singleShot(1500, self.refresh)
        self._timer.start()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        head, hl = row_card()
        refresh = QPushButton("🔄 " + t("wifi_scan"))
        refresh.setObjectName("Primary")
        refresh.clicked.connect(self.refresh)
        connect_btn = QPushButton("🔗 " + t("wifi_connect"))
        connect_btn.clicked.connect(self._connect)
        disconnect_btn = QPushButton("✕ " + t("wifi_disconnect"))
        disconnect_btn.clicked.connect(lambda: self._action(wm.disconnect))
        export_btn = QPushButton("📤 " + t("wifi_export"))
        export_btn.clicked.connect(self._export)
        import_btn = QPushButton("📥 " + t("wifi_import"))
        import_btn.clicked.connect(self._import)
        reset_btn = QPushButton("♻ " + t("wifi_reset"))
        reset_btn.setObjectName("Danger")
        reset_btn.clicked.connect(self._reset_adapter)
        for w in (refresh, connect_btn, disconnect_btn, export_btn,
                  import_btn, reset_btn):
            hl.addWidget(w)
        v.addWidget(head)

        # adapter card
        adapter, al = card(t("wifi_adapter"))
        self.iface_lbl = QLabel("…")
        self.iface_lbl.setObjectName("Muted")
        self.iface_lbl.setWordWrap(True)
        al.addWidget(self.iface_lbl)
        v.addWidget(adapter)

        # nearby networks
        nets_card, nl = card(t("wifi_networks"))
        self.table = make_table(
            [t("wifi_name"), t("wifi_signal"), "dBm", t("wifi_band"),
             t("wifi_channel"), t("wifi_auth"), t("wifi_security")],
            stretch_cols=(0,))
        nl.addWidget(self.table)
        self.hint = QLabel(t("wifi_hint"))
        self.hint.setObjectName("Muted")
        nl.addWidget(self.hint)
        v.addWidget(nets_card, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── data ──────────────────────────────────────────────────────────────
    def refresh(self):
        if self._worker and self._worker.isRunning():
            return
        self._worker = WifiWorker()
        self._worker.data.connect(self._data)
        self._worker.start()

    def _data(self, ifaces, nets):
        t = lambda k: tr(self.main.lang, k)
        self._nets = nets
        self._ifaces = ifaces or []
        if ifaces:
            f = ifaces[0]
            bar = "▂▄▆█"[: max(1, f.get("signal_pct", 0) // 25 + (1 if f.get("signal_pct") else 0))]
            self.iface_lbl.setText(
                f"<b>{f.get('name', 'Wi-Fi')}</b> — {f.get('state', '—')}<br>"
                f"SSID: <b>{f.get('ssid', '—')}</b> | BSSID: {f.get('bssid', '—')}<br>"
                f"{t('wifi_signal')}: <b>{f.get('signal_pct', 0)}%</b> "
                f"({f.get('dbm', '—')} dBm) {bar} | "
                f"{t('wifi_band')}: <b>{f.get('band', '—')}</b> "
                f"ch{f.get('channel', '—')} | {f.get('radio', '—')}<br>"
                f"{t('wifi_auth')}: {f.get('auth', '—')} / {f.get('cipher', '—')}"
                + (f" | RX {f.get('rx', '—')} / TX {f.get('tx', '—')} Mbps"
                   if f.get('rx') else ""))
        self.table.setRowCount(0)
        for n in nets:
            ok = n.get("security_ok")
            sec = "✅" if ok else ("⚠️" if (n.get("auth") or "").upper().startswith("OPEN") is False else "🔓")
            row_i = self.table.rowCount()
            self.table.insertRow(row_i)
            fill_row(self.table, row_i, [
                n.get("ssid", "—"),
                f"{n.get('signal_pct', 0)}%",
                n.get("dbm", "—"),
                n.get("band", "—"),
                n.get("channel", "—"),
                n.get("auth", "—"),
                sec,
            ])

    # ── actions ───────────────────────────────────────────────────────────
    def _selected_ssid(self) -> str:
        row = self.table.currentRow()
        if row < 0 or not self._nets:
            return ""
        order = sorted(self._nets, key=lambda n: -n.get("signal_pct", 0))
        return order[row].get("ssid", "") if row < len(order) else ""

    def _connect(self):
        t = lambda k: tr(self.main.lang, k)
        ssid = self._selected_ssid()
        if not ssid:
            QMessageBox.information(self, t("app_title"), t("pick_channel"))
            return
        self._action(wm.connect, (ssid,))

    def _action(self, fn, args=()):
        t = lambda k: tr(self.main.lang, k)
        self.hint.setText("⏳ …")
        self._act = ActionWorker(fn, args)
        self._act.done.connect(
            lambda ok, msg: (self.hint.setText(("✅ " if ok else "❌ ") + msg[:120]),
                             self.refresh()))
        self._act.start()

    def _export(self):
        t = lambda k: tr(self.main.lang, k)
        # Read the cached adapter from the last background scan instead of
        # shelling out to netsh twice on the GUI thread.
        ssid = self._selected_ssid() or (self._ifaces[0].get("ssid", "")
                                          if self._ifaces else "")
        if not ssid:
            return
        dest = QFileDialog.getExistingDirectory(
            self, t("wifi_export"), os.path.expanduser("~"))
        if dest:
            self._action(wm.export_profile, (ssid, dest))

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import", "",
                                              "XML (*.xml)")
        if path:
            self._action(wm.import_profile, (path,))

    def _reset_adapter(self):
        t = lambda k: tr(self.main.lang, k)
        if QMessageBox.question(self, t("app_title"),
                                t("wifi_reset_confirm")) != QMessageBox.Yes:
            return
        self._action(wm.reset_adapter)
