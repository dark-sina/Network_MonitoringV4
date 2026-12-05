"""app4.tabs.tab_automation — visual rule builder (request #5).

"WHEN [trigger] … THEN [action]" rows with dynamic fields per trigger
kind. Rules persist in settings["auto_rules_v2"] and are evaluated live
by app4.automation.AutomationEngine.

Out-of-the-box presets load automatically on first open (idempotent by
name): Gaming Shield, Bandwidth Auto-Throttle, Security Quarantine.

The quarantine card surfaces engine security events with an inline
one-click "🛡 Block in Firewall" button per finding.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from app4 import settings as settings_mod
from app4.automation import PRESET_PROFILES
from app4.strings import tr
from app4.ui_common import card, row_card, scroll_page

TRIGGERS = ["cpu", "ram", "latency", "latency_gaming", "game_launch",
            "ssid_change", "timer", "foreign_bandwidth", "gaming_active"]
TRIGGER_LABELS = {
    "cpu": "🧠 CPU بالاتر از", "ram": "💾 RAM بالاتر از",
    "latency": "📶 پینگ بالاتر از",
    "latency_gaming": "📶 پینگ بالای ۸۰ms حین بازی",
    "game_launch": "🎮 وقتی بازی (لیست سفید) اجرا شد",
    "ssid_change": "📶 وقتی شبکه وای‌فای عوض شد", "timer": "⏰ هر روز ساعت",
    "foreign_bandwidth": "🚨 اتصال خارجی پرترافیک (Mbps)",
    "gaming_active": "🎮 وقتی جلسه بازی فعال شد",
}
ACTIONS = ["notify", "game_boost_ultimate", "game_boost", "trim_ram",
           "flush_dns", "stealth_on", "stealth_off", "power_ultimate",
           "power_high", "suspend_updaters", "throttle_background"]
ACTION_LABELS = {
    "notify": "🔔 اعلان بفرست",
    "game_boost_ultimate": "🚀 بوست کامل + پلن Ultimate",
    "game_boost": "🎮 Game Boost کامل",
    "trim_ram": "🧹 پاک‌سازی RAM", "flush_dns": "🌐 پاک‌سازی کش DNS",
    "stealth_on": "🛡 Stealth روشن", "stealth_off": "🛡 Stealth خاموش",
    "power_ultimate": "⚡ پلن Ultimate Performance",
    "power_high": "⚡ پلن High Performance",
    "suspend_updaters": "⏸ تعلیق آپدیترهای پس‌زمینه",
    "throttle_background": "📉 محدودکردن پهنای‌باند پس‌زمینه",
}


class AutomationTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()
        self._load_presets_first_run()
        self._load()
        if getattr(main, "automation", None):
            main.automation.fired.connect(self._fired)
            main.automation.quarantine.connect(self._quarantined)

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        # builder card — WHEN … THEN …
        bc, bl = card(t("auto_builder"))
        row1 = QHBoxLayout()
        self.when_combo = QComboBox()
        for k in TRIGGERS:
            self.when_combo.addItem(TRIGGER_LABELS[k], k)
        self.when_combo.currentIndexChanged.connect(self._sync_value_field)
        self.value_edit = QLineEdit("90")
        self.value_unit = QLabel("%")
        self.value_time = QLineEdit("08:00")
        self.value_time.setVisible(False)
        row1.addWidget(QLabel("🔹 WHEN"))
        row1.addWidget(self.when_combo)
        row1.addWidget(self.value_edit)
        row1.addWidget(self.value_time)
        row1.addWidget(self.value_unit)
        row1.addStretch(1)
        bl.addLayout(row1)

        row2 = QHBoxLayout()
        self.then_combo = QComboBox()
        for k in ACTIONS:
            self.then_combo.addItem(ACTION_LABELS[k], k)
        add = QPushButton("➕ " + t("add"))
        add.setObjectName("Primary")
        add.clicked.connect(self._add_rule)
        row2.addWidget(QLabel("🔸 THEN"))
        row2.addWidget(self.then_combo, 1)
        row2.addWidget(add)
        bl.addLayout(row2)
        v.addWidget(bc)

        # rules list
        rc, rl = card(t("auto_rules"))
        self.rules_list = QListWidget()
        self.rules_list.itemChanged.connect(self._toggle_rule)
        rl.addWidget(self.rules_list, 1)
        rl_row = QHBoxLayout()
        presets_btn = QPushButton("📦 " + t("auto_presets"))
        presets_btn.setToolTip(t("auto_presets_tip"))
        presets_btn.clicked.connect(self._load_presets)
        rm = QPushButton(t("auto_remove"))
        rm.setObjectName("Danger")
        rm.clicked.connect(self._remove_rule)
        rl_row.addWidget(presets_btn)
        rl_row.addStretch(1)
        rl_row.addWidget(rm)
        rl.addLayout(rl_row)
        v.addWidget(rc, 1)

        # quarantine card (request #5: inline one-click firewall block)
        qc, ql = card(t("auto_quarantine"))
        self.quar_list = QListWidget()
        self.quar_list.setMaximumHeight(120)
        ql.addWidget(self.quar_list)
        qrow = QHBoxLayout()
        block_btn = QPushButton("🛡 " + t("auto_block_fw"))
        block_btn.setObjectName("Danger")
        block_btn.clicked.connect(self._block_in_firewall)
        clear_q = QPushButton(t("auto_quar_clear"))
        clear_q.clicked.connect(lambda: self.quar_list.clear())
        qrow.addWidget(block_btn)
        qrow.addStretch(1)
        qrow.addWidget(clear_q)
        ql.addLayout(qrow)
        v.addWidget(qc)

        # live log
        lc, ll = card(t("auto_log"))
        self.log = QLabel("—")
        self.log.setObjectName("Muted")
        self.log.setWordWrap(True)
        ll.addWidget(self.log)
        v.addWidget(lc)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── dynamic field per trigger ────────────────────────────────────────
    def _sync_value_field(self):
        kind = self.when_combo.currentData()
        needs_value = kind in ("cpu", "ram", "latency", "latency_gaming",
                               "foreign_bandwidth")
        self.value_edit.setVisible(needs_value)
        default = {"foreign_bandwidth": "8", "latency_gaming": "80",
                   "latency": "150"}.get(kind, "90")
        self.value_edit.setText(default)
        self.value_unit.setText(
            "Mbps" if kind == "foreign_bandwidth"
            else ("ms" if kind in ("latency", "latency_gaming") else "%"))
        self.value_time.setVisible(kind == "timer")

    # ── persistence ───────────────────────────────────────────────────────
    def _rules(self) -> list[dict]:
        return self.main.settings.setdefault("auto_rules_v2", [])

    def _load_presets_first_run(self):
        """Load the 3 out-of-the-box rules on first open (idempotent)."""
        existing = {r.get("name") for r in self._rules()}
        added = False
        for preset in PRESET_PROFILES:
            if preset["name"] not in existing:
                self._rules().append(dict(preset))
                added = True
        if added:
            settings_mod.save_settings(self.main.settings)

    def _load(self):
        self.rules_list.blockSignals(True)
        self.rules_list.clear()
        for r in self._rules():
            item = QListWidgetItem(self._describe(r))
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if r.get("enabled", True)
                               else Qt.Unchecked)
            item.setData(Qt.UserRole, r)
            self.rules_list.addItem(item)
        self.rules_list.blockSignals(False)

    @staticmethod
    def _describe(r: dict) -> str:
        trig = r["trigger"]
        kind = trig.get("kind")
        if kind in ("cpu", "ram", "latency", "latency_gaming",
                    "foreign_bandwidth"):
            unit = ("Mbps" if kind == "foreign_bandwidth"
                    else "ms" if kind in ("latency", "latency_gaming")
                    else "%")
            cond = (f"{TRIGGER_LABELS.get(kind, kind)} "
                    f"{trig.get('value', 90)}{unit}")
        elif kind == "timer":
            cond = f"{TRIGGER_LABELS[kind]} {trig.get('time', '08:00')}"
        else:
            cond = TRIGGER_LABELS.get(kind, kind)
        return f"{cond}  →  {ACTION_LABELS.get(r['action']['kind'], '?')}"

    def _load_presets(self):
        """Add the out-of-the-box profiles (idempotent by rule name)."""
        existing = {r.get("name") for r in self._rules()}
        added = 0
        for preset in PRESET_PROFILES:
            if preset["name"] in existing:
                continue
            self._rules().append(dict(preset))
            added += 1
        settings_mod.save_settings(self.main.settings)
        self._load()
        if added:
            self.log.setText(f"📦 {added} preset(s) added\n"
                             + self.log.text()[:600])

    def _add_rule(self):
        t = lambda k: tr(self.main.lang, k)
        kind = self.when_combo.currentData()
        rule = {"name": f"{kind}-{len(self._rules()) + 1}",
                "enabled": True,
                "trigger": {"kind": kind},
                "action": {"kind": self.then_combo.currentData()}}
        if kind in ("cpu", "ram", "latency", "latency_gaming",
                    "foreign_bandwidth"):
            try:
                rule["trigger"]["value"] = float(self.value_edit.text())
            except ValueError:
                QMessageBox.information(self, t("app_title"),
                                        t("form_incomplete"))
                return
        elif kind == "timer":
            rule["trigger"]["time"] = (self.value_time.text().strip()
                                       or "08:00")
        self._rules().append(rule)
        settings_mod.save_settings(self.main.settings)
        self._load()

    def _remove_rule(self):
        row = self.rules_list.currentRow()
        rules = self._rules()
        if 0 <= row < len(rules):
            rules.pop(row)
            settings_mod.save_settings(self.main.settings)
            self._load()

    def _toggle_rule(self, item):
        row = self.rules_list.row(item)
        rules = self._rules()
        if 0 <= row < len(rules):
            rules[row]["enabled"] = (item.checkState() == Qt.Checked)
            settings_mod.save_settings(self.main.settings)

    def _fired(self, name: str, msg: str):
        import datetime
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self.log.setText(f"[{stamp}] ⚡ {name}: {msg}\n"
                         + self.log.text()[:600])

    # ── quarantine (request #5: one-click firewall block) ─────────────────
    def _quarantined(self, rule_name: str, exe: str, pid: int, detail: str):
        import datetime
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        item = QListWidgetItem(f"[{stamp}] 🚨 {detail}")
        item.setData(Qt.UserRole, exe)
        self.quar_list.insertItem(0, item)
        while self.quar_list.count() > 8:
            self.quar_list.takeItem(self.quar_list.count() - 1)
        self.log.setText(f"[{stamp}] 🚨 {rule_name}: {detail}\n"
                         + self.log.text()[:600])

    def _block_in_firewall(self):
        t = lambda k: tr(self.main.lang, k)
        item = self.quar_list.currentItem()
        if item is None:
            return
        exe = item.data(Qt.UserRole) or ""
        if not exe or exe == "?":
            return
        from app4 import firewall_controller as fw
        name = "quarantine-" + (exe.replace("\\", "/").rsplit("/", 1)[-1]
                                .lower())[:60]
        import datetime
        ok, msg = fw.add_rule(name, exe=exe, port="", protocol="both",
                              direction="out", action="block")
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        if ok:
            item.setText("🛡 " + t("auto_blocked") + " — " + item.text())
            self.log.setText(f"[{stamp}] 🛡 {name}: {msg}\n"
                             + self.log.text()[:600])
        else:
            QMessageBox.warning(self, t("app_title"), msg or t("fw_admin_required"))
