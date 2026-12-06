"""app4.game_boost — Game Boost engine (CPU/IO priority, RAM, power, QoS).

Layers, applied individually or as a one-click bundle:

1. **Detection** — running games from netmon.data_tables.KNOWN_GAME_PROCESSES.
2. **CPU priority** — SeIncreaseBasePriorityPrivilege + HIGH_PRIORITY_CLASS.
3. **I/O priority** — SetProcessInformation (netmon.win_boost).
4. **RAM trim** — win_trim_working_sets (system working sets).
5. **Power plan** — High Performance / Ultimate Performance while gaming.
6. **Network priority** — Windows NetQosPolicy 802.1p for the game's traffic.
7. **Background work** — deprioritize / bandwidth-cap non-game processes.
8. **Services** — user-confirmed pause of a safe list (spooler, search…).

Fixes in this revision:
* priority is applied to the game's *children* too (launchers such as Steam
  spawn the real game process, which the old exact-exe match missed);
* the service pause/resume path uses ONE PowerShell call instead of one per
  service (5 processes → 1), so it returns in a fraction of the time;
* ``deprioritize_background`` compares process *names* correctly (the old
  check compared a full path against a name list and never matched);
* ``full_boost`` returns a uniform ``{"ok": bool, "steps": [...]}`` report
  that both the desktop tab and the web panel can render;
* QoS policies are cleaned up on request (``clear_qos_policies``) so nothing
  is left behind in the Windows policy store.
"""
import os
import subprocess

import psutil

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

try:
    from netmon.data_tables import KNOWN_GAME_PROCESSES
except Exception:
    KNOWN_GAME_PROCESSES = {}

# Safe-to-pause services (never system-critical). None is stopped without
# explicit user confirmation in the UI.
PAUSABLE_SERVICES: list[str] = [
    "Spooler",            # Print Spooler
    "WSearch",            # Windows Search indexing
    "SysMain",            # SysMain / prefetch maintenance
    "DiagTrack",          # Connected User Experiences & Telemetry
    "dmwappushservice",   # WAP Push message routing
]

_QOS_PRIO = "NetMon_GamePrio"
_QOS_THROTTLE = "NetMon_AppThrottle"


# ─── low-level ──────────────────────────────────────────────────────────────
def _run(cmd: list[str], timeout: int = 25) -> tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0, ((res.stdout or "") +
                                     (res.stderr or "")).strip()
    except Exception as exc:
        return False, str(exc)


def _ps(script: str, timeout: int = 25) -> tuple[bool, str]:
    return _run(["powershell", "-NoProfile", "-NonInteractive",
                 "-Command", script], timeout=timeout)


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _base(path: str) -> str:
    return os.path.basename(path or "").lower()


def _enable_priority_privilege() -> None:
    try:
        from netmon.win_boost import win_enable_increase_priority_privilege
        win_enable_increase_priority_privilege()
    except Exception:
        pass


# ─── 1. detection ───────────────────────────────────────────────────────────
def _game_key(name: str) -> str | None:
    low = (name or "").lower()
    return next((k for k in KNOWN_GAME_PROCESSES if low == k), None)


def detect_games() -> list[dict]:
    """Running known games → [{name, exe, pid}] (one row per exe)."""
    found, seen = [], set()
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = p.info.get("exe") or ""
            key = _game_key(p.info.get("name") or "")
            if key and exe not in seen:
                seen.add(exe)
                found.append({"name": KNOWN_GAME_PROCESSES[key],
                              "exe": exe or p.info.get("name"),
                              "pid": p.info.get("pid")})
        except Exception:
            continue
    return found


def running_game_pids() -> dict[str, list[int]]:
    """All pids per known game exe (for QoS policy exe-matching)."""
    result: dict[str, list[int]] = {}
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = p.info.get("exe") or ""
            if _game_key(p.info.get("name") or ""):
                result.setdefault(exe or p.info.get("name"), []).append(
                    p.info["pid"])
        except Exception:
            continue
    return result


def _pids_by_exe(exe: str, with_children: bool = True) -> list[int]:
    """Every pid whose exe matches, plus its descendants when asked."""
    want = os.path.normcase(os.path.abspath(exe)) if exe else ""
    pids: list[int] = []
    for p in psutil.process_iter(["exe", "pid"]):
        try:
            got = os.path.normcase(os.path.abspath(p.info.get("exe") or ""))
            if got and got == want:
                pids.append(p.info["pid"])
        except Exception:
            continue
    if with_children and pids:
        extra: list[int] = []
        for pid in list(pids):
            try:
                extra.extend(c.pid for c in
                             psutil.Process(pid).children(recursive=True))
            except Exception:
                continue
        pids.extend(x for x in extra if x not in pids)
    return pids


def process_priority(pid: int) -> str:
    """Human-readable priority class of a pid (for the running table)."""
    try:
        nice = psutil.Process(pid).nice()
    except Exception:
        return "—"
    table = {
        getattr(psutil, "REALTIME_PRIORITY_CLASS", 256): "Realtime",
        getattr(psutil, "HIGH_PRIORITY_CLASS", 128): "High",
        getattr(psutil, "ABOVE_NORMAL_PRIORITY_CLASS", 32768): "Above",
        getattr(psutil, "NORMAL_PRIORITY_CLASS", 32): "Normal",
        getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 16384): "Below",
        getattr(psutil, "IDLE_PRIORITY_CLASS", 64): "Idle",
    }
    return table.get(int(nice), str(nice))


# ─── 2/3. CPU + I/O priority ────────────────────────────────────────────────
_CPU_TIERS = {
    "realtime": "REALTIME_PRIORITY_CLASS",
    "high": "HIGH_PRIORITY_CLASS",
    "above_normal": "ABOVE_NORMAL_PRIORITY_CLASS",
    "normal": "NORMAL_PRIORITY_CLASS",
    "below_normal": "BELOW_NORMAL_PRIORITY_CLASS",
    "idle": "IDLE_PRIORITY_CLASS",
}
_IO_TIERS = {"realtime", "high", "above_normal", "normal", "low", "idle"}


def set_priority(exe: str, cpu_tier: str = "high",
                 io_tier: str = "") -> tuple[bool, str]:
    """Apply granular CPU (+ optional I/O) priority to every pid of *exe*."""
    pids = _pids_by_exe(exe)
    if not pids:
        return False, f"no running pid for {os.path.basename(exe) or exe}"
    prio = getattr(psutil, _CPU_TIERS.get(cpu_tier, "HIGH_PRIORITY_CLASS"), 128)
    _enable_priority_privilege()
    ok_cpu = ok_io = 0
    io_wanted = bool(io_tier and io_tier.lower() in _IO_TIERS)
    for pid in pids:
        try:
            psutil.Process(pid).nice(prio)
            ok_cpu += 1
        except Exception:
            continue
        if io_wanted:
            try:
                from netmon.win_boost import win_set_io_priority
                if win_set_io_priority(pid, io_tier.title()):
                    ok_io += 1
            except Exception:
                pass
    msg = f"CPU={cpu_tier} → {ok_cpu}/{len(pids)}"
    if io_wanted:
        msg += f", I/O={io_tier} → {ok_io}/{len(pids)}"
    return (ok_cpu > 0, msg)


def boost_priority(pid: int) -> tuple[bool, str]:
    """Raise CPU and I/O priority of one process to High."""
    _enable_priority_privilege()
    try:
        psutil.Process(pid).nice(getattr(psutil, "HIGH_PRIORITY_CLASS", 128))
    except Exception as exc:
        return False, f"cpu: {exc}"
    io_ok = False
    try:
        from netmon.win_boost import win_set_io_priority
        io_ok = bool(win_set_io_priority(pid, "High"))
    except Exception:
        pass
    return True, f"CPU=High I/O={'High' if io_ok else 'n/a'} PID {pid}"


def boost_all(game_exe: str) -> tuple[bool, str]:
    """Boost every running pid (and child) of the exe path."""
    pids = _pids_by_exe(game_exe) or running_game_pids().get(game_exe, [])
    if not pids:
        return False, "no running pid for this exe"
    oks = sum(1 for p in pids if boost_priority(p)[0])
    return (oks > 0, f"{oks}/{len(pids)} processes boosted")


def set_tier(exe: str, tier: str) -> tuple[bool, str]:
    """Back-compat wrapper: realtime / high / normal tiers."""
    return set_priority(exe, tier if tier in _CPU_TIERS else "high", "")


# ─── 4. RAM trim ────────────────────────────────────────────────────────────
def trim_ram() -> tuple[bool, str]:
    try:
        from netmon.win_boost import win_trim_working_sets
        freed = win_trim_working_sets()
        return True, f"{freed} MB trimmed" if freed else "trim complete"
    except Exception as exc:
        return False, str(exc)


# ─── Power plans ────────────────────────────────────────────────────────────
def _plan_guid(plans: dict[str, str], *keywords: str) -> str | None:
    for g, n in plans.items():
        if any(k.lower() in n.lower() for k in keywords):
            return g
    return None


def set_high_power() -> tuple[bool, str]:
    try:
        from netmon.win_boost import win_list_power_plans, win_set_power_plan
        plans = win_list_power_plans()
        guid = _plan_guid(plans, "high", "بالا")
        if not guid:
            return False, "high performance plan not found"
        ok = bool(win_set_power_plan(guid))
        return (ok, plans.get(guid, "High performance") if ok
                else "could not switch power plan")
    except Exception as exc:
        return False, str(exc)


def set_ultimate_power() -> tuple[bool, str]:
    """Ultimate Performance plan; create it if missing (admin)."""
    try:
        from netmon.win_boost import win_list_power_plans, win_set_power_plan
        plans = win_list_power_plans()
        guid = _plan_guid(plans, "ultimate", "اولتیمیت")
        if not guid:
            ok, out = _run(["powercfg", "-duplicatescheme",
                            "e9a42b02-d5df-448d-aa00-03f14749eb61"])
            if not ok:
                return False, "ultimate plan not available: " + out[:80]
            plans = win_list_power_plans()
            guid = _plan_guid(plans, "ultimate", "اولتیمیت")
            if not guid:
                return False, "duplicate created but plan not found"
        ok = bool(win_set_power_plan(guid))
        return (ok, "Ultimate Performance" if ok
                else "could not switch power plan")
    except Exception as exc:
        return False, str(exc)


# ─── Background deprioritization ────────────────────────────────────────────
# Image names that must never be deprioritized (system, shells, self).
_KEEP_NORMAL = {
    "system", "idle", "registry", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "smss.exe", "svchost.exe", "explorer.exe",
    "dwm.exe", "fontdrvhost.exe", "audiodg.exe", "network_monitor4.exe",
    "networkmonitor4.exe", "python.exe", "pythonw.exe",
}


def _whitelist() -> set[str]:
    try:
        from app4 import settings as sm
        return {os.path.normcase(str(r[0])) for r in
                sm.load_settings().get("game_whitelist", []) if r}
    except Exception:
        return set()


def deprioritize_background() -> tuple[bool, str]:
    """Drop high-CPU, non-whitelisted background processes to BelowNormal."""
    keep = set(_KEEP_NORMAL)
    wl = _whitelist()
    # Prime CPU counters (first call returns 0.0), then sample again.
    for p in psutil.process_iter(["name"]):
        try:
            p.cpu_percent(interval=None)
        except Exception:
            continue
    import time as _t
    _t.sleep(0.25)
    touched = 0
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            name = (p.info.get("name") or "").lower()
            exe = os.path.normcase(p.info.get("exe") or "")
            if name in keep or (exe and exe in wl):
                continue
            if p.cpu_percent(interval=None) < 5.0:
                continue
            p.nice(getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 16384))
            touched += 1
        except Exception:
            continue
    return (touched > 0, f"{touched} background processes → BelowNormal")


# ─── QoS: per-app throttle + network priority ──────────────────────────────
def set_bandwidth_limit(exe: str, kbps: int,
                        direction: str = "both") -> tuple[bool, str]:
    """Throttle the exe's outbound bandwidth via NetQosPolicy (admin).

    Windows QoS only shapes outbound traffic per application; the limit is
    applied to the dominant direction (uploads / game download patches).
    """
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    kbps = max(64, min(1_000_000, int(kbps)))
    ok, out = _ps(
        f"Remove-NetQosPolicy -Name '{_QOS_THROTTLE}' -ErrorAction SilentlyContinue; "
        f"New-NetQosPolicy -Name '{_QOS_THROTTLE}' "
        f"-AppPathNameMatchCondition '{exe}' "
        f"-ThrottleRateActionBitsPerSecond {kbps * 1000} "
        f"-NetworkProfile All")
    return (ok, f"{os.path.basename(exe)} → {kbps} Kbps" if ok
            else (out or "QoS failed")[:120])


def clear_bandwidth_limit() -> tuple[bool, str]:
    _ps(f"Remove-NetQosPolicy -Name '{_QOS_THROTTLE}' "
        "-ErrorAction SilentlyContinue")
    return (True, "bandwidth limit cleared")


def enable_network_priority(exe: str) -> tuple[bool, str]:
    """Give the game's outbound traffic 802.1p priority 7."""
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    ok, out = _ps(
        f"Remove-NetQosPolicy -Name '{_QOS_PRIO}' -ErrorAction SilentlyContinue; "
        f"New-NetQosPolicy -Name '{_QOS_PRIO}' "
        f"-AppPathNameMatchCondition '{exe}' "
        f"-PriorityValue8021Action 7 -NetworkProfile All")
    return (ok, f"network priority 7 → {os.path.basename(exe)}" if ok
            else (out or "QoS failed")[:120])


def disable_network_priority() -> tuple[bool, str]:
    _ps(f"Remove-NetQosPolicy -Name '{_QOS_PRIO}' "
        "-ErrorAction SilentlyContinue")
    return (True, "network priority cleared")


def clear_qos_policies() -> tuple[bool, str]:
    """Remove every policy this app ever created (priority + throttle)."""
    _ps(f"Remove-NetQosPolicy -Name '{_QOS_PRIO}' -ErrorAction SilentlyContinue; "
        f"Remove-NetQosPolicy -Name '{_QOS_THROTTLE}' "
        "-ErrorAction SilentlyContinue")
    return (True, "all NetMon QoS policies removed")


# ─── Pause / resume safe services (one PowerShell call) ────────────────────
def _service_states(names: list[str]) -> dict[str, str]:
    if os.name != "nt":
        return {}
    arr = ",".join(f"'{n}'" for n in names)
    ok, out = _ps(
        f"foreach($n in @({arr})){{"
        "$s=Get-Service -Name $n -ErrorAction SilentlyContinue;"
        "if($s){$s.Name+'='+$s.Status}}}")
    states: dict[str, str] = {}
    for line in (out or "").splitlines():
        line = line.strip()
        if "=" in line:
            name, _, status = line.partition("=")
            states[name.strip()] = status.strip()
    return states


def pause_services() -> tuple[bool, list[str]]:
    """Stop the safe-to-pause services that are currently running."""
    if os.name != "nt":
        return False, []
    before = _service_states(PAUSABLE_SERVICES)
    running = [n for n, s in before.items() if s == "Running"]
    if not running:
        return False, []
    # One Stop-Service per service inside ONE PowerShell process: ~0.7 s total
    # instead of ~0.7 s × 5 separate process launches.
    arr = ",".join(f"'{n}'" for n in running)
    _ps(f"foreach($n in @({arr})){{"
        "Stop-Service -Name $n -Force -ErrorAction SilentlyContinue}")
    after = _service_states(running)
    stopped = [n for n in running if after.get(n) != "Running"]
    return (bool(stopped), stopped)


def resume_services(services: list[str] | None = None) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "windows only"
    targets = services if services else list(PAUSABLE_SERVICES)
    if not targets:
        return True, "nothing to resume"
    arr = ",".join(f"'{n}'" for n in targets)
    _ps(f"foreach($n in @({arr})){{"
        "Start-Service -Name $n -ErrorAction SilentlyContinue}")
    after = _service_states(targets)
    started = sum(1 for n in targets if after.get(n) == "Running")
    return (started > 0, f"{started}/{len(targets)} services resumed")


# ─── Universal application catalog ─────────────────────────────────────────
def list_running_apps() -> list[dict]:
    """Every running process with a real exe → catalog rows.

    Returns [{name, exe, pid, ram_mb}] sorted by RAM desc. Filters out
    system-internal processes with no exe path (not user-pickable).
    """
    rows: list[dict] = []
    for p in psutil.process_iter(["pid", "name", "exe", "memory_info"]):
        try:
            exe = p.info.get("exe") or ""
            if not exe:          # system-internal — not user-pickable
                continue
            mem = p.info.get("memory_info")
            rows.append({
                "name": p.info.get("name") or os.path.basename(exe),
                "exe": exe,
                "pid": p.info["pid"],
                "ram_mb": round((mem.rss / (1024 * 1024)) if mem else 0.0, 1),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied,
                psutil.ZombieProcess):
            continue
        except Exception:
            continue
    rows.sort(key=lambda r: r["ram_mb"], reverse=True)
    return rows


def list_installed_apps() -> list[tuple[str, str]]:
    """Uninstall-registry catalog → [(display_name, exe_path)]."""
    out: dict[str, str] = {}
    if os.name != "nt":
        return []
    try:
        import winreg
        keys = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            r"Software\Microsoft\Windows\CurrentVersion\Uninstall",
        )
        hives = (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER)
        for hive in hives:
            for sub in keys:
                try:
                    root = winreg.OpenKey(hive, sub)
                except OSError:
                    continue
                with root:
                    i = 0
                    while True:
                        try:
                            app_key = winreg.EnumKey(root, i)
                            i += 1
                        except OSError:
                            break
                        try:
                            with winreg.OpenKey(root, app_key) as ak:
                                name, _ = winreg.QueryValueEx(ak, "DisplayName")
                                raw, _ = winreg.QueryValueEx(ak, "DisplayIcon")
                        except OSError:
                            continue
                        if not name or not raw:
                            continue
                        # DisplayIcon is 'C:\\...\\app.exe,0' or a quoted path
                        exe = str(raw).split(",")[0].strip().strip('"')
                        if (not exe.lower().endswith(".exe")
                                or not os.path.isfile(exe)):
                            continue
                        out.setdefault(str(name).strip(), exe)
        return sorted(out.items())
    except Exception:
        return []


def throttle_background_apps(kbps: int = 1024) -> tuple[bool, str]:
    """QoS-cap non-whitelisted background apps while gaming (admin)."""
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    keep = set(_KEEP_NORMAL)
    wl = _whitelist()
    targets: list[str] = []
    for p in psutil.process_iter(["name", "exe"]):
        try:
            exe = p.info.get("exe") or ""
            name = (p.info.get("name") or "").lower()
            if not exe or name in keep or os.path.normcase(exe) in wl:
                continue
            if os.path.normcase(exe) not in targets:
                targets.append(os.path.normcase(exe))
        except Exception:
            continue
    if not targets:
        return False, "no background apps to cap"
    # Windows allows one throttle policy per app path; 10 keeps it sane.
    targets = targets[:10]
    ok = 0
    for exe in targets:
        if set_bandwidth_limit(exe, kbps)[0]:
            ok += 1
    return (ok > 0, f"{ok}/{len(targets)} background apps capped at {kbps} Kbps")


# ─── Full bundle ────────────────────────────────────────────────────────────
def full_boost(exe: str) -> dict:
    """One-click full boost.

    Returns ``{"ok": bool, "steps": [(key, ok, message), ...]}`` — the same
    shape the desktop tab and the phone panel both understand.
    """
    steps: list[tuple[str, bool, str]] = []
    for key, fn in (("power", set_high_power), ("ram", trim_ram),
                    ("priority", lambda: boost_all(exe)),
                    ("network", lambda: enable_network_priority(exe))):
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, str(exc)
        steps.append((key, bool(ok), str(msg)))
    ok = any(k == "priority" and v for k, v, _ in steps)
    return {"ok": ok, "steps": steps}
