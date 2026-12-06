"""app4.tabs.tab_firewall — enterprise firewall controller (request #6).

* Granular rules: per-executable AND/OR per-port, in/out, TCP/UDP/Any,
  block/allow — via app4.firewall_controller (NetMon_ prefix, persisted).
* One-click Stealth / Lockdown toggle (inbound block + optional outbound).
* Live connections monitor: PID, process, remote endpoint, protocol,
  state and per-process byte rate — refreshed in a QThread.
* Stateful tracking + "reapply stored rules" for machine persistence.
"""
from PySide6.QtCore import QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4 import firewall_controller as fwc
from app4.strings import tr
from app4.ui_common import card, fill_row, row_card, scroll_page


class FwListWorker(QThread):
    done = Signal(list)

    def run(self):
        self.done.emit(fwc.list_rules())


class FwConnWorker(QThread):
    done = Signal(list)

    def __init__(self, monitor, parent=None):
        super().__init__(parent)
        # The monitor MUST outlive a single poll: its byte-rate column is a
        # two-sample delta, so a fresh monitor every 2.5 s always reported 0.
        self._monitor = monitor

    def run(self):
        self.done.emit(self._monitor.snapshot())


class FwActionWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, fn, args: tuple, kwargs: dict | None = None,
                 parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args
        self.kwargs = kwargs or {}

    def run(self):
        try:
            ok, msg = self.fn(*self.args, **self.kwargs)
        except Exception as exc:
            ok, msg = False, str(exc)
        self.done.emit(ok, msg)


class FirewallTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: QThread | None = None
        self._monitor = fwc.ConnectionMonitor()
        self._build()
        self.refresh()
        self._live_timer = QTimer(self)
        self._live_timer.setInterval(2500)
        self._live_timer.timeout.connect(self._poll_connections)
        self._live_timer.start()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        # toolbar: stealth + status
        bar, bl = row_card()
        self.status = QLabel(t("fw_hint"))
        self.status.setObjectName("Muted")
        self.stealth_btn = QPushButton("🕶 " + t("fw_stealth"))
        self.stealth_btn.setToolTip(t("fw_stealth_tip"))
        self.stealth_btn.setCheckable(True)
        self.stealth_btn.toggled.connect(self._toggle_stealth)
        reap = QPushButton("🔁 " + t("fw_reapply"))
        reap.setToolTip(t("fw_reapply_tip"))
        reap.clicked.connect(lambda: self._run_action(
            fwc.reapply_stored_rules, ()))
        refresh = QPushButton("🔄 " + t("fw_refresh"))
        refresh.clicked.connect(self.refresh)
        bl.addWidget(self.status, 1)
        bl.addWidget(self.stealth_btn)
        bl.addWidget(reap)
        bl.addWidget(refresh)
        v.addWidget(bar)

        # rule composer
        rc, fl = card(t("fw_new_rule"))
        self.name = QLineEdit()
        self.name.setPlaceholderText(t("fw_name"))
        self.exe = QLineEdit()
        self.exe.setPlaceholderText(r"C:\path\app.exe  (" + t("fw_optional") + ")")
        self.exe.setToolTip(t("fw_exe_tip"))
        self.port = QLineEdit()
        self.port.setPlaceholderText("80,443 or 5000-5100")
        self.port.setFixedWidth(130)
        self.port.setToolTip(t("fw_port_tip"))
        self.proto = QComboBox()
        for label, data in (("TCP", "tcp"), ("UDP", "udp"), ("Any", "both")):
            self.proto.addItem(label, data)
        self.direction = QComboBox()
        self.direction.addItem(t("fw_in"), "in")
        self.direction.addItem(t("fw_out"), "out")
        self.action = QComboBox()
        self.action.addItem("🚫 " + t("fw_block"), "block")
        self.action.addItem("✅ " + t("fw_allow"), "allow")
        add = QPushButton("➕ " + t("fw_add"))
        add.setObjectName("Primary")
        add.clicked.connect(self._add)
        rm = QPushButton("🗑 " + t("fw_remove"))
        rm.setObjectName("Danger")
        rm.clicked.connect(self._remove)
        for w, stretch in ((self.name, 1), (self.exe, 2), (self.port, 0),
                           (self.proto, 0), (self.direction, 0),
                           (self.action, 0), (add, 0), (rm, 0)):
            fl.addWidget(w, stretch)
        v.addWidget(rc)

        # rules table
        rt, rl = card(t("fw_rules_card"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            [t("fw_name"), t("fw_port"), "Proto", "Dir", "Action", "On"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(False)
        rl.addWidget(self.table)
        v.addWidget(rt, 2)

        # live connections
        lc, ll = card(t("fw_live"))
        self.conn_table = QTableWidget(0, 6)
        self.conn_table.setHorizontalHeaderLabels(
            ["PID", t("fw_process"), t("fw_remote"), t("fw_state"),
             t("fw_conns"), t("fw_rate")])
        self.conn_table.verticalHeader().setVisible(False)
        chdr = self.conn_table.horizontalHeader()
        chdr.setSectionResizeMode(1, QHeaderView.Stretch)
        chdr.setSectionResizeMode(2, QHeaderView.Stretch)
        self.conn_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.conn_table.setWordWrap(False)
        ll.addWidget(self.conn_table)
        v.addWidget(lc, 2)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── rules ─────────────────────────────────────────────────────────────
    def refresh(self):
        if self._worker and self._worker.isRunning():
            return
        self._worker = FwListWorker()
        self._worker.done.connect(self._populate)
        self._worker.start()

    def _populate(self, rules):
        t = lambda k: tr(self.main.lang, k)
        self.status.setText(f"{len(rules)} " + t("fw_rules"))
        self.table.setRowCount(len(rules))
        for r, rule in enumerate(rules):
            fill_row(self.table, r, [
                rule.get("name", "—"), str(rule.get("port", "—")),
                str(rule.get("protocol", "—")),
                str(rule.get("direction", "—")),
                str(rule.get("action", "—")),
                "✅" if rule.get("enabled", True) else "⚪"])

    def _add(self):
        t = lambda k: tr(self.main.lang, k)
        name = self.name.text().strip()
        port = self.port.text().strip()
        exe = self.exe.text().strip()
        if not name or not (port or exe):
            QMessageBox.information(self, t("app_title"), t("fw_need_name"))
            return
        self._run_action(
            fwc.add_rule,
            (name,), {"exe": exe, "port": port,
                      "protocol": self.proto.currentData() or "tcp",
                      "direction": self.direction.currentData() or "in",
                      "action": self.action.currentData() or "block"})

    def _remove(self):
        row = self.table.currentRow()
        if row < 0:
            return
        name = self.table.item(row, 0).text()
        self._run_action(fwc.remove_rule, (name,))

    def _toggle_stealth(self, on: bool):
        t = lambda k: tr(self.main.lang, k)
        if on and QMessageBox.question(
                self, t("app_title"), t("fw_stealth_confirm")) != QMessageBox.Yes:
            self.stealth_btn.blockSignals(True)
            self.stealth_btn.setChecked(False)
            self.stealth_btn.blockSignals(False)
            return
        self._run_action(fwc.stealth_mode, (on,))

    def _run_action(self, fn, args, kwargs=None):
        self.status.setText("⏳ …")
        self._worker = FwActionWorker(
            fn, args if isinstance(args, tuple) else (args,), kwargs)
        self._worker.done.connect(self._action_done)
        self._worker.start()

    def _action_done(self, ok: bool, msg: str):
        t = lambda k: tr(self.main.lang, k)
        if not ok and ("admin" in msg.lower() or "مدیر" in msg):
            QMessageBox.warning(self, t("app_title"), t("fw_admin_required"))
        self.status.setText(("✅ " if ok else "❌ ") + msg[:120])
        self.refresh()

    # ── live connections ──────────────────────────────────────────────────
    def _poll_connections(self):
        if self._worker and self._worker.isRunning():
            return
        w = FwConnWorker(self._monitor)
        w.done.connect(self._conn_rows)
        self._worker = w
        w.start()

    def _conn_rows(self, rows):
        from app4.ui_common import fmt_speed
        self.conn_table.setRowCount(len(rows))
        for r, e in enumerate(rows):
            fill_row(self.conn_table, r, [
                e.get("pid", 0), e.get("name", "?"),
                e.get("remote") or "—", e.get("status") or "—",
                str(e.get("conns", 0)),
                fmt_speed(e.get("rate", 0.0))])

    def closeEvent(self, event):
        self._live_timer.stop()
