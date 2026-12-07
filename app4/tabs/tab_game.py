"""app4.tabs.tab_game — advanced Game Boost & Gaming QoS (request #4).

* Universal discovery: running apps (psutil) + installed apps (uninstall
  registry) in one searchable picker → any exe can be added to the
  "Boosted Games / Priority Apps" registry, not only known games.
* Priority registry persisted in settings["game_whitelist"] rows of
  [exe, cpu_tier, io_tier, kbps] with granular CPU tiers (Realtime /
  High / Above Normal / Normal) and I/O tiers.
* One-click bundles: full boost (power + RAM + priority + NetQosPolicy
  network priority), RAM trim, power plan switching, background
  deprioritization, pause/resume safe services, per-app throttle and
  background-wide throttle while gaming.
"""
import os

import psutil
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from app4 import game_boost as gb
from app4.strings import tr
from app4.ui_common import card, scroll_page


class GameDetectWorker(QThread):
    done = Signal(list)

    def run(self):
        self.done.emit(gb.detect_games())


class InstalledScanWorker(QThread):
    done = Signal(list)   # [(display_name, exe_path)]

    def run(self):
        self.done.emit(self._scan_installed())

    def _scan_installed(self) -> list[tuple[str, str]]:
        found: dict[str, str] = {}
        # 1) Start-Menu shortcuts point at installed exes
        roots = [
            os.path.join(os.environ.get("PROGRAMDATA", ""),
                         "Microsoft", "Windows", "Start Menu", "Programs"),
            os.path.join(os.environ.get("APPDATA", ""),
                         "Microsoft", "Windows", "Start Menu", "Programs"),
        ]
        for root in roots:
            for dirpath, _, files in os.walk(root):
                for f in files:
                    if not f.lower().endswith(".lnk"):
                        continue
                    name = os.path.splitext(f)[0]
                    if name.lower() not in gb.KNOWN_GAME_PROCESSES \
                            and "game" not in f.lower():
                        continue
                    path = self._resolve_lnk(os.path.join(dirpath, f))
                    if path and os.path.isfile(path):
                        found.setdefault(name, path)
        # 2) uninstall-registry catalog (request #4: universal discovery)
        for name, exe in gb.list_installed_apps():
            found.setdefault(name, exe)
        return sorted(found.items())

    @staticmethod
    def _resolve_lnk(lnk_path: str) -> str:
        """Best-effort local target extraction from a .lnk (no COM)."""
        try:
            with open(lnk_path, "rb") as fh:
                data = fh.read()
            text = data.decode("utf-16-le", "ignore")
            import re
            m = re.search(r"[A-Za-z]:\\\\[^<>:\"|?*\x00-\x1f]+\.exe",
                          text, re.IGNORECASE)
            if m:
                return m.group(0)
            m = re.search(r"[A-Za-z]:\\[^<>:\"|?*\x00-\x1f]+\.exe",
                          text, re.IGNORECASE)
            return m.group(0) if m else ""
        except Exception:
            return ""


def _row(*widgets) -> QHBoxLayout:
    """A left-packed horizontal row (kept small so tabs stay within a page)."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    for w in widgets:
        row.addWidget(w, 0)
    row.addStretch(1)
    return row


def _dedupe_by_exe(rows, sum_ram: bool = False) -> list[tuple[str, str, float]]:
    """Collapse (name, exe, ram) rows to one per executable path.

    Windows paths are case-insensitive, so the key is normcased+absolute;
    ``sum_ram`` adds the memory of sibling processes instead of keeping the
    first one (a browser with ten helpers really does use that much).
    """
    merged: dict[str, list] = {}
    for name, exe, ram in rows:
        key = os.path.normcase(os.path.abspath(exe))
        if key in merged:
            if sum_ram:
                merged[key][2] += ram
            continue
        merged[key] = [name or os.path.basename(exe), exe, ram]
    out = [(n, e, r) for n, e, r in merged.values()]
    out.sort(key=lambda row: row[2], reverse=True)
    return out


class RunningAppsWorker(QThread):
    done = Signal(list)   # [{name, exe, pid, ram_mb}]

    def run(self):
        self.done.emit(gb.list_running_apps())


class ActionWorker(QThread):
    done = Signal(bool, str)
    extra = Signal(object)     # list of stopped services etc.

    def __init__(self, kind: str, arg=None, parent=None):
        super().__init__(parent)
        self.kind, self.arg = kind, arg

    def run(self):
        ok, msg = False, ""
        extra = None
        try:
            if self.kind == "full":
                report = gb.full_boost(self.arg)
                ok = bool(report.get("ok"))
                msg = " | ".join(f"{k}:{'OK' if step_ok else 'FAIL'}"
                                 for k, step_ok, _detail
                                 in report.get("steps", []))
            elif self.kind == "trim":
                ok, msg = gb.trim_ram()
            elif self.kind == "power":
                ok, msg = gb.set_high_power()
            elif self.kind == "ultimate":
                ok, msg = gb.set_ultimate_power()
            elif self.kind == "cpu":
                ok, msg = gb.boost_priority(self.arg)
            elif self.kind == "priority":      # granular (cpu, io)
                exe, cpu_t, io_t = self.arg
                ok, msg = gb.set_priority(exe, cpu_t, io_t)
            elif self.kind == "netprio":
                ok, msg = gb.enable_network_priority(self.arg)
            elif self.kind == "netprio_off":
                ok, msg = gb.disable_network_priority()
            elif self.kind == "pause":
                ok, stopped = gb.pause_services()
                extra = stopped
                ok, msg = bool(stopped), f"paused: {', '.join(stopped) or 'none'}"
            elif self.kind == "resume":
                ok, msg = gb.resume_services(self.arg or [])
            elif self.kind == "deprioritize":
                ok, msg = gb.deprioritize_background()
            elif self.kind == "throttle":      # (exe, kbps, direction)
                ok, msg = gb.set_bandwidth_limit(self.arg[0], self.arg[1],
                                                 self.arg[2])
            elif self.kind == "throttle_bg":   # background-wide cap
                ok, msg = gb.throttle_background_apps(self.arg)
            elif self.kind == "throttle_off":
                ok, msg = gb.clear_bandwidth_limit()
        except Exception as exc:
            ok, msg = False, str(exc)
        self.done.emit(ok, msg)
        if extra is not None:
            self.extra.emit(extra)


class GameBoostTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._workers: list[QThread] = []
        self._stopped_services: list[str] = []
        self._catalog: list[tuple[str, str, float]] = []   # (name, exe, ram)
        self._build()
        self._scan()
        self._load_whitelist()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        # bundle / status card
        # Two rows, not one: hint + five long Persian button labels needed
        # ~1200px in a single row, which pushed the whole page past the
        # viewport and clipped the left edge in RTL.
        bundle = QFrame(objectName="Card")
        bv = QVBoxLayout(bundle)
        bv.setContentsMargins(16, 12, 16, 12)
        bv.setSpacing(10)
        self.status = QLabel(t("gb_hint"))
        self.status.setObjectName("Muted")
        # The hint is a full sentence; without wrapping its minimum width pushes
        # the whole page wider than the viewport and the left edge gets clipped.
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(160)
        self.scan_btn = QPushButton("🎮 " + t("gb_scan"))
        self.scan_btn.setObjectName("Primary")
        self.scan_btn.clicked.connect(self._scan)
        inst = QPushButton("💿 " + t("gb_scan_installed"))
        inst.setToolTip(t("gb_scan_installed_tip"))
        inst.clicked.connect(self._scan_installed)
        trim = QPushButton("🧹 " + t("gb_trim"))
        trim.clicked.connect(lambda: self._spawn("trim"))
        power = QPushButton("⚡ " + t("gb_power"))
        power.clicked.connect(lambda: self._spawn("power"))
        full = QPushButton("🚀 " + t("gb_full"))
        full.setObjectName("Primary")
        full.clicked.connect(self._full_boost)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.addWidget(self.scan_btn, 0)
        bottom.addWidget(full, 0)
        bottom.addStretch(1)
        bv.addWidget(self.status)
        bv.addLayout(bottom)
        bv.addLayout(_row(inst, trim, power))
        v.addWidget(bundle)

        # running games table + actions
        card1, cl = card(t("gb_running"))
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [t("gb_game"), "PID", "EXE", t("gb_tier"), t("gb_cpu_prio")])
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setWordWrap(False)
        cl.addWidget(self.table)

        # Two lines on purpose: ten controls in one row needed ~1160 px, so at
        # 1280x860 the row (and the page) overflowed and clipped in RTL.
        actions = QHBoxLayout()
        tier_lbl = QLabel(t("gb_tier") + ":")
        self.tier_box = QComboBox()
        for label, val in (("Realtime", "realtime"),
                           ("High", "high"),
                           ("Above Normal", "above_normal"),
                           ("Normal", "normal")):
            self.tier_box.addItem(label, val)
        io_lbl = QLabel("I/O:")
        self.io_box = QComboBox()
        for label, val in (("—", ""), ("Realtime", "realtime"),
                           ("High", "high"), ("Normal", "normal"),
                           ("Low", "low"), ("Idle", "idle")):
            self.io_box.addItem(label, val)
        boost1 = QPushButton("🚀 " + t("gb_boost_sel"))
        boost1.clicked.connect(self._boost_selected)
        wl_btn = QPushButton("⭐ " + t("gb_whitelist_add"))
        wl_btn.setToolTip(t("gb_whitelist_tip"))
        wl_btn.clicked.connect(self._whitelist_selected)
        throttle_lbl = QLabel(t("gb_throttle") + " (Kbps):")
        self.throttle_in = QLineEdit()
        self.throttle_in.setPlaceholderText("2048")
        self.throttle_in.setFixedWidth(80)
        self.throttle_in.setToolTip(t("gb_throttle_tip"))
        throttle_btn = QPushButton("⛔ " + t("gb_throttle_apply"))
        throttle_btn.clicked.connect(self._apply_throttle)
        deprio_btn = QPushButton("📉 " + t("gb_deprio_bg"))
        deprio_btn.setToolTip(t("gb_deprio_tip"))
        deprio_btn.clicked.connect(lambda: self._spawn("deprioritize"))
        for w in (tier_lbl, self.tier_box, io_lbl, self.io_box, boost1,
                  wl_btn):
            actions.addWidget(w)
        actions.addStretch(1)
        cl.addLayout(actions)

        actions2 = QHBoxLayout()
        for w in (throttle_lbl, self.throttle_in, throttle_btn, deprio_btn):
            actions2.addWidget(w)
        actions2.addStretch(1)
        cl.addLayout(actions2)
        v.addWidget(card1, 2)

        # universal app picker (request #4)
        pick, pl = card(t("gb_picker"))
        prow = QHBoxLayout()
        self.pick_search = QLineEdit()
        self.pick_search.setPlaceholderText(t("gb_picker_search"))
        self.pick_search.textChanged.connect(self._filter_catalog)
        self.pick_src = QComboBox()
        self.pick_src.addItem("🌐 " + t("gb_picker_running"), "running")
        self.pick_src.addItem("💿 " + t("gb_picker_installed"), "installed")
        self.pick_src.currentIndexChanged.connect(self._filter_catalog)
        self.catalog_table = QTableWidget(0, 3)
        self.catalog_table.setHorizontalHeaderLabels(
            [t("gb_game"), "EXE", "RAM"])
        self.catalog_table.verticalHeader().setVisible(False)
        chdr = self.catalog_table.horizontalHeader()
        chdr.setSectionResizeMode(0, QHeaderView.Stretch)
        chdr.setSectionResizeMode(1, QHeaderView.Stretch)
        self.catalog_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.catalog_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.catalog_table.setWordWrap(False)
        self.catalog_table.verticalHeader().setDefaultSectionSize(34)
        self.catalog_table.setMinimumHeight(420)
        self.catalog_table.horizontalHeader().setStretchLastSection(True)
        prow.addWidget(self.pick_search, 1)
        prow.addWidget(self.pick_src)
        pl.addLayout(prow)
        pl.addWidget(self.catalog_table, 1)
        prow2 = QHBoxLayout()
        add_pick = QPushButton("⭐ " + t("gb_pick_add"))
        add_pick.setObjectName("Primary")
        add_pick.clicked.connect(self._add_from_picker)
        bg_lbl = QLabel(t("gb_bg_throttle"))
        self.bg_kbps = QLineEdit("1024")
        self.bg_kbps.setFixedWidth(80)
        self.bg_kbps.setToolTip(t("gb_throttle_tip"))
        bg_btn = QPushButton("📉 " + t("gb_bg_apply"))
        bg_btn.clicked.connect(self._throttle_background)
        self._pick_exe = QLineEdit()          # fallback manual entry
        self._pick_exe.setPlaceholderText(t("gb_pick_manual"))
        prow2.addWidget(add_pick)
        prow2.addWidget(self._pick_exe, 1)
        prow2.addWidget(bg_lbl)
        prow2.addWidget(self.bg_kbps)
        prow2.addWidget(bg_btn)
        pl.addLayout(prow2)
        v.addWidget(pick, 2)

        # whitelist card
        card2, wl = card(t("gb_whitelist"))
        self.wl_table = QTableWidget(0, 4)
        self.wl_table.setHorizontalHeaderLabels(
            [t("gb_game"), t("gb_tier"), "I/O", "Kbps"])
        self.wl_table.verticalHeader().setVisible(False)
        self.wl_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.wl_table.setEditTriggers(QTableWidget.NoEditTriggers)
        wl.addWidget(self.wl_table)
        wl_row = QHBoxLayout()
        remove_wl = QPushButton("🗑 " + t("gb_whitelist_remove"))
        remove_wl.setObjectName("Danger")
        remove_wl.clicked.connect(self._remove_whitelist)
        pause_btn = QPushButton("⏸ " + t("gb_pause_services"))
        pause_btn.setToolTip(t("gb_pause_services_tip"))
        pause_btn.clicked.connect(self._pause_services)
        resume_btn = QPushButton("▶ " + t("gb_resume_services"))
        resume_btn.clicked.connect(self._resume_services)
        netoff = QPushButton("🛑 " + t("gb_netprio_off"))
        netoff.clicked.connect(lambda: self._spawn("netprio_off"))
        wl_row.addWidget(remove_wl)
        wl_row.addStretch(1)
        wl_row.addWidget(pause_btn)
        wl_row.addWidget(resume_btn)
        wl_row.addWidget(netoff)
        wl.addLayout(wl_row)
        v.addWidget(card2, 1)

        # Restricted mode (no UAC): these actions need admin and would only
        # fail with a Windows error dialog, so disable them up-front.
        if getattr(self.main, "restricted", False):
            for b in (full, trim, power, boost1, throttle_btn, add_pick,
                      bg_btn, pause_btn, resume_btn, netoff):
                b.setEnabled(False)
                b.setToolTip(t("admin_needed"))
            note = QLabel("🔒 " + t("admin_needed"))
            note.setObjectName("Muted")
            v.insertWidget(0, note)      # top of the page, not below the fold

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── helpers ───────────────────────────────────────────────────────────
    def _spawn(self, kind: str, arg=None):
        self.status.setText("⏳ …")
        w = ActionWorker(kind, arg)
        w.done.connect(self._action_done)
        w.extra.connect(self._services_stopped)
        self._workers.append(w)
        w.finished.connect(lambda w=w: self._drop_worker(w))
        w.start()

    def _drop_worker(self, w):
        """Forget a finished QThread (the old list grew for the whole run)."""
        try:
            self._workers.remove(w)
        except ValueError:
            pass
        w.deleteLater()

    def _action_done(self, ok: bool, msg: str):
        self.status.setText(("✅ " if ok else "❌ ") + msg[:120])

    def _services_stopped(self, stopped):
        self._stopped_services = list(stopped or [])

    def _selected_exe(self) -> str:
        row = self.table.currentRow()
        if row < 0:
            return ""
        return self.table.item(row, 2).text() if self.table.item(row, 2) else ""

    # ── scanning ──────────────────────────────────────────────────────────
    def _scan(self):
        self.status.setText("⏳ …")
        w = GameDetectWorker()
        w.done.connect(self._games)
        self._workers.append(w)
        w.finished.connect(lambda w=w: self._drop_worker(w))
        w.start()
        ra = RunningAppsWorker()
        ra.done.connect(self._running_catalog)
        self._workers.append(ra)
        ra.finished.connect(lambda r=ra: self._drop_worker(r))
        ra.start()

    def _scan_installed(self):
        self.status.setText("⏳ …")
        w = InstalledScanWorker()
        w.done.connect(self._installed)
        self._workers.append(w)
        w.finished.connect(lambda w=w: self._drop_worker(w))
        w.start()

    def _installed(self, items):
        t = lambda k: tr(self.main.lang, k)
        # One row per executable: several start-menu entries can point at the
        # same exe, and duplicates made the picker look broken.
        self._catalog = _dedupe_by_exe([(n, e, 0.0) for n, e in items])
        if not items:
            self.status.setText("😴 " + t("gb_nogame"))
            return
        self.pick_src.setCurrentIndex(1)      # jump to installed view
        names = ", ".join(n for n, _ in items[:5])
        more = f" +{len(items) - 5}" if len(items) > 5 else ""
        self.status.setText(f"💿 {len(items)}: {names}{more}")

    def _running_catalog(self, rows):
        t = lambda k: tr(self.main.lang, k)
        # gb.list_running_apps() returns one row per PROCESS, so Spotify with
        # three helpers appeared three times. Collapse to one row per exe and
        # sum the memory, which is the number the user cares about.
        merged: list[tuple[str, str, float]] = []
        for r in rows:
            exe = (r.get("exe") or "").strip()
            if not exe:
                continue
            merged.append((r.get("name") or os.path.basename(exe), exe,
                           float(r.get("ram_mb") or 0.0)))
        self._running_rows = _dedupe_by_exe(merged, sum_ram=True)
        if self.pick_src.currentIndex() == 0:
            self._filter_catalog()

    def _filter_catalog(self):
        src = self.pick_src.currentData() or "running"
        query = self.pick_search.text().lower().strip()
        items: list[tuple[str, str]] = []
        if src == "installed":
            items = list(self._catalog)
        else:
            items = list(getattr(self, "_running_rows", []))
        if query:
            items = [(n, e, r) for (n, e, r) in items
                     if query in n.lower() or query in e.lower()]
        self.catalog_table.setRowCount(0)
        for name, exe, ram_mb in items[:200]:
            r = self.catalog_table.rowCount()
            self.catalog_table.insertRow(r)
            self.catalog_table.setItem(r, 0, QTableWidgetItem(name))
            self.catalog_table.setItem(r, 1, QTableWidgetItem(exe))
            # LRM-wrapped so the RTL layout keeps "2,581 MB", not "MB 2,581".
            ram_txt = f"\u202a{ram_mb:,.0f} MB\u202c" if ram_mb else "—"
            self.catalog_table.setItem(r, 2, QTableWidgetItem(ram_txt))

    def _pick_exe_from_catalog(self) -> str:
        row = self.catalog_table.currentRow()
        if row >= 0:
            it = self.catalog_table.item(row, 1)
            if it:
                return it.text()
        manual = self._pick_exe.text().strip()
        if manual and os.path.isfile(manual):
            return manual
        return ""

    def _add_from_picker(self):
        t = lambda k: tr(self.main.lang, k)
        exe = self._pick_exe_from_catalog()
        if not exe:
            QMessageBox.information(self, t("app_title"), t("gb_pick_first"))
            return
        cpu_t = self.tier_box.currentData() or "high"
        io_t = self.io_box.currentData() or ""
        wl = self.main.settings.setdefault("game_whitelist", [])
        wl[:] = [row for row in wl if row[0] != exe]
        wl.append([exe, cpu_t, io_t, 0])
        self._save_whitelist()
        self._refresh_whitelist_table()
        self.status.setText(f"⭐ {os.path.basename(exe)} → {cpu_t}"
                            + (f" / I/O {io_t}" if io_t else ""))

    def _throttle_background(self):
        t = lambda k: tr(self.main.lang, k)
        try:
            kbps = int(self.bg_kbps.text().strip())
        except ValueError:
            self.status.setText("❌ Kbps?")
            return
        self._spawn("throttle_bg", kbps)

    def _games(self, games):
        t = lambda k: tr(self.main.lang, k)
        if not games:
            self.status.setText("😴 " + t("gb_nogame"))
        else:
            self.status.setText(f"🎮 {len(games)} " + t("gb_found"))
        wl = {row[0]: row for row in
              self.main.settings.get("game_whitelist", [])}
        self.table.setRowCount(len(games))
        for r, g in enumerate(games):
            reg = wl.get(g["exe"])
            tier = reg[1] if reg else "—"
            self.table.setItem(r, 0, QTableWidgetItem(g["name"]))
            self.table.setItem(r, 1, QTableWidgetItem(str(g["pid"])))
            self.table.setItem(r, 2, QTableWidgetItem(g["exe"]))
            self.table.setItem(r, 3, QTableWidgetItem(str(tier)))
            self.table.setItem(r, 4, QTableWidgetItem(
                gb.process_priority(int(g["pid"]))))

    # ── actions ───────────────────────────────────────────────────────────
    def _full_boost(self):
        t = lambda k: tr(self.main.lang, k)
        exe = self._selected_exe()
        if not exe:
            QMessageBox.information(self, t("app_title"), t("gb_pick_first"))
            return
        if QMessageBox.question(self, t("app_title"),
                                t("gb_full_confirm")) != QMessageBox.Yes:
            return
        self._spawn("full", exe)

    def _boost_selected(self):
        t = lambda k: tr(self.main.lang, k)
        exe = self._selected_exe()
        if not exe:
            QMessageBox.information(self, t("app_title"), t("gb_pick_first"))
            return
        cpu_t = self.tier_box.currentData() or "high"
        io_t = self.io_box.currentData() or ""
        self._spawn("priority", (exe, cpu_t, io_t))

    def _whitelist_selected(self):
        t = lambda k: tr(self.main.lang, k)
        exe = self._selected_exe()
        if not exe:
            QMessageBox.information(self, t("app_title"), t("gb_pick_first"))
            return
        cpu_t = self.tier_box.currentData() or "high"
        io_t = self.io_box.currentData() or ""
        wl = self.main.settings.setdefault("game_whitelist", [])
        wl[:] = [row for row in wl if row[0] != exe]
        wl.append([exe, cpu_t, io_t, 0])
        self._save_whitelist()
        self._refresh_whitelist_table()
        self.status.setText(f"⭐ {exe} → {cpu_t}")

    def _remove_whitelist(self):
        row = self.wl_table.currentRow()
        if row < 0:
            return
        exe = self.wl_table.item(row, 0).text()
        wl = self.main.settings.setdefault("game_whitelist", [])
        wl[:] = [r for r in wl if r[0] != exe]
        self._save_whitelist()
        self._refresh_whitelist_table()

    def _load_whitelist(self):
        self._refresh_whitelist_table()

    def _refresh_whitelist_table(self):
        self.wl_table.setRowCount(0)
        for row in self.main.settings.get("game_whitelist", []):
            exe = row[0]
            cpu_t = row[1] if len(row) > 1 else "high"
            io_t = row[2] if len(row) > 2 else ""
            r = self.wl_table.rowCount()
            self.wl_table.insertRow(r)
            self.wl_table.setItem(r, 0, QTableWidgetItem(exe))
            self.wl_table.setItem(r, 1, QTableWidgetItem(str(cpu_t)))
            self.wl_table.setItem(r, 2, QTableWidgetItem(str(io_t or "—")))
            self.wl_table.setItem(r, 3, QTableWidgetItem(str(row[3] if len(row) > 3 and row[3] else "—")))

    def _save_whitelist(self):
        from app4 import settings as settings_mod
        settings_mod.save_settings(self.main.settings)

    def _apply_throttle(self):
        t = lambda k: tr(self.main.lang, k)
        exe = self._selected_exe()
        if not exe:
            QMessageBox.information(self, t("app_title"), t("gb_pick_first"))
            return
        try:
            kbps = int(self.throttle_in.text().strip())
        except ValueError:
            self.status.setText("❌ Kbps?")
            return
        self._spawn("throttle", (exe, kbps, "both"))

    def _pause_services(self):
        t = lambda k: tr(self.main.lang, k)
        if QMessageBox.question(self, t("app_title"),
                                t("gb_pause_confirm")) != QMessageBox.Yes:
            return
        self._spawn("pause")

    def _resume_services(self):
        self._spawn("resume", self._stopped_services)
        self._stopped_services = []
