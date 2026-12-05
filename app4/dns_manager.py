"""app4.dns_manager — full "Set DNS" module (Windows netsh based).

Parity request #2:
* Presets for major providers (Cloudflare / Google / Quad9 / OpenDNS /
  AdGuard / Shecan / Electro / 403 / Radar) + custom IPv4/IPv6.
* Apply per active adapter via ``netsh interface ip set dns`` (admin).
* Verify current servers from the live adapter config.
* Latency benchmark of every preset (real UDP DNS queries, avg of 3).
* DNS cache flush via ``ipconfig /flushdns``.

All command wrappers are defensive: timeouts, hidden console, and every
function returns plain data (never raises) so the GUI stays responsive.
"""
import os
import socket
import struct
import subprocess
import time

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# ─── Provider presets ───────────────────────────────────────────────────────
DNS_PRESETS: list[dict] = [
    {"name": "Cloudflare", "ipv4": ["1.1.1.1", "1.0.0.1"],
     "ipv6": ["2606:4700:4700::1111", "2606:4700:4700::1001"], "note": "Fastest global anycast"},
    {"name": "Google", "ipv4": ["8.8.8.8", "8.8.4.4"],
     "ipv6": ["2001:4860:4860::8888", "2001:4860:4860::8844"], "note": "Reliable, widely cached"},
    {"name": "Quad9", "ipv4": ["9.9.9.9", "149.112.112.112"],
     "ipv6": ["2620:fe::fe", "2620:fe::9"], "note": "Blocks malware domains"},
    {"name": "OpenDNS", "ipv4": ["208.67.222.222", "208.67.220.220"],
     "ipv6": ["2620:119:35::35", "2620:119:53::53"], "note": "Cisco, family filter optional"},
    {"name": "AdGuard DNS", "ipv4": ["94.140.14.14", "94.140.15.15"],
     "ipv6": ["2a10:50c0::ad1:ff", "2a10:50c0::ad2:ff"], "note": "Blocks ads/trackers"},
    {"name": "شکن (Shecan)", "ipv4": ["178.22.122.100", "185.51.200.2"],
     "ipv6": [], "note": "Iranian anti-sanction resolver"},
    {"name": "الکترو (Electro)", "ipv4": ["78.157.42.100", "78.157.42.101"],
     "ipv6": [], "note": "Iranian anti-sanction resolver"},
    {"name": "403.online", "ipv4": ["10.202.10.202", "10.202.10.102"],
     "ipv6": [], "note": "Iranian anti-sanction resolver"},
    {"name": "Radar Game", "ipv4": ["10.202.10.10", "10.202.10.11"],
     "ipv6": [], "note": "Gaming-focused Iranian resolver"},
]

# ─── Low-level helpers ──────────────────────────────────────────────────────
def _run(cmd: list[str], timeout: int = 12) -> tuple[bool, str]:
    """Run a console command hidden; returns (ok, combined_output)."""
    try:
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        out = (res.stdout or "") + (res.stderr or "")
        return res.returncode == 0, out.strip()
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except FileNotFoundError:
        return False, f"not found: {cmd[0]}"
    except Exception as exc:  # defensive: never raise to GUI
        return False, str(exc)


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def active_adapter() -> str:
    """Best-effort name of the connected adapter (from the default route)."""
    ok, out = _run(["powershell", "-NoProfile", "-Command",
                    "(Get-NetRoute -DestinationPrefix '0.0.0.0/0' | "
                    "Sort-Object RouteMetric | Select-Object -First 1).InterfaceAlias"],
                   timeout=15)
    if ok and out:
        return out.splitlines()[-1].strip()
    # netsh fallback
    ok, out = _run(["netsh", "interface", "show", "interface"])
    if ok:
        for line in out.splitlines():
            if "Connected" in line or "متصل" in line:
                parts = line.split()
                if len(parts) >= 4:
                    return parts[-1]
    return ""


def list_adapters() -> list[str]:
    """All present network adapters, connected ones first.

    ``netsh interface show interface`` prints fixed-width columns (no
    colons), so the reliable source is Get-NetAdapter; netsh is only a
    fallback when PowerShell is unavailable.
    """
    names: list[str] = []
    ok, out = _run(["powershell", "-NoProfile", "-Command",
                    "Get-NetAdapter | Where-Object Status -ne 'Not Present' | "
                    "Sort-Object -Property @{Expression={$_.Status -eq 'Up'};"
                    "Descending=$true} | Select-Object -ExpandProperty Name"],
                   timeout=15)
    if ok and out:
        for line in out.splitlines():
            name = line.strip()
            if name and name not in names:
                names.append(name)
    if names:
        return names
    # netsh fallback: "Admin State  State  Type  Interface Name"
    ok, out = _run(["netsh", "interface", "show", "interface"])
    if ok:
        for line in out.splitlines():
            parts = line.split(None, 3)
            if len(parts) >= 4 and parts[0] in (
                    "Enabled", "Disabled", "فعال", "غیرفعال"):
                name = parts[3].strip()
                if name and name not in names:
                    names.append(name)
    return names


# ─── Current DNS (verify) ───────────────────────────────────────────────────
def current_dns(adapter: str = "") -> dict:
    """Return {'ipv4': [...], 'ipv6': [...]} currently set on the adapter."""
    adapter = adapter or active_adapter()
    result = {"adapter": adapter, "ipv4": [], "ipv6": []}
    if not adapter:
        return result
    ok, out = _run(["netsh", "interface", "ip", "show", "dns", f"name={adapter}"])
    if not ok:
        return result
    section = "ipv4"
    for line in out.splitlines():
        s = line.strip()
        if s.upper().startswith("IPV6") or ":" in s.split()[0:1]:
            section = "ipv6"
        m = [tok for tok in s.replace(":", " ").split()
             if tok.count(".") == 3 or ":" in tok and all(c in "0123456789abcdef:" for c in tok.lower())]
        for tok in m:
            if tok.count(".") == 3 and tok not in result["ipv4"]:
                result["ipv4"].append(tok)
            elif ":" in tok and len(tok) > 6 and tok not in result["ipv6"]:
                result["ipv6"].append(tok)
    return result


# ─── Apply / reset ──────────────────────────────────────────────────────────
def set_dns(adapter: str, ipv4: list[str], ipv6: list[str] | None = None) -> tuple[bool, str]:
    """Apply static DNS servers to the adapter (admin required)."""
    if os.name != "nt":
        return False, "فقط روی ویندوز پشتیبانی می‌شود"
    if not is_admin():
        return False, "برای تغییر DNS دسترسی مدیر لازم است — برنامه را Run as administrator اجرا کنید"
    adapter = adapter or active_adapter()
    if not adapter:
        return False, "آداپتور فعالی پیدا نشد"
    ipv6 = ipv6 or []

    if not ipv4 and not ipv6:
        return reset_dns(adapter)

    msgs: list[str] = []
    # IPv4 — first server = set, second = add
    for i, server in enumerate(ipv4[:2]):
        verb = "set dns" if i == 0 else "add dns"
        ok, out = _run(["netsh", "interface", "ip", verb,
                        f"name={adapter}", f"source=static", f"addr={server}",
                        "register=primary", "validate=no"], timeout=20)
        msgs.append(f"{server}: {'OK' if ok else out[:80]}")
        if not ok:
            return False, " | ".join(msgs)
    # IPv6 — best effort
    for i, server in enumerate(ipv6[:2]):
        verb = "set dns" if i == 0 else "add dns"
        _ok, out = _run(["netsh", "interface", "ipv6", verb,
                         f"name={adapter}", "source=static", f"addr={server}",
                         "register=primary", "validate=no"], timeout=20)
    flush_dns_cache()
    ver = current_dns(adapter)
    ok_all = bool(ver["ipv4"])
    return ok_all, f"IPv4={ver['ipv4']} IPv6={ver['ipv6']}"


def reset_dns(adapter: str = "") -> tuple[bool, str]:
    """Back to DHCP-provided DNS."""
    adapter = adapter or active_adapter()
    if not adapter:
        return False, "آداپتور فعالی پیدا نشد"
    if not is_admin():
        return False, "برای بازگردانی DNS دسترسی مدیر لازم است"
    ok1, o1 = _run(["netsh", "interface", "ip", "set", "dns",
                    f"name={adapter}", "source=dhcp", "validate=no"], timeout=20)
    ok2, o2 = _run(["netsh", "interface", "ipv6", "set", "dns",
                    f"name={adapter}", "source=dhcp", "validate=no"], timeout=20)
    flush_dns_cache()
    return (ok1 or ok2), f"DHCP restored (v4={ok1}, v6={ok2})"


def flush_dns_cache() -> tuple[bool, str]:
    ok, out = _run(["ipconfig", "/flushdns"], timeout=15)
    return ok, ("DNS cache flushed" if ok else out[:100])


# ─── Benchmark (real UDP DNS queries, avg of 3) ─────────────────────────────
def _dns_query_ms(server: str, host: str = "example.com", timeout: float = 1.5) -> float | None:
    """One minimal UDP DNS A query; returns round-trip ms or None."""
    try:
        tid = int(time.time() * 1000) & 0xFFFF
        q = struct.pack("!HHHHHH", tid, 0x0100, 1, 0, 0, 0)
        for part in host.split("."):
            q += bytes([len(part)]) + part.encode()
        q += b"\x00" + struct.pack("!HH", 1, 1)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(timeout)
        t0 = time.perf_counter()
        s.sendto(q, (server, 53))
        s.recvfrom(512)
        s.close()
        return (time.perf_counter() - t0) * 1000
    except Exception:
        return None


def benchmark(servers: list[str] | None = None, attempts: int = 3) -> list[dict]:
    """Benchmark preset + extra servers → sorted [{name, ip, ms, ok}]."""
    targets: list[tuple[str, str]] = []
    for p in DNS_PRESETS:
        for ip in p["ipv4"]:
            targets.append((p["name"], ip))
    for ip in (servers or []):
        targets.append(("Custom", ip))
    rows: list[dict] = []
    for name, ip in dict.fromkeys(targets):  # de-dup, keep order
        samples = [_dns_query_ms(ip) for _ in range(attempts)]
        good = [x for x in samples if x is not None]
        rows.append({"name": name, "ip": ip,
                     "ms": round(sum(good) / len(good), 1) if good else None,
                     "loss": f"{(attempts - len(good))}/{attempts}"})
        if _stop_flag():
            break
    rows.sort(key=lambda r: (r["ms"] is None, r["ms"] or 0))
    return rows


_stop = {"flag": False}

def stop_benchmark():
    _stop["flag"] = True

def _stop_flag() -> bool:
    if _stop["flag"]:
        _stop["flag"] = False
        return True
    return False
