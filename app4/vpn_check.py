"""app4.vpn_check — VPN tunnel detection, exit IP and DNS leak test.

Three questions, three independent answers:

tunnel
    Is traffic currently routed through a VPN/tunnel adapter? We look for
    adapters whose name matches the usual tunnel drivers (WireGuard/Wintun,
    OpenVPN TAP, Tailscale, Hiddify/Clash/Sing-box, ...) and then check
    whether the *default route* actually belongs to one of them — a leftover
    "TAP-Windows Adapter" with no route is not a VPN connection.

exit IP
    ``ipwho.is`` (fallback ``ipapi.co``) answers with the address the outside
    world sees. If that changes while the tunnel is up, the exit node
    changed (or dropped) and ``VpnEngine`` raises an alert.

DNS leak
    ``bash.ws`` resolves a batch of unique ``dnsleaktest.com`` subdomains
    through the *system* resolver and then reports which DNS servers answered
    and where they are. If one of them is in a different country than the
    exit IP, DNS is leaving the tunnel — the classic leak.

Every network call has a short timeout and fails soft: a dead endpoint makes
the check report "unknown", never freeze the UI or fake a result.
"""
import ipaddress
import json
import re
import socket
import subprocess
import time
import urllib.request
import uuid

try:
    import psutil
except Exception:                       # pragma: no cover - psutil always ships
    psutil = None

from netmon._base import CREATION_FLAGS, IS_WINDOWS

# Exit IP: several independent echo services, majority vote. A single
# provider can be reached through a different path than the rest of the
# machine's traffic (Iranian ISPs in particular proxy some CDNs), so one
# answer is not trustworthy — see public_ip_votes().
EXIT_IP_SOURCES = (
    ("https://api64.ipify.org?format=json", "json"),
    ("https://checkip.amazonaws.com", "text"),
    ("https://ident.me", "text"),
    ("https://icanhazip.com", "text"),
    ("https://1.1.1.1/cdn-cgi/trace", "trace"),
    ("https://api.ipify.org?format=json", "json"),
)
GEO_URLS = ("https://ipwho.is/{ip}", "https://ipapi.co/{ip}/json/")
LEAK_HOST = "dnsleaktest.com"
LEAK_API = "https://bash.ws/dnsleak/test/{token}?json"
LEAK_PROBES = 6
DEFAULT_INTERVAL = 90.0
LEAK_EVERY = 600.0

# Adapter names of the common tunnel drivers. Matched case-insensitively;
# ``tun``/``tap`` only count as whole words so "TAP-Windows" matches but a
# name like "Ethernet 2" does not.
TUNNEL_HINTS = re.compile(
    r"(vpn|wireguard|wintun|openvpn|tailscale|zerotier|hamachi|radmin|"
    r"softether|proton|nordlynx|mullvad|warp|hiddify|nekoray|clash|"
    r"sing.?box|v2ray|xray|shadowsocks|outline|globalprotect|anyconnect|"
    r"(^|[^a-z])(tun|tap)([^a-z]|$))", re.I)


def is_tunnel_name(name: str) -> bool:
    return bool(TUNNEL_HINTS.search(name or ""))


def _http_json(url: str, timeout: float = 8.0):
    req = urllib.request.Request(url, headers={
        "User-Agent": "NetworkMonitor4/4.1 (+vpn-check)",
        "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read(200_000).decode("utf-8", "ignore"))


def _http_text(url: str, timeout: float = 6.0) -> str:
    req = urllib.request.Request(url, headers={
        "User-Agent": "curl/8 NetworkMonitor4/4.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read(20_000).decode("utf-8", "ignore")


# ── adapters and routing ─────────────────────────────────────────────────
def _ipv4_of(addrs) -> list[str]:
    out = []
    for a in addrs:
        try:
            ip = ipaddress.ip_address(a.address.split("%")[0])
        except Exception:
            continue
        if ip.version != 4 or ip.is_loopback or ip.is_link_local:
            continue
        out.append(str(ip))
    return out


def detect_tunnels() -> list[dict]:
    """Every up tunnel adapter with its IPv4 addresses."""
    if psutil is None:
        return []
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
    except Exception:
        return []
    found = []
    for name, entries in addrs.items():
        if not is_tunnel_name(name):
            continue
        up = True
        try:
            up = bool(stats.get(name).isup) if stats.get(name) else True
        except Exception:
            up = True
        ips = _ipv4_of(entries)
        found.append({"name": name, "ips": ips, "up": up})
    return found


def default_route_interface_ip() -> str | None:
    """IPv4 of the interface that carries the default route."""
    try:
        if IS_WINDOWS:
            out = subprocess.check_output(
                ["route", "print", "-4", "0.0.0.0"],
                creationflags=CREATION_FLAGS, timeout=4,
                stderr=subprocess.DEVNULL).decode("utf-8", "ignore")
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 5 and parts[0] == "0.0.0.0" and parts[1] == "0.0.0.0":
                    try:
                        ipaddress.ip_address(parts[3])
                    except Exception:
                        continue
                    return parts[3]
        else:
            out = subprocess.check_output(
                ["ip", "route", "get", "1.1.1.1"], timeout=4,
                stderr=subprocess.DEVNULL).decode()
            m = re.search(r"src\s+([\d.]+)", out)
            if m:
                return m.group(1)
    except Exception:
        return None
    return None


# ── DNS servers ──────────────────────────────────────────────────────────
def system_dns_servers() -> list[str]:
    """All configured DNS server addresses (not just the first one)."""
    servers: list[str] = []
    try:
        if IS_WINDOWS:
            out = subprocess.check_output(
                ["ipconfig", "/all"], creationflags=CREATION_FLAGS,
                timeout=6, stderr=subprocess.DEVNULL).decode("utf-8", "ignore")
            collecting = False
            for line in out.splitlines():
                if "DNS Servers" in line:
                    collecting = True
                    val = line.split(":", 1)[-1].strip()
                    if val:
                        servers.append(val)
                    continue
                if collecting:
                    val = line.strip()
                    try:
                        ipaddress.ip_address(val)
                    except Exception:
                        collecting = False
                        continue
                    servers.append(val)
        else:
            with open("/etc/resolv.conf", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    if line.startswith("nameserver"):
                        servers.append(line.split()[1])
    except Exception:
        pass
    seen, unique = set(), []
    for s in servers:
        if s not in seen:
            seen.add(s)
            unique.append(s)
    return unique


# ── exit IP and leak test ────────────────────────────────────────────────
def _normalise_exit(data: dict) -> dict | None:
    if not isinstance(data, dict):
        return None
    ip = data.get("ip") or data.get("query")
    if not ip:
        return None
    connection = data.get("connection")
    isp = data.get("isp") or data.get("org") or ""
    if not isp and isinstance(connection, dict):
        isp = connection.get("isp") or connection.get("org") or ""
    return {
        "ip": ip,
        "country": data.get("country") or data.get("country_name") or "",
        "country_code": (data.get("country_code") or "").upper(),
        "city": data.get("city") or "",
        "isp": isp,
        "ts": time.time(),
    }


def _ip_from_source(url: str, kind: str, timeout: float) -> str:
    text = _http_text(url, timeout).strip()
    if kind == "json":
        return str(json.loads(text).get("ip") or "").strip()
    if kind == "trace":
        for line in text.splitlines():
            if line.startswith("ip="):
                return line.split("=", 1)[1].strip()
        return ""
    return text.split()[0] if text.split() else ""


def public_ip_votes(timeout: float = 6.0) -> dict[str, int]:
    """{ip: number of independent services that reported it}."""
    votes: dict[str, int] = {}
    for url, kind in EXIT_IP_SOURCES:
        try:
            ip = _ip_from_source(url, kind, timeout)
            ipaddress.ip_address(ip)
        except Exception:
            continue
        votes[ip] = votes.get(ip, 0) + 1
    return votes


def consensus_public_ip(timeout: float = 6.0) -> tuple[str | None, dict[str, int]]:
    """The address most providers agree on (ties keep source priority)."""
    votes = public_ip_votes(timeout)
    if not votes:
        return None, {}
    best = max(votes.items(), key=lambda kv: kv[1])[0]
    return best, votes


def _geo_lookup(ip: str, timeout: float = 8.0) -> dict | None:
    for template in GEO_URLS:
        try:
            info = _normalise_exit(_http_json(template.format(ip=ip), timeout))
        except Exception:
            continue
        if info:
            return info
    return None


def external_ip(timeout: float = 8.0) -> dict | None:
    """Consensus exit IP, then country/city/ISP looked up for that exact IP."""
    ip, votes = consensus_public_ip(timeout)
    if not ip:
        return None
    info = _geo_lookup(ip, timeout) or {}
    info.update({"ip": ip, "ts": time.time(), "votes": votes})
    return info


def dns_leak_test(timeout: float = 8.0, probes: int = LEAK_PROBES,
                  exit_country: str | None = None) -> dict:
    """Resolve unique names via the system resolver and ask bash.ws who saw them."""
    token = uuid.uuid4().hex[:12]
    for i in range(probes):
        try:
            socket.getaddrinfo(f"{token}-{i}.{LEAK_HOST}", None)
        except Exception:
            pass
    try:
        raw = _http_json(LEAK_API.format(token=token), timeout)
    except Exception as exc:
        return {"servers": [], "leak": None, "error": f"{type(exc).__name__}: {exc}"}
    if isinstance(raw, dict):
        return {"servers": [], "leak": None,
                "error": raw.get("error") or "no result"}
    servers = []
    for row in raw or []:
        if not isinstance(row, dict):
            continue
        if row.get("type") and row.get("type") != "dns":
            continue
        servers.append({
            "ip": row.get("ip", ""),
            "country": row.get("country_name") or row.get("country", ""),
            "country_code": (row.get("country_code") or "").upper(),
            "asn": row.get("asn") or "",
        })
    if not servers:
        return {"servers": [], "leak": None, "error": "no DNS servers reported"}
    if exit_country:
        leak = any(s["country_code"] and s["country_code"] != exit_country
                   for s in servers)
    else:
        leak = None
    return {"servers": servers, "leak": leak, "error": None}


def local_dns_verdict(tunnel: bool, servers: list[str]) -> bool | None:
    """Offline leak verdict from the resolver addresses alone.

    With a tunnel up, a private/LAN resolver means the query goes to the
    router/ISP *outside* the tunnel — the classic leak. Public resolvers are
    considered inside the tunnel (a full-tunnel VPN carries them too); with no
    tunnel the question is meaningless.
    """
    if not tunnel:
        return None
    for server in servers:
        try:
            ip = ipaddress.ip_address(server)
        except Exception:
            continue
        if ip.is_private or ip.is_loopback:
            return True
    return False


def check_vpn(do_leak: bool = True) -> dict:
    """One complete snapshot for the tab / engine."""
    tunnels = detect_tunnels()
    route_ip = default_route_interface_ip()
    via_tunnel = any(route_ip and route_ip in t["ips"] and t["up"]
                     for t in tunnels)
    exit_info = external_ip()
    dns = system_dns_servers()
    leak = None
    if do_leak:
        leak = dns_leak_test(exit_country=(exit_info or {}).get("country_code"))
    local = local_dns_verdict(via_tunnel, dns)
    if leak is not None:
        # The routing verdict is deterministic; bash.ws only refines it.
        leak["local"] = local
        if local is True:
            leak["leak"] = True
        elif leak.get("leak") is None:
            leak["leak"] = local
    return {
        "tunnels": [t["name"] for t in tunnels if t["up"]],
        "tunnel": bool(tunnels) and via_tunnel,
        "route_ip": route_ip,
        "exit": exit_info,
        "dns": dns,
        "leak": leak,
        "leak_local": local,
        "ts": time.time(),
    }


class VpnEngine:
    """Plain-worker poller; ``VpnTab`` puts it on a QThread.

    Kept free of Qt so the checks can be tested without a display.
    """

    def __init__(self, interval: float = DEFAULT_INTERVAL,
                 leak_every: float = LEAK_EVERY, checker=None):
        self.interval = interval
        self.leak_every = leak_every
        self.checker = checker or check_vpn
        self.last: dict | None = None
        self.last_ip: str | None = None
        self.last_change: float | None = None
        self._next_leak = 0.0

    def step(self, now: float | None = None, force_leak: bool = False) -> dict:
        """Run one check; annotate IP change and leak state."""
        now = time.time() if now is None else now
        do_leak = force_leak or now >= self._next_leak
        state = self.checker(do_leak=do_leak) if _accepts_leak(self.checker) \
            else self.checker()
        if do_leak:
            self._next_leak = now + self.leak_every
        elif self.last and self.last.get("leak") is not None:
            state["leak"] = self.last["leak"]          # keep last result

        exit_info = state.get("exit") or {}
        ip = exit_info.get("ip")
        state["ip_changed"] = None
        state["prev_ip"] = self.last_ip
        if ip:
            if self.last_ip and ip != self.last_ip:
                state["ip_changed"] = {"old": self.last_ip, "new": ip}
                self.last_change = now
            self.last_ip = ip
        state["last_change"] = self.last_change

        prev_leak = (self.last or {}).get("leak") or {}
        cur_leak = state.get("leak") or {}
        state["leak_appeared"] = bool(
            cur_leak.get("leak") is True and prev_leak.get("leak") is not True)
        self.last = state
        return state


def _accepts_leak(fn) -> bool:
    try:
        import inspect
        return "do_leak" in inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return False


def state_verdict(state: dict, lang: str) -> str:
    """One of: up, down, leak, ip_changed, unknown — for the tab's card."""
    if (state.get("leak") or {}).get("leak") is True:
        return "leak"
    if state.get("tunnel"):
        return "up"
    if state.get("tunnels") or state.get("exit"):
        return "down"
    return "unknown"
