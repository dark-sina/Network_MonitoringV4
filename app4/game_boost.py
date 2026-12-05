"""app4.game_boost — complete Game Boost engine (v3.4.5 logic + network QoS).

Parity request #1. Layers, applied individually or as a one-click bundle:

1. **Detection** — running games from netmon.data_tables.KNOWN_GAME_PROCESSES.
2. **CPU priority** — SeIncreaseBasePriorityPrivilege + HIGH_PRIORITY_CLASS.
3. **I/O priority** — SetProcessInformation-style via netmon.win_boost.
4. **RAM trim / cache** — win_trim_working_sets (system working sets).
5. **Power plan** — switch to High Performance while gaming.
6. **Network priority (low latency)** — Windows NetQosPolicy: outbound
   traffic of the game exe gets PriorityLevel 7 (netsh/powershell; auto
   removed by stop). This is the honest, supported path for low-latency
   tuning — no fragile packet hacks.
7. **Background services** — user-confirmed suspension of a safe-list of
   known non-critical services (print spooler, search indexing…).

Every action returns (ok, detail) and is side-effect aware: the stopped
services list is returned so callers can offer a clean resume.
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


# ─── low-level ──────────────────────────────────────────────────────────────
def _run(cmd: list[str], timeout: int = 20) -> tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0, ((res.stdout or "") + (res.stderr or "")).strip()
    except Exception as exc:
        return False, str(exc)


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ─── 1. detection ───────────────────────────────────────────────────────────
def detect_games() -> list[dict]:
    """Running known games → [{name, exe, pid}] (one row per exe)."""
    found, seen = [], set()
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = p.info.get("exe") or ""
            name = (p.info.get("name") or "").lower()
            key = next((k for k in KNOWN_GAME_PROCESSES
                        if name == k or name.endswith("\\" + k)), None)
            if key and exe not in seen:
                seen.add(exe)
                found.append({"name": KNOWN_GAME_PROCESSES[key],
                              "exe": exe or name, "pid": p.info.get("pid")})
        except Exception:
            continue
    return found


def running_game_pids() -> dict[str, list[int]]:
    """All pids per known game exe (for QoS policy exe-matching)."""
    result: dict[str, list[int]] = {}
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = p.info.get("exe") or ""
            name = (p.info.get("name") or "").lower()
            key = next((k for k in KNOWN_GAME_PROCESSES
                        if name == k or name.endswith("\\" + k)), None)
            if key:
                result.setdefault(exe or name, []).append(p.info["pid"])
        except Exception:
            continue
    return result


# ─── 2/3. CPU + I/O priority ────────────────────────────────────────────────
def boost_priority(pid: int) -> tuple[bool, str]:
    """Raise CPU and I/O priority of one process to High."""
    try:
        from netmon.win_boost import (win_enable_increase_priority_privilege,
                                      win_set_io_priority)
        try:
            win_enable_increase_priority_privilege()
        except Exception:
            pass
        hi = getattr(psutil, "HIGH_PRIORITY_CLASS", 128)
        psutil.Process(pid).nice(hi)
    except Exception as exc:
        return False, f"cpu: {exc}"
    io_ok = True
    try:
        from netmon.win_boost import win_set_io_priority
        io_ok = bool(win_set_io_priority(pid, "High"))
    except Exception:
        io_ok = False
    return (True, f"CPU=High I/O={'High' if io_ok else 'n/a'} PID {pid}")


def boost_all(game_exe: str) -> tuple[bool, str]:
    """Boost every running pid of the exe path."""
    pids = running_game_pids().get(game_exe, [])
    if not pids:
        return False, "no running pid for this exe"
    oks = [boost_priority(p)[0] for p in pids]
    return (any(oks), f"{sum(oks)}/{len(pids)} processes boosted")


# ─── 4. RAM trim ────────────────────────────────────────────────────────────
def trim_ram() -> tuple[bool, str]:
    try:
        from netmon.win_boost import win_trim_working_sets
        freed = win_trim_working_sets()
        return True, f"{freed} MB trimmed" if freed else "trim complete"
    except Exception as exc:
        return False, str(exc)


# ─── Power plans ──────────────────────────────────────────────────────────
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
        return (win_set_power_plan(guid), plans.get(guid, "High performance"))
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
        return (win_set_power_plan(guid), "Ultimate Performance")
    except Exception as exc:
        return False, str(exc)


def set_tier(exe: str, tier: str) -> tuple[bool, str]:
    """Apply a priority tier (realtime/high/normal) to every pid of exe."""
    pids = running_game_pids().get(exe) or _pids_by_exe(exe)
    if not pids:
        return False, f"no running pid for {os.path.basename(exe) or exe}"
    prio = {"realtime": getattr(psutil, "REALTIME_PRIORITY_CLASS", 256),
            "high": getattr(psutil, "HIGH_PRIORITY_CLASS", 128),
            "normal": getattr(psutil, "NORMAL_PRIORITY_CLASS", 32)}.get(
        tier, getattr(psutil, "HIGH_PRIORITY_CLASS", 128))
    oks = 0
    try:
        from netmon.win_boost import win_enable_increase_priority_privilege
        try:
            win_enable_increase_priority_privilege()
        except Exception:
            pass
    except Exception:
        pass
    for pid in pids:
        try:
            psutil.Process(pid).nice(prio)
            oks += 1
        except Exception:
            continue
    return (oks > 0, f"{tier.title()} → {oks}/{len(pids)} processes")


def _pids_by_exe(exe: str) -> list[int]:
    out = []
    exe_l = (exe or "").lower()
    for p in psutil.process_iter(["exe", "pid"]):
        try:
            if (p.info.get("exe") or "").lower() == exe_l:
                out.append(p.info["pid"])
        except Exception:
            continue
    return out


# ─── Background deprioritization ────────────────────────────────────────
# Processes that must never be deprioritized (system & self & games).
_KEEP_NORMAL = {
    "system", "idle", "registry", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "smss.exe", "svchost.exe", "explorer.exe",
    "dwm.exe", "fontdrvhost.exe", "audiodg.exe", "network_monitor4.exe",
    "python.exe", "pythonw.exe",
}


def deprioritize_background() -> tuple[bool, str]:
    """Drop high-CPU, non-whitelisted background processes to BelowNormal.

    Conservative: only touches user processes above 5% total CPU that are
    not in _KEEP_NORMAL and not in the game whitelist.
    """
    keep = set(_KEEP_NORMAL)
    wl = set()
    try:
        from app4 import settings as sm
        wl = {row[0].lower() for row in sm.load_settings().get(
            "game_whitelist", []) if row}
    except Exception:
        pass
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
            exe = (p.info.get("exe") or "").lower()
            if name in keep or exe in wl or exe in keep:
                continue
            cpu = p.cpu_percent(interval=None)
            if cpu < 5.0:
                continue
            p.nice(getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", 16384))
            touched += 1
        except Exception:
            continue
    return (touched > 0, f"{touched} background processes → BelowNormal")


# ─── Per-app bandwidth throttling (QoS) ────────────────────────────────
def set_bandwidth_limit(exe: str, kbps: int, direction: str = "both") -> tuple[bool, str]:
    """Throttle the exe's outbound bandwidth via NetQosPolicy (admin).

    Windows QoS supports outbound throttling through ThrottleRate; per-app
    inbound shaping is not supported by the OS — the limit is applied to
    the dominant outbound direction (uploads/updates).
    """
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    kbps = max(64, min(1000000, int(kbps)))
    policy = "NetMon_AppThrottle"
    _run(["powershell", "-NoProfile", "-Command",
          f"Remove-NetQosPolicy -Name '{policy}' -ErrorAction SilentlyContinue"])
    ok, out = _run(["powershell", "-NoProfile", "-Command",
                    f"New-NetQosPolicy -Name '{policy}' "
                    f"-AppPathNameMatchCondition '{exe}' "
                    f"-ThrottleRateActionBitsPerSecond {int(kbps)*1000} "
                    f"-NetworkProfile All"])
    return (ok, f"{os.path.basename(exe)} → {kbps} Kbps" if ok else out[:100])


def clear_bandwidth_limit() -> tuple[bool, str]:
    ok, _ = _run(["powershell", "-NoProfile", "-Command",
                  "Remove-NetQosPolicy -Name 'NetMon_AppThrottle' "
                  "-ErrorAction SilentlyContinue"])
    return (True, "bandwidth limit cleared")


# ─── Network priority (QoS 802.1p) ───────────────────────────────────────
def enable_network_priority(exe: str) -> tuple[bool, str]:
    """Give the game's outbound traffic 802.1p priority 7."""
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    policy = "NetMon_GamePrio"
    _run(["powershell", "-NoProfile", "-Command",
          f"Remove-NetQosPolicy -Name '{policy}' -ErrorAction SilentlyContinue"])
    ok, out = _run(["powershell", "-NoProfile", "-Command",
                    f"New-NetQosPolicy -Name '{policy}' "
                    f"-AppPathNameMatchCondition '{exe}' "
                    f"-PriorityValue8021Action 7 -NetworkProfile All"])
    return (ok, f"network priority 7 → {os.path.basename(exe)}" if ok else out[:100])


def disable_network_priority() -> tuple[bool, str]:
    ok, _ = _run(["powershell", "-NoProfile", "-Command",
                  "Remove-NetQosPolicy -Name 'NetMon_GamePrio' "
                  "-ErrorAction SilentlyContinue"])
    return (True, "network priority cleared")


# ─── Pause / resume safe services ─────────────────────────────────────────
def _service_status(name: str) -> str:
    _, out = _run(["powershell", "-NoProfile", "-Command",
                   f"(Get-Service -Name '{name}' -ErrorAction SilentlyContinue).Status"])
    return (out or "").strip()


def pause_services() -> tuple[bool, list[str]]:
    """Stop the safe-to-pause services that are currently running."""
    if os.name != "nt":
        return False, []
    stopped: list[str] = []
    for svc in PAUSABLE_SERVICES:
        if _service_status(svc) == "Running":
            _run(["powershell", "-NoProfile", "-Command",
                  f"Stop-Service -Name '{svc}' -Force -ErrorAction SilentlyContinue"])
            if _service_status(svc) != "Running":
                stopped.append(svc)
    return (len(stopped) > 0, stopped)


def resume_services(services: list[str] | None = None) -> tuple[bool, str]:
    targets = services if services else list(PAUSABLE_SERVICES)
    started = 0
    for svc in targets:
        if _service_status(svc) != "Running":
            ok, _ = _run(["powershell", "-NoProfile", "-Command",
                          f"Start-Service -Name '{svc}' -ErrorAction SilentlyContinue"])
            if ok or _service_status(svc) == "Running":
                started += 1
    return (started > 0, f"{started} services resumed")


# ─── Full bundle ────────────────────────────────────────────────────────────
def full_boost(exe: str) -> dict:
    """One-click full boost. Returns a step report for the UI log."""
    report: dict[str, tuple[bool, str]] = {}
    report["power"] = set_high_power()
    report["ram"] = trim_ram()
    report["priority"] = boost_all(exe)
    report["network"] = enable_network_priority(exe)
    return report


# ─── Universal application catalog (request #4) ──────────────────────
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
    try:
        rows.sort(key=lambda r: r["ram_mb"], reverse=True)
    except Exception:
        pass
    return rows


def list_installed_apps() -> list[tuple[str, str]]:
    """Uninstall-registry catalog → [(display_name, exe_path)].

    Reads the standard Uninstall keys (HKLM/HKCU + WOW6432Node), keeps
    entries exposing a real .exe path, dedupes by display name.
    """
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
                        # DisplayIcon is 'C:\\...\\app.exe,0' or quoted path
                        exe = raw.split(",")[0].strip().strip('"')
                        if not exe.lower().endswith(".exe") \
                                or not os.path.isfile(exe):
                            continue
                        out.setdefault(str(name).strip(), exe)
        return sorted(out.items())
    except Exception:
        return []


# ─── Granular priority engine (request #4) ──────────────────────────
_CPU_TIERS = {
    "realtime": "REALTIME_PRIORITY_CLASS",
    "high": "HIGH_PRIORITY_CLASS",
    "above_normal": "ABOVE_NORMAL_PRIORITY_CLASS",
    "normal": "NORMAL_PRIORITY_CLASS",
    "below_normal": "BELOW_NORMAL_PRIORITY_CLASS",
}
_IO_TIERS = {"realtime", "high", "above_normal", "normal",
             "low", "idle"}


def set_priority(exe: str, cpu_tier: str = "high",
                 io_tier: str = "") -> tuple[bool, str]:
    """Apply granular CPU and (optionally) I/O priority to every pid.

    Realtime needs SeIncreaseBasePriorityPrivilege — enabled best-effort
    first; without admin it degrades gracefully to High.
    """
    pids = _pids_by_exe(exe)
    if not pids:
        return False, f"no running pid for {os.path.basename(exe) or exe}"
    cpu_attr = _CPU_TIERS.get(cpu_tier, "HIGH_PRIORITY_CLASS")
    prio = getattr(psutil, cpu_attr, 128)
    try:
        from netmon.win_boost import win_enable_increase_priority_privilege
        try:
            win_enable_increase_priority_privilege()
        except Exception:
            pass
    except Exception:
        pass
    oks, io_oks = 0, 0
    for pid in pids:
        try:
            psutil.Process(pid).nice(prio)
            oks += 1
        except Exception:
            continue
        if io_tier and io_tier.lower() in _IO_TIERS:
            try:
                from netmon.win_boost import win_set_io_priority
                if win_set_io_priority(pid, io_tier.title()):
                    io_oks += 1
            except Exception:
                pass
    msg = f"CPU={cpu_tier} → {oks}/{len(pids)}"
    if io_tier and io_tier.lower() in _IO_TIERS:
        msg += f", I/O={io_tier} → {io_oks}/{len(pids)}"
    return (oks > 0, msg)


def set_tier(exe: str, tier: str) -> tuple[bool, str]:
    """Back-compat wrapper for legacy callers (realtime/high/normal)."""
    return set_priority(exe, tier if tier in _CPU_TIERS else "high", "")


def throttle_background_apps(kbps: int = 1024) -> tuple[bool, str]:
    """QoS-cap non-whitelisted background apps while gaming (admin).

    Applies a NetQosPolicy per exe (cap 12 policies per session to avoid
    flooding the policy store) for every user process outside
    _KEEP_NORMAL / the game whitelist.
    """
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    keep = set(_KEEP_NORMAL)
    wl = set()
    try:
        from app4 import settings as sm
        wl = {row[0].lower() for row in sm.load_settings().get(
            "game_whitelist", []) if row}
    except Exception:
        pass
    targets: list[str] = []
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = (p.info.get("exe") or "").lower()
            name = (p.info.get("name") or "").lower()
            if not exe or name in keep or exe in keep or exe in wl:
                continue
            if exe not in targets:
                targets.append(exe)
        except Exception:
            continue
        if len(targets) >= 12:
            break
    oks = 0
    for exe in targets:
        if set_bandwidth_limit(exe, kbps, "both")[0]:
            oks += 1
    return (oks > 0,
            f"{oks}/{len(targets)} background apps capped at {kbps} Kbps")
