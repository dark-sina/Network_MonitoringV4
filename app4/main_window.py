"""app4.main_window — the V4 PySide6 main window (full rebuild).

Thin shell: grouped RTL sidebar + stacked pages + tray + engine wiring.
Every page lives in its own module under app4.tabs; engine, notifier and
tray are separate modules. The window owns no page logic itself.
"""
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QStackedWidget, QVBoxLayout, QWidget,
)

from app4 import __version__
from app4 import automation as automation_mod
from app4 import engine as engine_mod
from app4 import settings as settings_mod
from app4 import strings, theme, tray
from app4.onboarding import OnboardingOverlay


class _GuiRunner(QObject):
    """Execute a callable synchronously on the GUI thread from any thread.
    Used by the remote web panel so its HTTP threads can safely read the
    engine / notifications (queued signal → GUI thread → event wake)."""

    _call = Signal(object)

    def __init__(self):
        super().__init__()
        self._res = None
        self._ev = threading.Event()
        self._call.connect(self._run, Qt.QueuedConnection)

    def _run(self, fn):
        try:
            self._res = fn()
        except Exception as exc:
            self._res = exc
        self._ev.set()

    def exec(self, fn, timeout: float = 8.0):
        self._ev.clear()
        self._res = None
        self._call.emit(fn)
        if not self._ev.wait(timeout):
            return None
        return None if isinstance(self._res, Exception) else self._res


class MainWindow(QMainWindow):
    #: Minimum seconds between bandwidth history rows (see _record_history).
    HIST_WRITE_MIN_SEC = 5.0

    def __init__(self, settings: dict):
        super().__init__()
        self.settings = settings
        self.lang = settings.get("language", "fa")
        # Restricted mode (user chose "No" at the admin prompt): hide the
        # pages that need Windows admin rights, show everything else.
        self.restricted = bool(settings.get("_restricted", False))
        self.engine: engine_mod.MonitorEngine | None = None

        self._last_hist_write = 0.0

        # Shared SQLite history (same file as v3).
        try:
            from netmon.history_db import HistoryDB
            self.history = HistoryDB()
        except Exception:
            self.history = None

        # One source of truth for the version: app4.__version__.
        self.setWindowTitle(f"{self.T('app_title')} v{__version__}")
        # The GeoIP map draws raster tiles with QPainter — no QtWebEngine in
        # the process. (The old Chromium UA override here was the last import
        # that pulled the ~195 MB WebEngine runtime into every build.)
        # first-run interactive tour (request #10)
        QTimer.singleShot(1200, self._maybe_tour)
        # Below ~1100px wide the denser pages (Game Boost, Firewall) need a
        # horizontal scrollbar and their left edge is cut in RTL. Refusing to
        # shrink past what the layout needs is cheaper than redesigning six
        # toolbars, and 1366x768 is the smallest screen this app targets.
        self.setMinimumSize(1100, 700)
        self.resize(settings.get("window", {}).get("w", 1180),
                    settings.get("window", {}).get("h", 720))
        self.setLayoutDirection(Qt.RightToLeft if self.lang == "fa"
                                else Qt.LeftToRight)
        self.apply_theme(settings.get("theme", "dark"))
        self._tour: OnboardingOverlay | None = None

        self._build_layout()
        # uptime monitor: a QThread sampler plus per-minute rollups. Started
        # here (not in the tab) so it keeps sampling while other pages are
        # open and survives the language rebuild of the tab.
        try:
            from app4 import uptime
            self.uptime_store = uptime.UptimeStore()
            self.uptime_engine = uptime.UptimeEngine(
                self.uptime_store, uptime.targets_from_settings(settings))
            if settings.get("uptime_enabled", True):
                self.uptime_engine.start()
        except Exception:
            self.uptime_store = None
            self.uptime_engine = None

        self._build_pages()
        self._init_tray()
        self._init_game_watcher()
        self._init_remote()

        if settings.get("autostart_monitor", True):
            QTimer.singleShot(300, self.start_engine)
        # restore last tab
        last = settings.get("last_tab", "dashboard")
        idx = self.NAV_KEYS.index(last) if last in self.NAV_KEYS else 0
        self._nav(idx)

    # ── strings / theme / language ─────────────────────────────────────────
    def T(self, key: str) -> str:
        return strings.tr(self.lang, key)

    def apply_theme(self, name: str):
        """QSS + QPalette together — the fix for black/white flashing
        popups and dialogs (request #9)."""
        qss, palette = theme.build_qss_and_palette(name)
        app = QApplication.instance()
        if app:
            app.setPalette(palette)
        self.setStyleSheet(qss)

    def apply_language(self, lang: str):
        """Recreate the whole window shell on language switch (simplest,
        reliable way to retranslate every label)."""
        self.lang = lang
        self.settings["last_tab"] = self.NAV_KEYS[self.pages.currentIndex()]
        self._build_layout()
        self._build_pages()
        # Keep the engine status label in sync after a full shell rebuild.
        if self.engine and self.engine.isRunning():
            self.engine_status.setText("🟢 " + self.T("engine_on"))
        else:
            self.engine_status.setText("⚪ " + self.T("engine_off"))
        self._nav(self.NAV_KEYS.index(self.settings["last_tab"]))

    # ── layout: sidebar + pages ────────────────────────────────────────────
    def _build_layout(self):
        root = QWidget(objectName="Root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._sidebar())
        self.pages = QStackedWidget()
        outer.addWidget(self.pages, 1)

    def _sidebar(self) -> QWidget:
        side = QWidget(objectName="Sidebar")
        side.setMinimumWidth(272)          # room for long Persian labels
        side.setMaximumWidth(320)          # …but never a giant panel
        outer = QVBoxLayout(side)
        outer.setContentsMargins(12, 14, 12, 14)
        outer.setSpacing(5)

        logo = QLabel(f"📡 {self.T('app_title')}")
        logo.setObjectName("H1")
        outer.addWidget(logo)
        ver = QLabel(f"v{__version__} — Qt")
        ver.setObjectName("Muted")
        outer.addWidget(ver)
        outer.addSpacing(10)

        # Scrollable nav area: 22 buttons + 4 group headers can easily
        # exceed a short window (small laptops / scaled DPI) — the middle
        # section scrolls while the logo and the bottom status stay put.
        from PySide6.QtWidgets import QScrollArea
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        nav_holder = QWidget(objectName="Sidebar")
        lay = QVBoxLayout(nav_holder)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(5)
        scroll.setWidget(nav_holder)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll, 1)

        self.nav_btns: list[QPushButton] = []
        groups = [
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
        self.NAV_KEYS: list[str] = []
        from app4 import privilege
        for group_key, items in groups:
            header = QLabel(self.T(group_key))
            header.setObjectName("NavGroup")
            lay.addWidget(header)
            for key, icon in items:
                if self.restricted and key in privilege.ADMIN_ONLY_KEYS:
                    continue            # hidden in restricted mode
                idx = len(self.NAV_KEYS)
                btn = QPushButton(f"{icon}  {self.T(key)}")
                btn.setObjectName("Nav")
                btn.setCheckable(True)
                btn.setCursor(Qt.PointingHandCursor)
                btn.setMinimumHeight(36)   # comfortable touch/read height
                btn.clicked.connect(lambda _=False, i=idx: self._nav(i))
                lay.addWidget(btn)
                self.nav_btns.append(btn)
                self.NAV_KEYS.append(key)
        self.nav_btns[0].setChecked(True)

        # mode badge at the bottom of the sidebar (fixed, not scrolled)
        if self.restricted:
            badge = QLabel(privilege.restricted_banner_text(self.lang))
            badge.setObjectName("Muted")
            badge.setWordWrap(True)
            outer.addWidget(badge)
        else:
            badge = QLabel(privilege.admin_badge_text(self.lang))
            badge.setObjectName("Muted")
            outer.addWidget(badge)
        self.engine_status = QLabel(self.T("engine_off"))
        self.engine_status.setObjectName("Muted")
        outer.addWidget(self.engine_status)
        return side

    def _build_pages(self):
        from app4 import privilege
        from app4.tabs.tab_automation import AutomationTab
        from app4.tabs.tab_capture import CaptureTab
        from app4.tabs.tab_dashboard import DashboardTab
        from app4.tabs.tab_diag import DiagTab
        from app4.tabs.tab_dns import DnsTab
        from app4.tabs.tab_netmon import NetMonTab
        from app4.tabs.tab_dnsset import DnsSetTab
        from app4.tabs.tab_firewall import FirewallTab
        from app4.tabs.tab_game import GameBoostTab
        from app4.tabs.tab_geoip import GeoIpTab
        from app4.tabs.tab_help import HelpTab
        from app4.tabs.tab_history import HistoryTab
        from app4.tabs.tab_ipscan import IpScanTab
        from app4.tabs.tab_notifications import NotificationsTab
        from app4.tabs.tab_ping import PingTab
        from app4.tabs.tab_portscan import PortScanTab
        from app4.tabs.tab_processes import ProcessesTab
        from app4.tabs.tab_security import SecurityTab
        from app4.tabs.tab_settings import AboutTab, SettingsTab
        from app4.tabs.tab_speedtest import SpeedtestTab
        from app4.tabs.tab_uptime import UptimeTab
        from app4.tabs.tab_vpn import VpnTab
        from app4.tabs.tab_wifi import WifiTab

        # (nav_key, builder) — keys MUST match NAV_KEYS order; entries whose
        # key is in privilege.ADMIN_ONLY_KEYS are skipped in restricted mode.
        self.dashboard = DashboardTab(self)
        self.notifications = NotificationsTab(self)
        plan = [
            ("dashboard", lambda: self.dashboard),
            ("nav_ping", lambda: PingTab(self)),
            ("nav_uptime", lambda: UptimeTab(self)),
            ("nav_processes", lambda: ProcessesTab(self)),
            ("nav_history", lambda: HistoryTab(self)),
            ("nav_wifi", lambda: WifiTab(self)),
            ("nav_dns", lambda: DnsTab(self)),
            ("nav_dnsset", lambda: DnsSetTab(self)),
            ("nav_vpn", lambda: VpnTab(self)),
            ("nav_ipscan", lambda: IpScanTab(self)),
            ("nav_portscan", lambda: PortScanTab(self)),
            ("nav_geoip", lambda: GeoIpTab(self)),
            ("nav_speedtest", lambda: SpeedtestTab(self)),
            ("nav_capture", lambda: CaptureTab(self)),
            ("nav_diag", lambda: DiagTab(self)),
            ("nav_netmon", lambda: NetMonTab(self)),
            ("nav_game", lambda: GameBoostTab(self)),
            ("nav_firewall", lambda: FirewallTab(self)),
            ("nav_security", lambda: SecurityTab(self)),
            ("nav_automation", lambda: AutomationTab(self)),
            ("notifications", lambda: self.notifications),
            ("nav_help", lambda: HelpTab(self)),
            ("settings", lambda: SettingsTab(self)),
            ("about", lambda: AboutTab(self)),
        ]
        while self.pages.count():
            old = self.pages.widget(0)
            self.pages.removeWidget(old)
            # Detach + schedule deletion so a rebuilt page's QTimers stop
            # polling; removeWidget() alone leaves the widget alive.
            old.setParent(None)
            old.deleteLater()
        for key, make in plan:
            if self.restricted and key in privilege.ADMIN_ONLY_KEYS:
                continue
            self.pages.addWidget(make())

    def _nav(self, idx: int):
        for i, b in enumerate(self.nav_btns):
            b.setChecked(i == idx)
        self.pages.setCurrentIndex(idx)

    def goto(self, nav_key: str):
        """Navigate by NAV key (used by context menus & onboarding)."""
        if nav_key in self.NAV_KEYS:
            self._nav(self.NAV_KEYS.index(nav_key))

    # ── tray ───────────────────────────────────────────────────────────────
    # ── remote web panel ──────────────────────────────────────────────
    def _init_remote(self):
        """Start the PIN-protected web panel server when enabled in settings.
        Server threads must never touch Qt objects directly — they go through
        _GuiRunner, which executes their calls on the GUI thread."""
        try:
            from app4 import webremote
            self._gui_runner = _GuiRunner()
            webremote.set_gui_executor(
                lambda fn, timeout=8.0: self._gui_runner.exec(fn, timeout))
            webremote.set_hooks({
                "engine_start": self.start_engine,
                "engine_stop": self.stop_engine,
                "engine_state": lambda: {
                    "running": bool(self.engine and self.engine.isRunning())},
                "snapshot": lambda: (dict(self.engine.last_snapshot)
                                     if self.engine and
                                     self.engine.last_snapshot else None),
                "notifications": lambda: list(
                    getattr(self.notifications, "_lines", [])[-100:]),
            })
            self.ensure_remote()
        except Exception:
            pass

    def ensure_remote(self) -> bool:
        """Start (or restart) the web panel when settings say it is enabled.

        Called at startup, from the settings save path and whenever the
        monitoring engine starts — the panel must never stay off just because
        a previous start failed or the port changed.
        """
        from app4 import webremote
        r = self.settings.get("remote", {})
        enabled = bool(r.get("enabled") and r.get("pin_salt")
                       and r.get("pin_hash"))
        if not enabled:
            if webremote.is_running():
                webremote.stop()
            return False
        port = int(r.get("port", 8756) or 8756)
        if webremote.is_running() and webremote.bound_port() == port:
            return True
        bind = "0.0.0.0" if r.get("allow_lan") else webremote.DEFAULT_BIND
        try:
            webremote.start(port, self.settings, bind=bind)
            return True
        except Exception as exc:
            page = getattr(self, "notifications", None)
            if page is not None:
                page.log(f"⚠ web panel: {exc}")
            return False

    def _init_tray(self):
        self._tray_icon = None
        self._tray_bridge = None
        # Only the tray's Quit action may really quit; the window's X hides.
        self._really_quit = False
        self._tray_hint_shown = False
        try:
            if tray.init_tray(self, self.lang):
                b = self._tray_bridge
                b.toggle.connect(self._tray_toggle)
                b.pause.connect(self._tray_pause)
                b.test_channels.connect(self._tray_test_channels)
                b.quit.connect(self._tray_quit)
                # Hiding the window must not end the app: the tray icon is
                # the running app now. Without this Qt quits as soon as the
                # last window is hidden/closed and the icon vanishes.
                QApplication.setQuitOnLastWindowClosed(False)
        except Exception:
            pass

    def _tray_toggle(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            self.raise_()
            self.activateWindow()

    def _tray_pause(self):
        if self.engine and self.engine.isRunning():
            self.stop_engine()
        else:
            self.start_engine()

    def _tray_test_channels(self):
        self.send_status_now()

    def _tray_quit(self):
        self._really_quit = True
        self.close()

    def _tray_notice_once(self):
        """Tell the user (once per session) that the app is in the tray."""
        if getattr(self, "_tray_hint_shown", False):
            return
        self._tray_hint_shown = True
        try:
            self._tray_icon.notify(self.T("tray_hint"),
                                   self.T("tray_still_running"))
        except Exception:
            pass

    def _maybe_tour(self):
        try:
            if not self.settings.get("onboarding_done", False):
                self.start_tour()
        except Exception:
            pass

    # ── game watcher + automation engine ─────────────────────────────
    def _init_game_watcher(self):
        from app4.game_watcher import GameWatcher
        self.game_watcher = GameWatcher(
            auto_boost=bool(self.settings.get("auto_game_mode", True)),
            channels=self.settings.get("channels", []))
        self.game_watcher.game_started.connect(self._on_game_started)
        self.game_watcher.start()
        # rule-based automation (request #7): live triggers → actions
        self.automation = automation_mod.AutomationEngine(self.settings)
        self.automation.notify_request.connect(self._automation_notify)
        self.automation.start()

    def _automation_notify(self, text: str):
        if self.notifications:
            self.notifications.log(text)
        from app4 import notifier
        channels = self.settings.get("channels", [])
        if channels:
            notifier.send_all(channels, text, self.lang)

    def start_tour(self, force: bool = False):
        """Launch onboarding overlay (auto on first run, manual later)."""
        if force:
            self.settings["onboarding_done"] = False
        if self._tour is None:
            self._tour = OnboardingOverlay(self, self.settings)
        self._tour.start()

    def _on_game_started(self, name: str, exe: str, pid: int):
        self.engine_status.setText(f"🎮 {name}")
        if self.notifications:
            self.notifications.log(f"🎮 {name} (PID {pid}) — Game Mode")

    # ── engine ─────────────────────────────────────────────────────────────
    # ── stable engine slots ───────────────────────────────────────────────
    # The engine must never be wired straight to a page object: switching the
    # language rebuilds every page, which destroys the old objects and leaves
    # a direct connection attached to nothing (the dashboard froze until the
    # app was restarted). These slots live on the window, resolve the current
    # page on every signal, and survive any rebuild.
    def _on_snapshot(self, snap: dict):
        page = getattr(self, "dashboard", None)
        if page is not None:
            page.on_snapshot(snap)

    def _on_notify_done(self, results: list):
        page = getattr(self, "notifications", None)
        if page is not None:
            page.log_results(results)

    def _on_engine_failed(self, message: str):
        page = getattr(self, "notifications", None)
        if page is not None:
            page.log(f"⚠ {message}")

    def start_engine(self):
        if self.engine and self.engine.isRunning():
            return
        th = dict(self.settings.get("notify_events", {}))
        self.engine = engine_mod.MonitorEngine(
            interval=float(self.settings.get("interval", 2.0)),
            thresholds={"cpu_total": th.get("cpu"), "ram_used": th.get("ram")},
            lang=self.lang)
        self.engine.snapshot.connect(self._on_snapshot)
        self.engine.snapshot.connect(self._record_history)
        self.engine.threshold_hit.connect(self._on_threshold)
        self.engine.failed.connect(self._on_engine_failed)
        self.engine.notify_done.connect(self._on_notify_done)
        self.engine.set_channels(self.settings.get("channels", []))
        self.engine.start()
        self.engine_status.setText("🟢 " + self.T("engine_on"))
        # Keep the remote panel alive with monitoring (it is a separate server
        # thread, but a failed earlier start must not leave it off forever).
        try:
            self.ensure_remote()
        except Exception:
            pass

    def stop_engine(self):
        if self.engine:
            self.engine.stop()
            self.engine.wait(2000)
            self.engine = None
        self.engine_status.setText("⚪ " + self.T("engine_off"))

    def _record_history(self, snap: dict):
        # One row per snapshot would be 2 rows/second at the 0.5s interval and
        # ~5M rows a month; history charts do not need that resolution.
        if self.history is None:
            return
        now = time.monotonic()
        if now - self._last_hist_write < self.HIST_WRITE_MIN_SEC:
            return
        self._last_hist_write = now
        try:
            self.history.record_bandwidth(snap.get("dl", 0.0),
                                          snap.get("ul", 0.0))
        except Exception:
            pass

    def _on_threshold(self, label: str, value: float, limit: float):
        page = getattr(self, "notifications", None)
        if page is not None:
            page.log(f"🚨 {label}: {value:.0f}% ≥ {limit:.0f}%")

    def send_status_now(self):
        if not self.engine or not self.engine.isRunning():
            self.start_engine()
            QTimer.singleShot(1200, self._send_after_start)
            return
        self.engine.set_channels(self.settings.get("channels", []))
        self.engine.request_status_report()
        self.notifications.log("📤 …")

    def _send_after_start(self):
        if self.engine and self.engine.isRunning():
            self.engine.set_channels(self.settings.get("channels", []))
            self.engine.request_status_report()

    # ── shutdown ───────────────────────────────────────────────────────────
    def closeEvent(self, event):
        # X closes the window into the notification area; only the tray's
        # "Quit" (_really_quit) ends the process.
        if (not getattr(self, "_really_quit", False)
                and getattr(self, "_tray_icon", None) is not None):
            self.hide()
            event.ignore()
            self._tray_notice_once()
            return
        win = self.settings.setdefault("window", {})
        win["w"], win["h"] = self.width(), self.height()
        win["maximized"] = bool(self.windowState() & Qt.WindowMaximized)
        self.settings["last_tab"] = self.NAV_KEYS[self.pages.currentIndex()]
        settings_mod.save_settings(self.settings)
        self.stop_engine()
        for i in range(self.pages.count()):
            w = self.pages.widget(i)
            ce = getattr(w, "closeEvent", None)
            if ce and w is not self:
                try:
                    from PySide6.QtGui import QCloseEvent
                    ce(QCloseEvent())
                except Exception:
                    pass
        try:
            self.game_watcher.stop()
            self.game_watcher.wait(1500)
        except Exception:
            pass
        try:
            self.automation.stop()
            self.automation.wait(1500)
        except Exception:
            pass
        try:
            if self._tray_icon:
                self._tray_icon.stop()
        except Exception:
            pass
        try:
            engine = getattr(self, "uptime_engine", None)
            if engine is not None:
                engine.stop()
                engine.wait(3000)
        except Exception:
            pass
        try:
            from app4 import webremote
            webremote.shutdown_hook()   # stop the remote web panel
        except Exception:
            pass
        super().closeEvent(event)
