"""
netmon.app
────────────
Assembles the full NetMonV2 application window out of every mixin.
This is the only place the big multiple-inheritance list lives; every
mixin itself has no idea the others exist, they all just add methods
onto the same ``self`` (the running NetMonV2 instance), exactly as
they did back when they were one giant class in a single file.

Method Resolution Order (MRO) note: if two mixins ever define a
method with the same name, the one listed first below wins. The
original file never had this problem (every method name was unique
in the single class), so this only matters if you add new, colliding
method names later.
"""
from netmon.globals import *
from netmon._legacy.tabs.dashboard import DashboardMixin
from netmon._legacy.tabs.history_reports import HistoryReportsMixin
from netmon._legacy.tabs.network_specs import NetworkSpecsMixin
from netmon._legacy.tabs.speedtest import SpeedtestMixin
from netmon._legacy.tabs.geoipx import GeoIPXMixin
from netmon._legacy.tabs.ping_monitor import PingMonitorMixin
from netmon._legacy.tabs.port_scanner import PortScannerMixin
from netmon._legacy.tabs.dns_toolkit import DnsToolkitMixin
from netmon._legacy.tabs.ip_scanner import IPScannerMixin
from netmon._legacy.tabs.packet_capture import PacketCaptureMixin
from netmon._legacy.tabs.help import HelpMixin
from netmon._legacy.tabs.qos_boost import QosBoostMixin
from netmon._legacy.tabs.firewall_tab import FirewallTabMixin
from netmon._legacy.tabs.automation_tab import AutomationTabMixin
from netmon.updater import UpdaterMixin
from netmon.tabs.security_audit import SecurityAuditMixin
from netmon._legacy.lifecycle import LifecycleMixin
from netmon._legacy.ui_scaffold import UIScaffoldMixin


class NetMonV2(
    ctk.CTk,
    DashboardMixin, HistoryReportsMixin, NetworkSpecsMixin, SpeedtestMixin, GeoIPXMixin, PingMonitorMixin, PortScannerMixin, DnsToolkitMixin, IPScannerMixin, PacketCaptureMixin, HelpMixin, QosBoostMixin, FirewallTabMixin, AutomationTabMixin, UpdaterMixin, SecurityAuditMixin, LifecycleMixin, UIScaffoldMixin,
):
    def __init__(self, is_admin: bool | None = None):
        super().__init__()
        self.is_admin_mode = (
            _runtime_is_admin() if is_admin is None else bool(is_admin)
        )
        self.title(f"NETWORK MONITOR v{APP_VERSION}")
        try:
            if os.path.exists(APP_ICON_PATH):
                self.iconbitmap(APP_ICON_PATH)
        except Exception as exc:
            log.debug("application icon setup failed: %s", exc)
        self.configure(fg_color=BG_ROOT)
        # Fit the window to the actual monitor BEFORE building anything, so
        # the app never opens larger than the screen (small laptops, 1366x768,
        # scaled/4K displays) and every pixel of content stays reachable.
        self._fit_window_to_screen()

        # ── State ──────────────────────────────────────────────────────────
        self.running = True
        # Worker→UI callbacks go through a queue drained by the main thread
        # (see LifecycleMixin._ui_pump): after() called from another thread is
        # accepted by Tcl and then silently dropped, which froze the Game
        # Boost process list on "Scanning for processes…" for good.
        self._init_ui_pump()
        # Wrap self.after() ONCE so every thread's UI post is safe: from a
        # worker thread it is queued for the main thread, while the main
        # thread keeps the original call. During shutdown the call is skipped
        # instead of raising TclError in a background thread.
        _orig_after = self.after
        _main_thread = threading.main_thread()

        def _wrap_after(ms, func=None, *args):
            if not self.running:
                return None
            if func is not None and threading.current_thread() is not _main_thread:
                self._ui_post(ms, lambda: func(*args))
                return None
            try:
                return _orig_after(ms, func, *args)
            except Exception:
                return None

        self.after = _wrap_after
        self.is_paused = False
        self.current_ip = "..."
        self.ping_global = "-- ms"
        self.ping_iran = "-- ms"
        self.start_time = datetime.datetime.now(datetime.timezone.utc)
        self.cancel_ping = False
        self.cancel_scan = False
        self.speedtest_run = False
        self.ip_scan_running = False

        self.total_dl = 0
        self.total_ul = 0
        self.prev_net = psutil.net_io_counters()
        self.prev_ts = time.time()
        self.dl_hist = deque([0.0] * 60, maxlen=60)
        self.ul_hist = deque([0.0] * 60, maxlen=60)
        self.proc_cache: dict[int, psutil.Process] = {}
        self.link_speed_bps = 1000 * 1_000_000  # Default to 1Gbps, will be updated
        self.proc_tv_map = {}  # {pid: treeview_item_id} for stable UI updates
        self.net_usage_monitor = (
            NetworkUsageMonitor()
        )  # REAL per-process internet usage (not disk I/O)
        self.last_net_usage_by_pid: dict = (
            {}
        )  # cached latest {pid: {percent, bytes_in_ps, bytes_out_ps}}
        self.proc_sort_col = (
            None  # Currently selected sort column for the Process table
        )
        self.proc_sort_reverse = False  # Sort direction for the Process table

        # GeoIPX state
        self.my_public_ip = "Fetching..."
        self.current_geo_ip = ""
        self.current_geo_lat = None  # Store latitude for Google Map
        self.current_geo_lon = None  # Store longitude for Google Map

        # Ping monitor state
        self.ping_looping = False
        self.ping_history: deque = deque([0.0] * 40, maxlen=40)
        self.total_pkts = 0
        self.lost_pkts = 0
        self.ping_monitored_hosts: list[str] = []
        self.ping_selected_host: str | None = None
        self.ping_host_stats: dict[str, dict] = {}
        self.ping_hosts_tv = None
        self.ping_hosts_container = None
        self.ping_host_cards: dict[str, object] = {}

        # Firewall state (Windows-only)
        self.blocked_paths_cache = set()
        self.blocked_paths_ts = 0.0
        self.fw_worker_running = False
        # Overlap guards for the short-lived workers the monitor loop spawns.
        # A stalled DNS lookup / DB write / connection scan would otherwise
        # let one thread per tick pile up for the lifetime of the app.
        self.ping_worker_running = False
        self.hosts_worker_running = False
        self.refresh_worker_running = False

        # Game Booster state (Windows-only)
        self.qos_managed_apps = {}  # {path: {widget, priority_var, fw_var}}
        self._io_applied: dict[str, dict] = {}  # {name (PID n): {level, time, pid, name}}
        self.qos_app_list_running = False
        self._qos_status_worker_running = (
            False  # guards the background PowerShell verification worker
        )
        self._qos_last_policy_refresh = 0.0
        self._qos_status_widgets = (
            {}
        )  # {path: {label_key: CTkLabel}} for the live status panel
        self._qos_all_running_apps = (
            {}
        )  # {exe_path: name} — full unfiltered scan, used by the search box

        # Game auto-detection: recognizes known game executables the moment
        # they launch and offers them in the managed list (one click to
        # enable boost). Custom names added by the user are persisted.
        self._qos_known_games: dict[str, str] = dict(KNOWN_GAME_PROCESSES)
        self._qos_custom_game_names: list[str] = []
        for _g in self._load_settings().get("qos_known_games", []):
            if isinstance(_g, str) and _g.strip():
                _base = os.path.basename(_g.strip()).lower()
                self._qos_custom_game_names.append(_base)
                self._qos_known_games[_base] = os.path.basename(_g.strip())
        self._qos_auto_notified: set[str] = set()  # paths already announced
        self._qos_last_server_ping: dict[str, float] = {}  # per-app throttle

        # Multi-ping state
        self.multi_ping_hosts = {}
        self.multi_ping_running = False

        # Game server ping panel state
        self.game_server_stats: dict[str, dict] = {}
        self.game_server_cards: dict[str, object] = {}
        self.game_ping_running = False
        self.custom_game_servers: list[list[str]] = self._load_custom_game_servers()
        self._init_game_server_stats()

        # System boost state (Windows)
        self._saved_power_plan: tuple[str | None, str | None] = (None, None)
        self._auto_ram_trim = False
        self._last_ram_trim = 0.0
        self._auto_ram_trim_interval = 300
        self._restore_power_plan_on_exit = False

        # Automation engine
        self.automation = AutomationEngine(self)

        # SQLite-backed history + alert tracking
        self.history = HistoryDB()
        self._last_alert_text = ""

        self._register_responsive()
        self._build_treeview_style()
        self._build_ui()
        self._init_tray()
        self.protocol("WM_DELETE_WINDOW", self._on_app_close)
        self._bind_shortcuts()
        self._apply_settings(self._load_settings())
        self._start_monitoring()
        threading.Thread(target=self._init_geo_autodetect, daemon=True).start()
        # First-run state: the 60-second guided tour shows once, then is
        # remembered in settings. Can be re-run from the Help tab anytime.
        self.tutorial_done = bool(
            self._load_settings().get("tutorial_done", False)
        )
        self._tut_active = False
        self._tut_canvas = None
        # Refit a few times after startup settles: the first paint can measure
        # cards/treeviews before their real geometry is known, and the settings
        # geometry restore shifts everything. Later passes converge on the
        # correct row counts, figure sizes and tab labels.
        self.after(700, self._refit_all)
        self.after(1400, self._refit_all)
        self.after(2600, self._refit_all)
        # Guided tour (only on first run, after the window is visible).
        # Delay 2500ms so tab labels have time to settle (compact mode
        # renames happen during _refit_all at 700-2600ms).
        self.after(2500, self._maybe_show_tutorial)
        # Silent GitHub release check (skipped when update_autocheck=False).
        self.after(6000, self._maybe_auto_update_check)

    # ════════════════════════════════════════════════════════════════════════
    #  TREEVIEW STYLE
    # ════════════════════════════════════════════════════════════════════════
    # ════════════════════════════════════════════════════════════════════════
    #  RESPONSIVE LAYOUT — the UI adapts to any window size / resolution
    # ════════════════════════════════════════════════════════════════════════

