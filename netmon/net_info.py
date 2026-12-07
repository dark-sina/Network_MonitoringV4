"""
netmon.net_info
──────────────────
OS-level network information lookups (default gateway + DNS servers,
WiFi SSID/signal, adapter MAC address), each with a short TTL cache
since they shell out to slow OS commands.
"""
from netmon._base import *
from netmon.icmp import *

# ─── Subprocess result caches (30s TTL) ──────────────────────────────────
_gw_dns_cache: tuple[str, str] | None = None
_gw_dns_ts: float = 0.0
_wifi_cache: dict | None = None
_wifi_ts: float = 0.0
_CACHE_TTL = 30.0  # seconds


def get_gateway_and_dns() -> tuple[str, str]:
    """
    Cross-platform: fetch default gateway and DNS servers.
    Cached for 30s to avoid repeated subprocess calls.
    Returns (gateway, dns).
    """
    global _gw_dns_cache, _gw_dns_ts
    if _gw_dns_cache is not None and (time.time() - _gw_dns_ts) < _CACHE_TTL:
        return _gw_dns_cache

    gw = "—"
    dns = "—"
    try:
        if IS_WINDOWS:
            out = subprocess.check_output(
                ["ipconfig", "/all"],
                creationflags=CREATION_FLAGS,
                timeout=5,
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", errors="ignore")
            for line in out.splitlines():
                if "Default Gateway" in line and ":" in line:
                    val = line.split(":", 1)[-1].strip()
                    if val and val != "—":
                        gw = val
                if "DNS Servers" in line and ":" in line:
                    val = line.split(":", 1)[-1].strip()
                    if val:
                        dns = val
        elif IS_LINUX:
            out = subprocess.check_output(
                ["ip", "route"], timeout=3, stderr=subprocess.DEVNULL
            ).decode()
            m = re.search(r"default via ([\d.]+)", out)
            if m:
                gw = m.group(1)
            # Read /etc/resolv.conf for DNS
            with open("/etc/resolv.conf") as f:
                for line in f:
                    if line.startswith("nameserver"):
                        dns = line.split()[1]
                        break
        elif IS_MACOS:
            out = subprocess.check_output(
                ["netstat", "-rn"], timeout=3, stderr=subprocess.DEVNULL
            ).decode()
            for line in out.splitlines():
                if line.startswith("default"):
                    gw = line.split()[1]
                    break
    except Exception as exc:
        log.debug("gateway/dns fetch error: %s", exc)
    _gw_dns_cache = (gw, dns)
    _gw_dns_ts = time.time()
    return gw, dns


def get_wifi_info() -> dict:
    """Cross-platform WiFi SSID / signal strength. Cached for 30s."""
    global _wifi_cache, _wifi_ts
    if _wifi_cache is not None and (time.time() - _wifi_ts) < _CACHE_TTL:
        return _wifi_cache

    info = {"ssid": "—", "signal": "—", "conn_type": "—"}
    try:
        if IS_WINDOWS:
            out = subprocess.check_output(
                ["netsh", "wlan", "show", "interfaces"],
                creationflags=CREATION_FLAGS,
                timeout=4,
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", errors="ignore")
            for line in out.splitlines():
                if "SSID" in line and "BSSID" not in line and ":" in line:
                    info["ssid"] = line.split(":", 1)[-1].strip()
                    info["conn_type"] = "WiFi"
                if "Signal" in line and "%" in line:
                    pct_str = re.search(r"(\d+)\s*%", line)
                    if pct_str:
                        pct = int(pct_str.group(1))
                        info["signal"] = f"{pct}% ({signal_quality(pct)})"
        elif IS_LINUX:
            out = (
                subprocess.check_output(
                    ["iwgetid", "-r"], timeout=3, stderr=subprocess.DEVNULL
                )
                .decode()
                .strip()
            )
            if out:
                info["ssid"] = out
                info["conn_type"] = "WiFi"
        elif IS_MACOS:
            out = subprocess.check_output(
                [
                    "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport",
                    "-I",
                ],
                timeout=3,
                stderr=subprocess.DEVNULL,
            ).decode()
            for line in out.splitlines():
                if " SSID:" in line:
                    info["ssid"] = line.split(":")[-1].strip()
                    info["conn_type"] = "WiFi"
    except Exception as exc:
        log.debug("wifi info error: %s", exc)
    _wifi_cache = info
    _wifi_ts = time.time()
    return info


def get_mac_address(adapter_name: str = None) -> str:
    """
    Get MAC address reliably cross-platform.
    Falls back to system commands if psutil fails.
    """
    try:
        if_addrs = psutil.net_if_addrs()

        # Try to find MAC from psutil
        for name in if_addrs:
            if adapter_name and name != adapter_name:
                continue
            for a in if_addrs[name]:
                # Windows: family is -1, Unix: family is 17/18, or socket.AF_LINK/AF_PACKET
                # Check by numeric value and also by string comparison
                fam_name = a.family.name if hasattr(a.family, "name") else str(a.family)

                if (
                    a.family in (-1, 17, 18, 33)
                    or "LINK" in fam_name
                    or "PACKET" in fam_name
                ):
                    mac = a.address
                    # Normalize MAC format: convert dashes to colons if needed
                    if mac and "-" in mac:
                        mac = mac.replace("-", ":")
                    if mac and mac != "—":
                        return mac

        # Fallback: use system commands
        if IS_WINDOWS:
            try:
                out = subprocess.check_output(
                    ["getmac"],
                    creationflags=CREATION_FLAGS,
                    timeout=3,
                    stderr=subprocess.DEVNULL,
                ).decode("utf-8", errors="ignore")
                for line in out.splitlines():
                    line = line.strip()
                    if line and not line.startswith("Physical"):
                        # Extract MAC from "Physical Address" line
                        parts = line.split()
                        for part in parts:
                            if "-" in part and len(part.replace("-", "")) == 12:
                                return part.replace("-", ":").upper()
            except Exception:
                pass
        elif IS_LINUX:
            try:
                out = subprocess.check_output(
                    ["ip", "link"], timeout=3, stderr=subprocess.DEVNULL
                ).decode()
                for line in out.splitlines():
                    if "link/ether" in line:
                        parts = line.split()
                        for i, part in enumerate(parts):
                            if part == "link/ether" and i + 1 < len(parts):
                                return parts[i + 1]
            except Exception:
                pass
        elif IS_MACOS:
            try:
                out = subprocess.check_output(
                    ["ifconfig"], timeout=3, stderr=subprocess.DEVNULL
                ).decode()
                for line in out.splitlines():
                    if "lladdr" in line or "ether" in line:
                        parts = line.split()
                        for part in parts:
                            if ":" in part and len(part.replace(":", "")) == 12:
                                return part
            except Exception:
                pass
    except Exception as exc:
        log.debug("get_mac_address error: %s", exc)

    return "—"


__all__ = [n for n in list(globals()) if not n.startswith("__")]
