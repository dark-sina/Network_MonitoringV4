"""app4.tabs.tab_vpn — VPN tunnel, exit IP and DNS leak check.

The tab polls ``app4.vpn_check`` on a worker thread (the leak test resolves
names and hits a web API, so it must never run on the GUI thread) and paints
three cards: tunnel/default route, exit IP, and DNS servers + leak verdict.

Alerts go through the same notification log and tray as the rest of the app:
one when the external IP changes, one when a DNS leak shows up.
"""
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QMessageBox, QPushButton, QTableWidget,
    QVBoxLayout, QWidget,
)

from app4 import settings as settings_mod
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page

POLL_MS = 90_000


class _CheckWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, do_leak: bool, parent=None):
        super().__init__(parent)
        self.do_leak = do_leak

    def run(self):
        try:
            from app4 import vpn_check
            self.done.emit(vpn_check.check_vpn(do_leak=self.do_leak))
        except Exception as exc:              # keep the tab alive
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class VpnTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: _CheckWorker | None = None
        self._state: dict = {}
        self._last_ip = main.settings.get("vpn_last_ip") or None
        self._build()
        self._timer = QTimer(self)
        self._timer.setInterval(POLL_MS)
        self._timer.timeout.connect(lambda: self._run_check(False))
        if main.settings.get("vpn_check_enabled", True):
            self._timer.start()
        QTimer.singleShot(400, lambda: self._run_check(True))

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        head, hl = row_card()
        self.state_lbl = QLabel(t("vpn_state_idle"))
        self.state_lbl.setObjectName("H2")
        self.refresh_btn = QPushButton("🔄 " + t("vpn_refresh"))
        self.refresh_btn.clicked.connect(lambda: self._run_check(True))
        self.leak_btn = QPushButton("🧪 " + t("vpn_leak_test"))
        self.leak_btn.clicked.connect(lambda: self._run_check(True))
        self.auto_chk = QCheckBox(t("vpn_auto"))
        self.auto_chk.setChecked(bool(
            self.main.settings.get("vpn_check_enabled", True)))
        self.auto_chk.toggled.connect(self._toggle_auto)
        self.alert_chk = QCheckBox(t("vpn_alert_ip"))
        self.alert_chk.setChecked(bool(
            self.main.settings.get("vpn_alert_ip", True)))
        self.alert_chk.toggled.connect(self._toggle_alert)
        hl.addWidget(self.state_lbl)
        hl.addStretch(1)
        hl.addWidget(self.auto_chk)
        hl.addWidget(self.alert_chk)
        hl.addWidget(self.leak_btn)
        hl.addWidget(self.refresh_btn)
        v.addWidget(head)

        twin = QHBoxLayout()
        twin.setSpacing(10)

        tun_card, tl = card(t("vpn_tunnel_card"))
        self.tunnel_lbl = QLabel("—")
        self.tunnel_lbl.setWordWrap(True)
        self.route_lbl = QLabel("—")
        self.route_lbl.setObjectName("Muted")
        self.route_lbl.setWordWrap(True)
        tl.addWidget(self.tunnel_lbl)
        tl.addWidget(self.route_lbl)
        tl.addStretch(1)
        twin.addWidget(tun_card, 1)

        exit_card, el = card(t("vpn_exit_card"))
        self.exit_lbl = QLabel("—")
        self.exit_lbl.setObjectName("Metric")
        self.exit_meta = QLabel("—")
        self.exit_meta.setObjectName("Muted")
        self.exit_meta.setWordWrap(True)
        self.exit_change = QLabel("—")
        self.exit_change.setObjectName("Muted")
        el.addWidget(self.exit_lbl)
        el.addWidget(self.exit_meta)
        el.addWidget(self.exit_change)
        el.addStretch(1)
        twin.addWidget(exit_card, 1)
        v.addLayout(twin)

        dns_card, dl = card(t("vpn_dns_card"))
        self.leak_lbl = QLabel(t("vpn_leak_unknown"))
        self.leak_lbl.setObjectName("H2")
        self.leak_lbl.setWordWrap(True)
        self.dns_lbl = QLabel("—")
        self.dns_lbl.setObjectName("Muted")
        self.dns_lbl.setWordWrap(True)
        dl.addWidget(self.leak_lbl)
        dl.addWidget(self.dns_lbl)
        self.leak_table = make_table(
            [t("vpn_dns_ip"), t("vpn_dns_country"), t("vpn_dns_asn")],
            stretch_cols=(0,))
        self.leak_table.setMinimumHeight(110)
        dl.addWidget(self.leak_table)
        v.addWidget(dns_card, 1)

        hint = QLabel(t("vpn_hint"))
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        v.addWidget(hint)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── settings toggles ──────────────────────────────────────────────────
    def _toggle_auto(self, on: bool):
        self.main.settings["vpn_check_enabled"] = bool(on)
        settings_mod.save_settings(self.main.settings)
        if on:
            self._timer.start()
        else:
            self._timer.stop()

    def _toggle_alert(self, on: bool):
        self.main.settings["vpn_alert_ip"] = bool(on)
        settings_mod.save_settings(self.main.settings)

    # ── checking ──────────────────────────────────────────────────────────
    def _run_check(self, do_leak: bool):
        if self._worker is not None and self._worker.isRunning():
            return
        t = lambda k: tr(self.main.lang, k)
        self.state_lbl.setText(t("vpn_checking"))
        self.refresh_btn.setEnabled(False)
        worker = _CheckWorker(do_leak, self)
        worker.done.connect(self._on_state)
        worker.failed.connect(self._on_fail)
        worker.finished.connect(self._on_finished)
        self._worker = worker
        worker.start()

    def _on_finished(self):
        self.refresh_btn.setEnabled(True)

    def _on_fail(self, message: str):
        t = lambda k: tr(self.main.lang, k)
        self.state_lbl.setText(t("vpn_state_unknown"))
        self.leak_lbl.setText(f"{t('vpn_leak_unknown')} — {message}")

    def _on_state(self, state: dict):
        prev_ip = self._last_ip
        prev_leak = (self._state.get("leak") or {}).get("leak") is True
        self._state = state
        self._render(state)

        exit_info = state.get("exit") or {}
        ip = exit_info.get("ip")
        if ip:
            if prev_ip and ip != prev_ip and self.alert_chk.isChecked():
                self._notify("vpn_alert_ip_title", "vpn_alert_ip_body",
                             {"old": prev_ip, "new": ip})
            if ip != prev_ip:
                self._last_ip = ip
                self.main.settings["vpn_last_ip"] = ip
                settings_mod.save_settings(self.main.settings)

        leak = (state.get("leak") or {})
        if leak.get("leak") is True and not prev_leak:
            self._notify("vpn_alert_leak_title", "vpn_alert_leak_body", {})

    def _notify(self, title_key: str, body_key: str, fmt: dict):
        t = lambda k: tr(self.main.lang, k)
        title = t(title_key)
        text = t(body_key).format(**fmt) if fmt else t(body_key)
        try:
            self.main.notifications.log(f"{title}: {text}")
        except Exception:
            pass
        icon = getattr(self.main, "_tray_icon", None)
        if icon is not None:
            try:
                icon.notify(title, text)
            except Exception:
                pass

    # ── state → UI ────────────────────────────────────────────────────────
    def _render(self, state: dict):
        t = lambda k: tr(self.main.lang, k)
        tunnels = state.get("tunnels") or []
        if state.get("tunnel"):
            self.state_lbl.setText(f"🟢 {t('vpn_state_up')}")
        elif tunnels:
            self.state_lbl.setText(f"🟡 {t('vpn_state_down')}")
        else:
            self.state_lbl.setText(f"⚪ {t('vpn_state_down')}")
        self.tunnel_lbl.setText(
            "🟢 " + ", ".join(tunnels) if state.get("tunnel")
            else ("🟡 " + ", ".join(tunnels) if tunnels else t("vpn_tunnel_none")))
        self.route_lbl.setText(
            f"{t('vpn_route')}: {t('vpn_yes') if state.get('tunnel') else t('vpn_no')}"
            + (f"  ({state.get('route_ip')})" if state.get("route_ip") else ""))

        exit_info = state.get("exit") or {}
        self.exit_lbl.setText(exit_info.get("ip") or "—")
        meta = " · ".join(x for x in (exit_info.get("country"),
                                      exit_info.get("city"),
                                      exit_info.get("isp")) if x)
        self.exit_meta.setText(meta or "—")
        changed = state.get("last_change")
        if changed:
            import datetime
            self.exit_change.setText(
                f"{t('vpn_changed')}: "
                f"{datetime.datetime.fromtimestamp(changed):%m-%d %H:%M}")
        else:
            self.exit_change.setText(f"{t('vpn_changed')}: —")

        leak = state.get("leak") or {}
        servers = leak.get("servers") or []
        if leak.get("leak") is True:
            text = "🔴 " + t("vpn_leak_yes")
            if leak.get("local") is True:
                text += " — " + t("vpn_leak_local")
            self.leak_lbl.setText(text)
        elif leak.get("leak") is False:
            self.leak_lbl.setText("🟢 " + t("vpn_leak_no"))
        elif state.get("tunnel") is False:
            self.leak_lbl.setText(t("vpn_leak_na"))
        elif leak.get("error"):
            self.leak_lbl.setText(f"{t('vpn_leak_unknown')} — {leak['error']}")
        else:
            self.leak_lbl.setText(t("vpn_leak_unknown"))

        dns = state.get("dns") or []
        self.dns_lbl.setText(
            f"{t('vpn_dns_servers')}: {', '.join(dns) if dns else '—'}")
        self._fill(self.leak_table, [
            [s.get("ip", ""), s.get("country", ""), str(s.get("asn", ""))]
            for s in servers])

    @staticmethod
    def _fill(table: QTableWidget, rows: list[list[str]]):
        from PySide6.QtWidgets import QTableWidgetItem
        table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                item = table.item(r, c)
                if item is None:
                    table.setItem(r, c, QTableWidgetItem(str(value)))
                else:
                    item.setText(str(value))

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)
