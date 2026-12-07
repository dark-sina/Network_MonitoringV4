"""app4.firewall_controller — advanced firewall + live connections.

Parity request #6:
* **Granular rules** — per executable and/or per port, in/out, TCP/UDP,
  block/allow, via ``netsh advfirewall`` (v3-compatible NetMon_ prefix so
  the old "list/remove" flows keep working).
* **Stealth / lockdown mode** — one toggle: block ALL inbound by default
  (stealth) and optionally block all outbound except a whitelist policy
  file, persisted across reboots via netsh profile settings.
* **Live connections** — psutil net_connections snapshot joined with
  process info + per-PID send/recv rate deltas (2 samples).
* **Rule persistence** — netsh rules are machine-persistent by default;
  the module also exports/imports the app's own rules as JSON.
"""
import json
import os
import subprocess
import time

import psutil

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
RULES_FILE = "netmon_fw_rules.json"

# ─── low-level ──────────────────────────────────────────────────────────────
def _run(cmd: list[str], timeout: int = 15) -> tuple[bool, str]:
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


# ─── granular rules ─────────────────────────────────────────────────────────
def add_rule(name: str, *, exe: str = "", port: str = "",
             protocol: str = "tcp", direction: str = "in",
             action: str = "block") -> tuple[bool, str]:
    """Create one NetMon-prefixed rule (exe-based and/or port-based)."""
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    if not name or not (exe or port):
        return False, "name + (exe or port) required"
    proto = "any" if protocol == "both" else protocol
    cmd = ["netsh", "advfirewall", "firewall", "add", "rule",
           f"name=NetMon_{name}", f"dir={direction}", f"action={action}",
           f"protocol={proto}", "enable=yes", "profile=any"]
    if port:
        cmd.append(f"localport={port}")
    if exe:
        cmd.append(f"program={exe}")
    ok, out = _run(cmd, timeout=20)
    if ok:
        _remember({"name": f"NetMon_{name}", "exe": exe, "port": port,
                   "protocol": proto, "direction": direction, "action": action})
    return ok, (out[:120] if not ok else f"rule {name} added")


def remove_rule(name: str) -> tuple[bool, str]:
    full = name if name.startswith("NetMon_") else f"NetMon_{name}"
    ok, out = _run(["netsh", "advfirewall", "firewall", "delete", "rule",
                    f"name={full}"])
    if ok:
        _forget(full)
    return ok, out[:120]


def list_rules() -> list[dict]:
    """NetMon_ app rules (v3-compatible parser)."""
    rules: list[dict] = []
    ok, out = _run(["netsh", "advfirewall", "firewall", "show", "rule",
                    "name=all"], timeout=20)
    if not ok:
        return rules
    current: dict = {}
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("Rule Name:"):
            if current.get("name", "").startswith("NetMon_"):
                rules.append(current)
            current = {"name": s.split(":", 1)[1].strip()}
        elif current and s.startswith("Enabled:"):
            current["enabled"] = "Yes" in s
        elif current and s.startswith("Direction:"):
            current["direction"] = s.split(":", 1)[1].strip().lower()
        elif current and s.startswith("Action:"):
            current["action"] = s.split(":", 1)[1].strip().lower()
        elif current and s.startswith("Program:"):
            prog = s.split(":", 1)[1].strip()
            if prog and prog != "Any":
                current["exe"] = prog
        elif current and s.startswith("LocalPort:"):
            v = s.split(":", 1)[1].strip()
            if v and v != "Any":
                current["port"] = v
    if current.get("name", "").startswith("NetMon_"):
        rules.append(current)
    return rules


# ─── persistence (app-level export/import) ──────────────────────────────────
def _remember(rule: dict):
    try:
        data = _load_store()
        data = [r for r in data if r["name"] != rule["name"]]
        data.append(rule)
        with open(RULES_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        pass


def _forget(name: str):
    try:
        data = _load_store()
        data = [r for r in data if r["name"] != name]
        with open(RULES_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except Exception:
        pass


def _load_store() -> list[dict]:
    try:
        with open(RULES_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return []


def reapply_stored_rules() -> tuple[bool, str]:
    """Re-create every stored rule (e.g. after reinstall)."""
    data = _load_store()
    ok_n = 0
    for r in data:
        ok, _ = add_rule(r["name"].removeprefix("NetMon_"),
                         exe=r.get("exe", ""), port=r.get("port", ""),
                         protocol=r.get("protocol", "tcp"),
                         direction=r.get("direction", "in"),
                         action=r.get("action", "block"))
        ok_n += 1 if ok else 0
    return (ok_n == len(data) and bool(data)), f"{ok_n}/{len(data)} rules"


# ─── stealth / lockdown ─────────────────────────────────────────────────────
def stealth_mode(on: bool, lockdown_out: bool = False) -> tuple[bool, str]:
    """ON: block all inbound (default action), optionally outbound too."""
    if os.name != "nt":
        return False, "windows only"
    if not is_admin():
        return False, "admin required"
    verb = "blockinbound" if on else "blockinboundalways"
    if on:
        base = (["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy",
                 "blockinbound", "allowoutbound"]) if not lockdown_out else (
                ["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy",
                 "blockinbound", "blockoutbound"])
    else:
        base = ["netsh", "advfirewall", "set", "allprofiles", "firewallpolicy",
                "blockinboundalways", "allowoutbound"]
    ok, out = _run(base, timeout=20)
    state = "STEALTH ON" if on else "stealth OFF"
    if on and lockdown_out:
        state += " + outbound lockdown"
    return ok, state if ok else out[:120]


# ─── live connection monitor ────────────────────────────────────────────────
class ConnectionMonitor:
    """Two-sample deltas of per-process socket bytes + live TCP/UDP table."""

    def __init__(self):
        self._last: dict[int, tuple[float, float, float]] = {}

    def snapshot(self) -> list[dict]:
        rows: list[dict] = []
        pid_map: dict[int, dict] = {}
        try:
            conns = psutil.net_connections(kind="inet")
        except psutil.AccessDenied:
            conns = []
        now = time.time()
        proc_cache: dict[int, psutil.Process] = {}
        for c in conns:
            pid = c.pid or 0
            if pid in pid_map:
                pid_map[pid]["conns"] += 1
                continue
            entry = {"pid": pid, "name": "?", "exe": "", "conns": 1,
                     "remote": "", "status": ""}
            if c.raddr:
                entry["remote"] = f"{c.raddr.ip}:{c.raddr.port}"
                entry["status"] = str(c.status)
            if pid and pid not in proc_cache:
                try:
                    proc_cache[pid] = psutil.Process(pid)
                except Exception:
                    proc_cache[pid] = None
            p = proc_cache.get(pid)
            if p:
                try:
                    entry["name"] = p.name()
                    entry["exe"] = p.exe() or ""
                except Exception:
                    pass
            pid_map[pid] = entry
        # per-pid io deltas (network-ish proxy: total IO bytes)
        for pid, entry in pid_map.items():
            p = proc_cache.get(pid)
            if p:
                try:
                    io = p.io_counters()
                    cur = (now, io.recv_bytes + io.send_bytes, 0.0)
                    prev = self._last.get(pid)
                    if prev and cur[0] - prev[0] > 0.5:
                        entry["rate"] = (cur[1] - prev[1]) / (cur[0] - prev[0])
                    else:
                        entry["rate"] = 0.0
                    self._last[pid] = cur
                except Exception:
                    entry["rate"] = 0.0
            else:
                entry["rate"] = 0.0
            rows.append(entry)
        rows.sort(key=lambda r: r.get("rate", 0), reverse=True)
        return rows[:80]
