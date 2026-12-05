"""app4.tabs.tab_settings — settings + about pages (extracted)."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from app4 import __version__
from app4 import settings as settings_mod, webremote
from app4.strings import tr
from app4.ui_common import card, scroll_page


class SettingsTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        c, cl = card(t("settings"))
        form = QFormLayout()

        self.lang_box = QComboBox()
        self.lang_box.addItems(["فارسی", "English"])
        self.lang_box.setCurrentIndex(0 if self.main.lang == "fa" else 1)
        form.addRow(t("language"), self.lang_box)

        self.theme_box = QComboBox()
        self.theme_box.addItems([t("dark"), t("light")])
        self.theme_box.setCurrentIndex(
            0 if self.main.settings.get("theme", "dark") == "dark" else 1)
        form.addRow(t("theme"), self.theme_box)

        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.5, 60.0)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setValue(float(self.main.settings.get("interval", 2.0)))
        form.addRow(t("interval"), self.interval_spin)

        self.autostart_chk = QCheckBox(t("autostart"))
        self.autostart_chk.setChecked(
            bool(self.main.settings.get("autostart_monitor", True)))
        form.addRow("", self.autostart_chk)

        self.game_mode_chk = QCheckBox(t("game_auto"))
        self.game_mode_chk.setChecked(
            bool(self.main.settings.get("auto_game_mode", True)))
        form.addRow("", self.game_mode_chk)
        cl.addLayout(form)

        save = QPushButton(t("save_settings"))
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        cl.addWidget(save)
        v.addWidget(c)

        # ── remote web access card ─────────────────────────────────────
        rc, rl = card(t("remote_title"))
        desc = QLabel(t("remote_desc"))
        desc.setWordWrap(True)
        rl.addWidget(desc)

        rform = QFormLayout()
        self.remote_chk = QCheckBox(t("remote_enable"))
        self.remote_chk.setChecked(bool(self._remote_cfg().get("enabled")))
        rform.addRow("", self.remote_chk)

        # Off by default: exposing the panel beyond this PC is a deliberate
        # choice, not a side effect of turning the server on.
        self.remote_lan_chk = QCheckBox(t("remote_lan"))
        self.remote_lan_chk.setChecked(
            bool(self._remote_cfg().get("allow_lan", False)))
        rform.addRow("", self.remote_lan_chk)
        lan_hint = QLabel(t("remote_lan_hint"))
        lan_hint.setObjectName("Muted")
        lan_hint.setWordWrap(True)
        rform.addRow("", lan_hint)

        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(int(self._remote_cfg().get("port", 8756)))
        rform.addRow(t("remote_port"), self.port_spin)

        self.pin_edit = QLineEdit()
        self.pin_edit.setEchoMode(QLineEdit.Password)
        self.pin_edit.setPlaceholderText("••••")
        rform.addRow(t("remote_pin"), self.pin_edit)
        pin_hint = QLabel(t("remote_pin_hint"))
        pin_hint.setObjectName("Muted")
        pin_hint.setWordWrap(True)
        rform.addRow("", pin_hint)

        self.pin_btn = QPushButton(t("remote_save_pin"))
        self.pin_btn.clicked.connect(self._save_pin)
        rform.addRow("", self.pin_btn)
        rl.addLayout(rform)

        self.remote_urls = QLabel("")
        self.remote_urls.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.remote_urls.setWordWrap(True)
        rl.addWidget(self.remote_urls)

        self.remote_status = QLabel("")
        self.remote_status.setWordWrap(True)
        rl.addWidget(self.remote_status)

        btn_row = QHBoxLayout()
        self.remote_apply = QPushButton(t("start"))
        self.remote_apply.setObjectName("Primary")
        self.remote_apply.clicked.connect(self._apply_remote)
        self.remote_fw_btn = QPushButton(t("remote_fw"))
        self.remote_fw_btn.clicked.connect(self._add_fw_rule)
        btn_row.addWidget(self.remote_apply)
        btn_row.addWidget(self.remote_fw_btn)
        btn_row.addStretch(1)
        rl.addLayout(btn_row)
        v.addWidget(rc)
        v.addStretch(1)

        self._refresh_remote_labels()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── remote access helpers ────────────────────────────────────────
    def _remote_cfg(self) -> dict:
        return self.main.settings.setdefault("remote", {})

    def _refresh_remote_labels(self):
        t = lambda k: tr(self.main.lang, k)
        running = webremote.is_running()
        self.remote_apply.setText(t("stop") if running else t("start"))
        if running:
            self.remote_urls.setText(
                t("remote_urls") + ":  " + "   ·   ".join(webremote.urls()))
            self.remote_status.setText(t("remote_status_on"))
        else:
            self.remote_urls.setText("")
            self.remote_status.setText(t("remote_status_off"))

    def _save_pin(self):
        t = lambda k: tr(self.main.lang, k)
        pin = self.pin_edit.text().strip()
        if len(pin) < 4:
            QMessageBox.warning(self, t("app_title"), t("remote_pin_short"))
            return
        salt, phash = webremote.hash_pin(pin)
        self._remote_cfg()["pin_salt"] = salt
        self._remote_cfg()["pin_hash"] = phash
        self.pin_edit.clear()
        settings_mod.save_settings(self.main.settings)
        QMessageBox.information(self, t("app_title"), t("remote_pin_saved"))

    def _apply_remote(self):
        t = lambda k: tr(self.main.lang, k)
        cfg = self._remote_cfg()
        cfg["port"] = int(self.port_spin.value())
        cfg["enabled"] = self.remote_chk.isChecked()
        cfg["allow_lan"] = self.remote_lan_chk.isChecked()
        if cfg["enabled"]:
            if not (cfg.get("pin_salt") and cfg.get("pin_hash")):
                QMessageBox.warning(self, t("app_title"), t("remote_need_pin"))
                cfg["enabled"] = False
                self.remote_chk.setChecked(False)
                return
            bind = "0.0.0.0" if cfg["allow_lan"] else webremote.DEFAULT_BIND
            webremote.start(cfg["port"], self.main.settings, bind=bind)
        else:
            webremote.stop()
        settings_mod.save_settings(self.main.settings)
        self._refresh_remote_labels()

    def _add_fw_rule(self):
        t = lambda k: tr(self.main.lang, k)
        try:
            from app4 import firewall_controller as fc
            ok, _msg = fc.add_rule(
                "WebPanel", port=str(self.port_spin.value()),
                protocol="tcp", action="allow")
            QMessageBox.information(
                self, t("app_title"),
                t("remote_fw_ok") if ok else t("remote_fw_fail"))
        except Exception:
            QMessageBox.warning(self, t("app_title"), t("remote_fw_fail"))

    def _save(self):
        t = lambda k: tr(self.main.lang, k)
        s = self.main.settings
        s["language"] = "fa" if self.lang_box.currentIndex() == 0 else "en"
        s["theme"] = "dark" if self.theme_box.currentIndex() == 0 else "light"
        s["interval"] = float(self.interval_spin.value())
        s["autostart_monitor"] = self.autostart_chk.isChecked()
        s["auto_game_mode"] = self.game_mode_chk.isChecked()
        if settings_mod.save_settings(s):
            QMessageBox.information(self, t("app_title"), t("settings_saved"))
            # Start/restart monitoring BEFORE rebuilding the page shell:
            # apply_language() recreates every page (including this one),
            # so running engine work after it may be lost.
            eng = self.main.engine
            # A QThread object can linger after it has stopped (isRunning()
            # False) without being cleared; updating it would do nothing, so
            # drop it and start a fresh one.
            if eng is not None and not eng.isRunning():
                self.main.stop_engine()
                eng = None
            if eng is not None:
                eng.interval = max(0.5, s["interval"])
                th = dict(s.get("notify_events", {}))
                eng.thresholds = {"cpu_total": th.get("cpu"),
                                  "ram_used": th.get("ram")}
                eng.set_channels(s.get("channels", []))
            elif s.get("autostart_monitor", True):
                self.main.start_engine()
            self.main.game_watcher.auto_boost = bool(s.get("auto_game_mode", True))
            self.main.apply_theme(s["theme"])
            self.main.apply_language(s["language"])
        else:
            QMessageBox.critical(self, t("app_title"), t("settings_error"))


class AboutTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(24, 24, 24, 24)
        c, cl = card("ℹ " + t("about"))
        txt = QLabel(f"📡 {t('app_title')} v{__version__}\n\n" + t("about_text"))
        txt.setWordWrap(True)
        cl.addWidget(txt)
        v.addWidget(c)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))
