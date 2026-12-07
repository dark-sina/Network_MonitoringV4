"""app4.tabs.tab_settings — settings, remote web panel and the app guide."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from app4 import __version__
from app4 import settings as settings_mod, webremote
from app4.strings import tr
from app4.ui_common import card, scroll_page

# Sidebar groups, repeated here so the guide mirrors the real navigation.
_GUIDE_GROUPS: list[tuple[str, list[tuple[str, str]]]] = [
    ("group_monitor", [("dashboard", "📊"), ("nav_ping", "🎯"),
                       ("nav_uptime", "📈"),
                       ("nav_processes", "🖥"), ("nav_history", "🗂")]),
    ("group_tools", [("nav_wifi", "📶"), ("nav_dns", "🌐"),
                     ("nav_dnsset", "🧭"), ("nav_vpn", "🔒"),
                     ("nav_ipscan", "🛰"),
                     ("nav_portscan", "🔌"), ("nav_geoip", "🌍"),
                     ("nav_speedtest", "⚡"), ("nav_capture", "📡"),
                     ("nav_diag", "🩺"), ("nav_netmon", "🍜")]),
    ("group_boost", [("nav_game", "🎮"), ("nav_firewall", "🛡"),
                     ("nav_security", "🔐"), ("nav_automation", "🤖")]),
    ("group_app", [("notifications", "🔔"), ("nav_help", "❓"),
                   ("settings", "⚙"), ("about", "ℹ")]),
]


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
        self.remote_chk.toggled.connect(self._on_enable_toggled)
        rform.addRow("", self.remote_chk)

        # Off by default: exposing the panel beyond this PC is a deliberate
        # choice, not a side effect of turning the server on.
        self.remote_lan_chk = QCheckBox(t("remote_lan"))
        self.remote_lan_chk.setChecked(
            bool(self._remote_cfg().get("allow_lan", False)))
        rform.addRow("", self.remote_lan_chk)
        lan_hint = QLabel(t("remote_lan_hint") + " " + t("remote_lan_warning"))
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
        self.remote_apply = QPushButton(t("remote_on"))
        self.remote_apply.setObjectName("Primary")
        self.remote_apply.clicked.connect(self._apply_remote)
        self.remote_copy = QPushButton(t("remote_copy"))
        self.remote_copy.clicked.connect(self._copy_url)
        self.remote_fw_btn = QPushButton(t("remote_fw"))
        self.remote_fw_btn.clicked.connect(self._add_fw_rule)
        btn_row.addWidget(self.remote_apply)
        btn_row.addWidget(self.remote_copy)
        btn_row.addWidget(self.remote_fw_btn)
        btn_row.addStretch(1)
        rl.addLayout(btn_row)

        auto_hint = QLabel(t("remote_auto") + " " + t("remote_fw_hint"))
        auto_hint.setObjectName("Muted")
        auto_hint.setWordWrap(True)
        rl.addWidget(auto_hint)
        v.addWidget(rc)
        v.addStretch(1)

        self._refresh_remote_labels()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── remote access helpers ────────────────────────────────────────
    def _remote_cfg(self) -> dict:
        return self.main.settings.setdefault("remote", {})

    def _on_enable_toggled(self, checked: bool):
        """The checkbox only records intent; the button applies it."""
        if not checked and webremote.is_running():
            webremote.stop()
            self._remote_cfg()["enabled"] = False
            settings_mod.save_settings(self.main.settings)
            self._refresh_remote_labels()

    def _refresh_remote_labels(self):
        t = lambda k: tr(self.main.lang, k)
        running = webremote.is_running()
        self.remote_apply.setText(t("remote_off") if running
                                  else t("remote_on"))
        self.remote_copy.setEnabled(running)
        if running:
            self.remote_urls.setText(
                t("remote_running_msg") + "  " + "   ·   ".join(
                    webremote.urls()))
            self.remote_status.setText(
                "🟢 " + t("remote_start_ok").format(
                    port=webremote.bound_port()))
        else:
            self.remote_urls.setText("")
            self.remote_status.setText("⚪ " + t("remote_stopped_msg"))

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
        """Start/stop the panel and ALWAYS report what really happened.

        The old handler did nothing when the “enable” checkbox was off (the
        button still said “start”), so pressing it looked broken. The button
        is now authoritative: pressing “start” enables and starts, pressing
        “stop” stops; every failure is shown instead of vanishing into a
        Qt exception.
        """
        t = lambda k: tr(self.main.lang, k)
        cfg = self._remote_cfg()
        cfg["port"] = int(self.port_spin.value())
        cfg["allow_lan"] = self.remote_lan_chk.isChecked()

        if webremote.is_running():
            webremote.stop()
            cfg["enabled"] = False
            self.remote_chk.setChecked(False)
            settings_mod.save_settings(self.main.settings)
            self._refresh_remote_labels()
            return

        if not (cfg.get("pin_salt") and cfg.get("pin_hash")):
            self.remote_chk.setChecked(False)
            self.remote_status.setText("⚠ " + t("remote_pin_needed"))
            QMessageBox.warning(self, t("app_title"), t("remote_pin_needed"))
            return

        bind = "0.0.0.0" if cfg["allow_lan"] else webremote.DEFAULT_BIND
        try:
            port = webremote.start(cfg["port"], self.main.settings, bind=bind)
        except Exception as exc:
            cfg["enabled"] = False
            self.remote_chk.setChecked(False)
            settings_mod.save_settings(self.main.settings)
            self.remote_status.setText(
                "❌ " + t("remote_port_busy").format(
                    port=cfg["port"], err=str(exc)[:80]))
            self._refresh_remote_labels()
            QMessageBox.warning(
                self, t("app_title"),
                t("remote_port_busy").format(port=cfg["port"],
                                             err=str(exc)[:120]))
            return
        cfg["enabled"] = True
        self.remote_chk.setChecked(True)
        settings_mod.save_settings(self.main.settings)
        self._refresh_remote_labels()
        self.remote_status.setText(
            "🟢 " + t("remote_start_ok").format(port=port))

    def _copy_url(self):
        t = lambda k: tr(self.main.lang, k)
        urls = webremote.urls() if webremote.is_running() else []
        if not urls:
            return
        QApplication.clipboard().setText(urls[-1])
        self.remote_status.setText("📋 " + t("remote_copied") + "  " + urls[-1])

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
            # apply_language() recreates every page, so engine work started
            # after it can be lost.
            eng = self.main.engine
            # A QThread object can linger after it has stopped (isRunning()
            # False) without being cleared; drop it and start a fresh one.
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
            # The web panel is independent of the engine but must survive a
            # settings save: make sure it is running when enabled.
            try:
                self.main.ensure_remote()
            except Exception:
                pass
            self.main.game_watcher.auto_boost = bool(s.get("auto_game_mode", True))
            self.main.apply_theme(s["theme"])
            self.main.apply_language(s["language"])
        else:
            QMessageBox.critical(self, t("app_title"), t("settings_error"))


class AboutTab(QWidget):
    """App guide: what the app is and what every section does."""

    def __init__(self, main):
        super().__init__()
        self.main = main
        self._items: list[tuple[str, QWidget]] = []
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(24, 24, 24, 24)
        v.setSpacing(14)

        # ── hero ──────────────────────────────────────────────────────
        hero, hl = card("")
        title = QLabel(f"📡 {t('app_title')}")
        title.setObjectName("H1")
        hl.addWidget(title)
        intro = QLabel(t("about_intro"))
        intro.setObjectName("Muted")
        intro.setWordWrap(True)
        hl.addWidget(intro)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        active = sum(len(items) for _g, items in _GUIDE_GROUPS)
        mode = t("guide_limited") if getattr(self.main, "restricted", False) \
            else t("guide_admin")
        for label, value in ((t("guide_ver"), f"v{__version__}"),
                             (t("guide_stats"), str(active)),
                             (t("guide_mode"), mode)):
            stats.addWidget(self._stat(label, value), 1)
        hl.addLayout(stats)
        v.addWidget(hero)

        # ── guide ─────────────────────────────────────────────────────
        guide, gl = card(t("guide_title"))
        hint = QLabel(t("guide_hint"))
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        gl.addWidget(hint)
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 " + t("guide_search"))
        self.search.textChanged.connect(self._filter)
        gl.addWidget(self.search)

        self._empty = QLabel(t("guide_none"))
        self._empty.setObjectName("Muted")
        self._empty.hide()
        gl.addWidget(self._empty)

        self._group_headers: list[tuple[QLabel, list[QWidget]]] = []
        for group_key, entries in _GUIDE_GROUPS:
            if getattr(self.main, "restricted", False):
                from app4 import privilege
                entries = [(k, i) for k, i in entries
                           if k not in privilege.ADMIN_ONLY_KEYS]
            if not entries:
                continue
            header = QLabel(t(group_key))
            header.setObjectName("NavGroup")
            gl.addWidget(header)
            group_items: list[QWidget] = []
            for nav_key, icon in entries:
                item = self._guide_item(nav_key, icon, t)
                gl.addWidget(item)
                group_items.append(item)
            self._group_headers.append((header, group_items))
        v.addWidget(guide)
        v.addStretch(1)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── helpers ───────────────────────────────────────────────────────
    @staticmethod
    def _stat(label: str, value: str) -> QWidget:
        box = QFrame(objectName="Stat")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(2)
        val = QLabel(value)
        val.setObjectName("H2")
        cap = QLabel(label)
        cap.setObjectName("Muted")
        cap.setWordWrap(True)
        lay.addWidget(val)
        lay.addWidget(cap)
        return box

    def _guide_item(self, nav_key: str, icon: str, t) -> QWidget:
        item = QFrame(objectName="GuideItem")
        h = QHBoxLayout(item)
        h.setContentsMargins(12, 10, 12, 10)
        h.setSpacing(12)

        glyph = QLabel(icon)
        glyph.setObjectName("Glyph")
        glyph.setFixedWidth(36)
        glyph.setAlignment(Qt.AlignCenter)
        h.addWidget(glyph)

        text = QVBoxLayout()
        text.setSpacing(2)
        name = QLabel(t(nav_key))
        name.setObjectName("H3")
        body = QLabel(t(f"guide_{nav_key}_d"))
        body.setObjectName("Muted")
        body.setWordWrap(True)
        text.addWidget(name)
        text.addWidget(body)
        h.addLayout(text, 1)

        go = QPushButton("↗ " + t("guide_open"))
        go.setCursor(Qt.PointingHandCursor)
        go.clicked.connect(lambda _=False, k=nav_key: self.main.goto(k))
        h.addWidget(go, 0, Qt.AlignTop)

        self._items.append((f"{t(nav_key)} {t(f'guide_{nav_key}_d')}".lower(),
                            item))
        return item

    def _filter(self, text: str):
        q = (text or "").strip().lower()
        shown = 0
        for hay, item in self._items:
            ok = not q or q in hay
            item.setVisible(ok)
            shown += 1 if ok else 0
        for header, group_items in self._group_headers:
            header.setVisible(any(w.isVisible() for w in group_items)
                              if q else True)
        self._empty.setVisible(shown == 0)

