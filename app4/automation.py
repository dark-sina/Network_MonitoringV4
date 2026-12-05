"""app4.automation_engine — rule-based automation with OOB presets (req #5).

A rule = {"trigger": {...}, "action": {...}, "enabled": True}.
Triggers (real signals, evaluated in one QThread every tick):
  cpu>90 | ram>90 | latency>150 | game_launch (whitelist-aware) |
  ssid_change | timer "HH:MM" |
  latency_gaming (gateway latency > N ms WHILE a game is running) |
  foreign_bandwidth (unverified/unsigned high-throughput outbound on
  non-standard ports → quarantine event with one-click firewall block)
Actions:
  notify | game_boost | trim_ram | flush_dns | stealth_on | stealth_off |
  power_high | power_ultimate | suspend_updaters | throttle_background

Out-of-the-box presets (``PRESET_PROFILES``) — request #5, loaded on
first run by the UI (idempotent by name):
  1. "Gaming Latency & Performance Shield" — whitelisted game launch →
     HIGH_PRIORITY_CLASS + Ultimate power plan + standby RAM purge +
     suspend background updaters/sync agents.
  2. "Bandwidth Bottleneck Auto-Throttle" — gateway latency > 80 ms
     while a game runs → throttle non-essential background TCP/UDP and
     alert with the PID that caused the spike.
  3. "Network Security & Anomaly Quarantine" — unrecognized/unsigned exe
     with heavy outbound traffic on ports >1024 → instant alert and an
     inline one-click "Block in Firewall" action.

Every system call is defensively wrapped; the engine thread can never
crash the UI. Rules persist in settings["auto_rules_v2"]. Cooldown
avoids spam (default 300 s per rule, quarantine 120 s).
"""
import datetime
import os
import time

from PySide6.QtCore import QThread, Signal

import psutil

try:
    from netmon.icmp import precise_ping
except Exception:
    def precise_ping(host, timeout=1.0):
        return None

COOLDOWN = 300.0        # seconds per rule
QUARANTINE_COOLDOWN = 120.0

# ── Out-of-the-box presets (request #5) ─────────────────────────────────────
PRESET_PROFILES: list[dict] = [
    {
        "name": "Gaming Latency & Performance Shield",
        "enabled": True,
        "trigger": {"kind": "game_launch", "auto_boost": True},
        "action": {"kind": "game_boost_ultimate"},
    },
    {
        "name": "Bandwidth Bottleneck Auto-Throttle",
        "enabled": True,
        "trigger": {"kind": "latency_gaming", "value": 80},
        "action": {"kind": "throttle_background"},
    },
    {
        "name": "Network Security & Anomaly Quarantine",
        "enabled": True,
        "trigger": {"kind": "foreign_bandwidth", "mbps": 8.0,
                    "auto_restrict": False},
        "action": {"kind": "notify"},
    },
]


class AutomationEngine(QThread):
    fired = Signal(str, str)          # rule_name, human message
    notify_request = Signal(str)      # text to push through channels
    # rule_name, exe, pid, detail — surfaced with an inline "Block in
    # Firewall" one-click button in the Automation tab (request #5).
    quarantine = Signal(str, str, int, str)

    def __init__(self, settings: dict, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._stop = False
        self._cooldown: dict[str, float] = {}
        self._last_ssid: str | None = None
        self._fired_timer_day: dict[str, str] = {}
        self._seen_games: set[str] = set()
        self._tick = 0
        self._foreign_seen: set[str] = set()
        self._gaming_seen: set[str] = set()
        self._sig_cache: dict[str, str] = {}   # exe → "signed"/"unsigned"/"?"

    def stop(self):
        self._stop = True

    # ── thread body ────────────────────────────────────────────────────────
    def run(self):
        while not self._stop:
            try:
                self._evaluate_all()
            except Exception:
                pass
            end = time.time() + 5.0
            while not self._stop and time.time() < end:
                time.sleep(0.2)

    # ── evaluation ─────────────────────────────────────────────────────────
    def _evaluate_all(self):
        self._tick += 1
        rules = [r for r in self.settings.get("auto_rules_v2", [])
                 if r.get("enabled", True)]
        if not rules:
            return
        ctx_cache: dict[str, object] = {}
        for rule in rules:
            trig = rule.get("trigger", {})
            kind = trig.get("kind")
            name = rule.get("name", kind)
            now = time.time()
            cd = QUARANTINE_COOLDOWN if kind == "foreign_bandwidth" else COOLDOWN
            if now - self._cooldown.get(name, 0) < cd:
                continue
            fired, msg = False, ""
            if kind in ("cpu", "ram"):
                if "cpu_val" not in ctx_cache:
                    try:
                        from app4.procmon import get_sampler
                        ctx_cache["cpu_val"] = get_sampler().system_cpu()["cpu"]
                    except Exception:
                        ctx_cache["cpu_val"] = psutil.cpu_percent(interval=0.3)
                    ctx_cache["ram_val"] = psutil.virtual_memory().percent
                val = ctx_cache["cpu_val" if kind == "cpu" else "ram_val"]
                limit = float(trig.get("value", 90))
                if val >= limit:
                    fired = True
                    msg = f"{kind.upper()} {val:.0f}% ≥ {limit:.0f}%"
            elif kind == "latency":
                limit = float(trig.get("value", 150))
                ms = precise_ping(trig.get("host") or "1.1.1.1", timeout=1.2)
                if ms is not None and ms > limit:
                    fired = True
                    msg = f"latency {ms:.0f} ms > {limit:.0f} ms"
            elif kind == "latency_gaming":
                limit = float(trig.get("value", 80))
                from app4.game_boost import detect_games
                games = detect_games()
                if games:
                    ms = precise_ping(trig.get("host") or "1.1.1.1",
                                      timeout=1.2)
                    if ms is not None and ms > limit:
                        fired = True
                        culprit = self._top_background_user()
                        culprit_txt = ""
                        if culprit:
                            exe, pid = culprit
                            culprit_txt = (f" — spike source: "
                                           f"{os.path.basename(exe)} (PID {pid})")
                        msg = (f"latency {ms:.0f} ms > {limit:.0f} ms "
                               f"during gaming{culprit_txt}")
            elif kind == "game_launch":
                from app4.game_boost import detect_games
                games = detect_games()
                whitelist = self._whitelist_exes()
                for g in games:
                    if g["exe"] in self._seen_games:
                        continue
                    self._seen_games.add(g["exe"])
                    # Request #5: trigger on whitelisted OR known games;
                    # whitelist membership wins for auto-boost bundles.
                    if whitelist and g["exe"] not in whitelist \
                            and g["exe"] not in self._known_game_exes():
                        continue
                    fired = True
                    msg = f"game launched: {g['name']}"
                    if trig.get("auto_boost", True):
                        from app4.game_boost import full_boost
                        full_boost(g["exe"])
                    break
            elif kind == "ssid_change":
                ssid = self._current_ssid()
                if self._last_ssid is not None and ssid and ssid != self._last_ssid:
                    fired = True
                    msg = f"Wi-Fi switched: {self._last_ssid} → {ssid}"
                if ssid:
                    self._last_ssid = ssid
            elif kind == "timer":
                hhmm = trig.get("time", "08:00")
                today = datetime.date.today().isoformat()
                now_hm = datetime.datetime.now().strftime("%H:%M")
                if now_hm == hhmm and self._fired_timer_day.get(rule["name"]) != today:
                    fired = True
                    self._fired_timer_day[rule["name"]] = today
                    msg = f"timer {hhmm}"
            elif kind == "foreign_bandwidth":
                info = self._check_foreign_bandwidth(
                    float(trig.get("mbps", 8.0)))
                if info:
                    culprit_exe, pid, detail, signed = info
                    fired = True
                    msg = detail
                    if trig.get("auto_restrict") and culprit_exe:
                        try:
                            from app4.game_boost import set_bandwidth_limit
                            set_bandwidth_limit(culprit_exe, 256, "both")
                            msg += " → throttled 256 Kbps"
                        except Exception:
                            pass
                    self._cooldown[name] = now
                    self._run_action(rule.get("action", {}), msg)
                    self.fired.emit(name, msg)
                    # quarantine event → UI shows one-click firewall block
                    self.quarantine.emit(
                        name, culprit_exe or "?", int(pid or 0), detail)
                    continue
            elif kind == "gaming_active":
                from app4.game_boost import detect_games
                games = detect_games()
                if games:
                    for g in games:
                        if g["exe"] not in self._gaming_seen:
                            self._gaming_seen.add(g["exe"])
                            fired = True
                            msg = f"gaming active: {g['name']}"
                else:
                    self._gaming_seen.clear()
            if fired:
                self._cooldown[name] = now
                self._run_action(rule.get("action", {}), msg)
                self.fired.emit(name, msg)

    # ── actions ────────────────────────────────────────────────────────────
    def _run_action(self, action: dict, ctx_msg: str):
        kind = action.get("kind")
        text = f"🤖 Automation: {ctx_msg}"
        try:
            if kind == "notify":
                self.notify_request.emit(text)
            elif kind in ("game_boost", "game_boost_ultimate"):
                from app4.game_boost import (detect_games, full_boost,
                                             set_ultimate_power)
                for g in detect_games():
                    full_boost(g["exe"])
                if kind == "game_boost_ultimate":
                    set_ultimate_power()          # request #5: Ultimate plan
                self.notify_request.emit(
                    text + " — boost + Ultimate plan applied")
            elif kind == "trim_ram":
                from app4.game_boost import trim_ram
                trim_ram()
                self.notify_request.emit(text + " — RAM trimmed")
            elif kind == "flush_dns":
                from app4.dns_manager import flush_dns_cache
                flush_dns_cache()
                self.notify_request.emit(text + " — DNS flushed")
            elif kind == "stealth_on":
                from app4.firewall_controller import stealth_mode
                stealth_mode(True)
                self.notify_request.emit(text + " — stealth ON")
            elif kind == "stealth_off":
                from app4.firewall_controller import stealth_mode
                stealth_mode(False)
                self.notify_request.emit(text + " — stealth OFF")
            elif kind == "power_high":
                from app4.game_boost import set_high_power
                set_high_power()
                self.notify_request.emit(text + " — high performance")
            elif kind == "power_ultimate":
                from app4.game_boost import set_ultimate_power
                set_ultimate_power()
                self.notify_request.emit(text + " — Ultimate performance")
            elif kind == "suspend_updaters":
                from app4.game_boost import pause_services
                ok, stopped = pause_services()
                self.notify_request.emit(
                    text + f" — suspended: {', '.join(stopped) or 'none'}")
            elif kind == "throttle_background":
                from app4.game_boost import set_bandwidth_limit
                culprit = self._top_background_user()
                if culprit:
                    exe, pid = culprit
                    set_bandwidth_limit(exe, 1024, "both")
                    self.notify_request.emit(
                        text + f" — throttled {os.path.basename(exe)} "
                               f"(PID {pid})")
                else:
                    self.notify_request.emit(text + " — no culprit found")
        except Exception:
            pass

    # ── helpers ────────────────────────────────────────────────────────────
    @staticmethod
    def _whitelist_exes() -> set[str]:
        try:
            from app4 import settings as sm
            return {row[0].lower() for row in sm.load_settings().get(
                "game_whitelist", []) if row}
        except Exception:
            return set()

    @staticmethod
    def _known_game_exes() -> set[str]:
        try:
            from netmon.data_tables import KNOWN_GAME_PROCESSES
            return set(KNOWN_GAME_PROCESSES.keys())
        except Exception:
            return set()

    @staticmethod
    def _top_background_user() -> tuple[str, int] | None:
        """Heaviest non-whitelisted, non-game exe by total IO right now."""
        try:
            from app4.game_boost import _KEEP_NORMAL
            keep = set(_KEEP_NORMAL)
            wl = AutomationEngine._whitelist_exes()
            games = {e.lower() for e in AutomationEngine._known_game_exes()}
            best, best_bytes, best_pid = "", 0, 0
            for p in psutil.process_iter(["name", "exe", "pid"]):
                try:
                    exe = (p.info.get("exe") or "").lower()
                    name = (p.info.get("name") or "").lower()
                    if not exe or name in keep or exe in wl or exe in keep \
                            or name in games:
                        continue
                    io = p.io_counters()
                    total = io.recv_bytes + io.send_bytes
                    if total > best_bytes:
                        best_bytes, best = total, exe
                        best_pid = p.info["pid"]
                except Exception:
                    continue
            return (best, best_pid) if best else None
        except Exception:
            return None

    # ── security / bandwidth trigger ───────────────────────────────────────
    def _signature_status(self, exe_path: str) -> str:
        """'signed' | 'unsigned' | '?' — cached, bounded to culprits only."""
        if not exe_path or exe_path == "?":
            return "?"
        cached = self._sig_cache.get(exe_path)
        if cached:
            return cached
        status = "?"
        try:
            import subprocess
            cmd = ("$s = Get-AuthenticodeSignature -LiteralPath "
                   f"'{exe_path}'; $s.Status")
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", cmd],
                capture_output=True, text=True, timeout=10,
                creationflags=0x08000000 if os.name == "nt" else 0)
            out = (res.stdout or "").strip().lower()
            status = "signed" if "valid" in out else (
                "unsigned" if out else "?")
        except Exception:
            status = "?"
        self._sig_cache[exe_path] = status
        return status

    def _check_foreign_bandwidth(self, threshold_mbps: float):
        """Unverified high-throughput foreign outbound.

        Returns None or (culprit_exe, pid, detail, signature_status).
        The suspect must: exceed the throughput threshold, hold an
        established connection to a non-private address on a
        non-standard (>1024) remote port, and be outside the whitelist /
        system keep-list. Signedness is checked (cached) so well-known
        signed apps don't cry wolf.
        """
        try:
            total0 = psutil.net_io_counters().bytes_sent
            time.sleep(1.0)
            total1 = psutil.net_io_counters().bytes_sent
            rate_total = (total1 - total0) * 8 / 1e6   # Mbps
            if rate_total < threshold_mbps:
                return None

            # attribute: sample per-process send_bytes over 0.5 s
            procs: dict[int, dict] = {}
            for p in psutil.process_iter(["pid", "name", "exe"]):
                try:
                    procs[p.info["pid"]] = {
                        "name": p.info.get("name") or "",
                        "exe": p.info.get("exe") or ""}
                    procs[p.info["pid"]]["_io"] = p.io_counters().send_bytes
                except Exception:
                    continue
            time.sleep(0.5)
            culprit, culprit_pid, best = None, 0, 0.0
            for pid, info in procs.items():
                try:
                    io = psutil.Process(pid).io_counters()
                    rate = (io.send_bytes - info.get("_io", 0)) * 8 / 0.5 / 1e6
                    if rate > best:
                        best, culprit = rate, info.get("exe") \
                            or info.get("name", "")
                        culprit_pid = pid
                except Exception:
                    continue
            if not culprit or best < threshold_mbps * 0.5:
                return None

            # whitelist / keep-list are never quarantined
            exe_l = culprit.lower()
            if exe_l in self._whitelist_exes() \
                    or os.path.basename(exe_l) in _SYSTEM_KEEP:
                return None

            # foreign + non-standard port check on this pid's sockets
            foreign_ip, ports_ok = "", False
            try:
                for c in psutil.Process(culprit_pid).net_connections(kind="inet"):
                    if c.status != psutil.CONN_ESTABLISHED or not c.raddr:
                        continue
                    rip = c.raddr.ip
                    if rip.startswith(("127.", "10.", "192.168.", "172.",
                                       "::1", "fe80:")):
                        continue
                    foreign_ip = rip
                    if c.raddr.port > 1024:
                        ports_ok = True
                    break
            except Exception:
                pass
            if not foreign_ip or not ports_ok:
                return None

            signed = self._signature_status(culprit)
            if signed == "signed":
                return None      # signed, well-known app → no quarantine

            detail = (f"🚨 outbound {best:.0f} Mbps → foreign {foreign_ip} "
                      f"(port >1024) by {os.path.basename(culprit)} "
                      f"(PID {culprit_pid})"
                      + ("" if signed != "unsigned"
                         else " — UNSIGNED executable"))
            return culprit, culprit_pid, detail, signed
        except Exception:
            return None

    @staticmethod
    def _current_ssid() -> str:
        import subprocess
        try:
            out = subprocess.check_output(
                ["netsh", "wlan", "show", "interfaces"],
                creationflags=0x08000000, timeout=8,
            ).decode("utf-8", "replace")
            for line in out.splitlines():
                if "SSID" in line and "BSSID" not in line and ":" in line:
                    return line.split(":", 1)[1].strip()
        except Exception:
            pass
        return ""


_SYSTEM_KEEP = {
    "system", "idle", "registry", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "smss.exe", "svchost.exe", "explorer.exe",
    "dwm.exe", "fontdrvhost.exe", "audiodg.exe", "python.exe", "pythonw.exe",
}
