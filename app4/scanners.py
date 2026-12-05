"""app4.scanners — professional scanning engine (request #4).

Pure-threading, no external deps:

* ``subnet_scan(cidr)``        — concurrent host discovery returning
  (ip, hostname-reverse-DNS, rtt_ms, online) — TCP-80 + ICMP fallback,
  64 workers, per-item DNS resolution only for live hosts.
* ``deep_port_scan(host, ports, timeout, banners)`` — TCP connect scan
  with optional banner grabbing and service identification.
* Port groups: ``GROUP_WELL_KNOWN`` (1-1024), ``GROUP_TOP_GAMING``,
  ``GROUP_ENTERPRISE``.
"""
import concurrent.futures
import ipaddress
import re
import socket
import time

# ─── Port groups ─────────────────────────────────────────────────────────────
GROUP_WELL_KNOWN = list(range(1, 1025))
GROUP_TOP_GAMING = sorted({
    53, 80, 443,                    # base + web
    3074,                           # Xbox Live
    3478, 3479, 3480,               # PSN / STUN
    6660, 6661, 6662,               # Battle.net
    6112, 6113, 6114, 6115, 6116, 6117, 6118, 6119,   # Blizzard
    7000, 7001, 7002,
    7777, 7778, 7779,               # Unreal
    8000, 8080, 8443,
    9960, 9961, 9962, 9963, 9964, 9965, 9966, 9967, 9968, 9969,   # CoD
    10000,
    11020,                          # Valorant/Riot
    19294, 19295,                   # Google Meet/games
    20000, 20001, 20002,
    22000,                          # Syncthing-like p2p
    23769,                          # Battle.net voice
    25565, 25575,                   # Minecraft
    27015, 27016, 27017, 27018, 27019, 27020, 27021,   # Steam/CS
    27036, 27037,                   # Steam in-home streaming
    27900, 27901,                   # id Tech / Quake
    28010, 28011,
    30718,
    3783, 4379, 4380,               # Ventrilo / Steam
    5062, 5063,
    6250, 12035, 12036,
    5222, 5223,                     # XMPP game chat
})
GROUP_ENTERPRISE = sorted({
    20, 21, 22, 23, 25, 53, 67, 68, 69, 79, 80, 88, 110, 111, 113,
    123, 135, 137, 138, 139, 143, 161, 162, 179, 389, 427, 443, 445,
    464, 465, 514, 515, 548, 554, 587, 623, 631, 636, 873, 990, 993,
    995, 1080, 1433, 1521, 2049, 2082, 2083, 2181, 2375, 2376, 2377,
    2379, 2380, 3000, 3128, 3268, 3269, 3306, 3389, 5000, 5060, 5061,
    5222, 5223, 5432, 5439, 5555, 5672, 5900, 5901, 5984, 5985, 5986,
    6379, 6443, 8000, 8008, 8009, 8080, 8081, 8443, 8500, 8888, 9000,
    9090, 9200, 9300, 10000, 11211, 15672, 27017, 27018, 27019,
    50000, 50070,
})

SERVICE_NAMES: dict[int, str] = {
    20: "FTP-data", 21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP",
    53: "DNS", 67: "DHCP-server", 68: "DHCP-client", 69: "TFTP",
    79: "Finger", 80: "HTTP", 88: "Kerberos", 110: "POP3", 111: "RPCBind",
    113: "Ident", 123: "NTP", 135: "MS-RPC", 137: "NetBIOS-NS",
    138: "NetBIOS-DGM", 139: "NetBIOS-SSN", 143: "IMAP", 161: "SNMP",
    162: "SNMP-trap", 179: "BGP", 389: "LDAP", 427: "SLP", 443: "HTTPS",
    445: "SMB", 464: "Kerberos-pass", 465: "SMTPS", 514: "Syslog",
    515: "LPD", 548: "AFP", 554: "RTSP", 587: "SMTP-submission",
    623: "IPMI", 631: "IPP", 636: "LDAPS", 873: "Rsync", 990: "FTPS",
    993: "IMAPS", 995: "POP3S", 1080: "SOCKS", 1433: "MSSQL",
    1521: "Oracle", 2049: "NFS", 2082: "cPanel", 2083: "cPanel-TLS",
    2181: "ZooKeeper", 2375: "Docker", 2376: "Docker-TLS", 2377: "Swarm",
    2379: "etcd", 2380: "etcd", 3000: "Node/Dev", 3128: "Squid",
    3268: "GC-LDAP", 3269: "GC-LDAPS", 3306: "MySQL", 3389: "RDP",
    5000: "UPnP/Flask", 5060: "SIP", 5061: "SIP-TLS", 5222: "XMPP",
    5223: "XMPP-TLS", 5432: "PostgreSQL", 5555: "ADB", 5672: "AMQP",
    5900: "VNC", 5901: "VNC-1", 5984: "WinRM-HTTP", 5985: "WinRM-HTTP",
    5986: "WinRM-HTTPS", 6379: "Redis", 6443: "K8s-API", 8000: "HTTP-alt",
    8008: "HTTP-alt", 8009: "AJP", 8080: "HTTP-Proxy", 8081: "HTTP-alt",
    8443: "HTTPS-alt", 8500: "Consul", 8888: "HTTP-alt", 9000: "PHP-FPM",
    9090: "Prometheus", 9200: "Elasticsearch", 9300: "ES-cluster",
    10000: "Webmin", 11211: "Memcached", 15672: "RabbitMQ-Mgmt",
    27017: "MongoDB", 27018: "MongoDB", 27019: "MongoDB", 50000: "DB2",
    50070: "Hadoop",
    # gaming
    3074: "Xbox-Live", 3478: "STUN", 3479: "PSN", 3480: "PSN",
    6112: "Blizzard", 6660: "Battle.net", 7777: "Unreal", 9960: "CoD",
    11020: "Riot/Valorant", 19294: "Meet/Game", 25565: "Minecraft",
    27015: "Steam/CS", 27036: "Steam-Streaming", 27900: "Quake",
    3783: "Ventrilo", 4379: "Steam", 4380: "Steam", 5222: "XMPP-Chat",
}


def parse_ports(spec: str) -> list[int]:
    """Parse ``'80,443,1000-2000'`` → sorted unique port list."""
    ports: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                ports.extend(range(max(1, int(a)), min(65535, int(b)) + 1))
            except ValueError:
                continue
        else:
            try:
                p = int(part)
                if 1 <= p <= 65535:
                    ports.append(p)
            except ValueError:
                continue
    return sorted(set(ports))


# ─── Subnet discovery ────────────────────────────────────────────────────────
def subnet_scan(cidr: str, max_workers: int = 64):
    """Scan a CIDR concurrently.

    Yields dicts: {ip, hostname, rtt, online} — hostname resolved only for
    live hosts; RTT in ms (float) or None. Blocking; run from a QThread.
    """
    try:
        hosts = [str(h) for h in
                 ipaddress.ip_network(cidr, strict=False).hosts()]
    except Exception as exc:
        raise ValueError(f"invalid CIDR: {exc}") from exc
    if not hosts:
        return
    total = len(hosts)
    done = 0
    live: list[dict] = []

    def probe(ip: str) -> float | None:
        # TCP 80 first (fastest universal probe), then ICMP fallback.
        try:
            s = socket.socket()
            s.settimeout(0.15)
            r = s.connect_ex((ip, 80))
            s.close()
            if r == 0:
                return 0.0
        except Exception:
            pass
        try:
            from netmon.icmp import precise_ping
            ms = precise_ping(ip, timeout=0.2)
            return ms
        except Exception:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(probe, ip): ip for ip in hosts}
        for fut in concurrent.futures.as_completed(futs):
            done += 1
            ip = futs[fut]
            try:
                ms = fut.result()
            except Exception:
                ms = None
            row = {"ip": ip, "hostname": "", "rtt": ms, "online": ms is not None}
            if ms is not None:
                try:
                    row["hostname"] = socket.gethostbyaddr(ip)[0]
                except Exception:
                    row["hostname"] = ""
                live.append(row)
            yield {"row": row, "done": done, "total": total}

    return


# ─── Deep port scan ──────────────────────────────────────────────────────────
_BANNER_PORTS = {80: b"GET / HTTP/1.0\r\n\r\n",
                 8080: b"GET / HTTP/1.0\r\n\r\n",
                 8000: b"GET / HTTP/1.0\r\n\r\n",
                 8008: b"GET / HTTP/1.0\r\n\r\n",
                 8888: b"GET / HTTP/1.0\r\n\r\n",
                 443: None,   # TLS — record only
                 21: None, 22: None, 25: None, 110: None, 119: None,
                 143: None, 587: None, 631: None, 993: None, 995: None,
                 3306: None, 5432: None, 6379: None}


def _grab_banner(host: str, port: int, timeout: float) -> str:
    """Best-effort banner/service probe on an already-open port."""
    payload = _BANNER_PORTS.get(port, b"\r\n")
    if payload is None and port == 443:
        # minimal TLS ClientHello — many servers reply with a ServerHello
        payload = bytes.fromhex(
            "16030100200100001c0303" + "00" * 32 +
            "0000" + "0002" + "1301" + "0100")
    try:
        s = socket.socket()
        s.settimeout(timeout)
        s.connect((host, port))
        if payload:
            s.sendall(payload)
        data = s.recv(256)
        s.close()
        if not data:
            return ""
        # sanitize: printable run only, first line
        txt = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
        txt = re.sub(r"^\.+|\.+$", "", txt)
        return txt[:60]
    except Exception:
        return ""


def deep_port_scan(host: str, ports: list[int], timeout: float = 0.8,
                   grab: bool = True, max_workers: int = 128):
    """Concurrent TCP connect scan with banner grabbing.

    Yields {"port", "service", "banner", "open"} plus progress info;
    blocking — run inside a QThread.
    """
    total = len(ports)
    if total == 0:
        return

    def probe(port: int):
        try:
            s = socket.socket()
            s.settimeout(timeout)
            r = s.connect_ex((host, port))
            s.close()
            return port if r == 0 else None
        except Exception:
            return None

    done = 0
    open_ports: list[int] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(probe, p): p for p in ports}
        for fut in concurrent.futures.as_completed(futs):
            done += 1
            p = fut.result()
            if p:
                open_ports.append(p)
                svc = SERVICE_NAMES.get(p, "?")
                banner = ""
                if grab and (p in _BANNER_PORTS or p in (80, 443, 8080)):
                    banner = _grab_banner(host, p, min(1.5, max(0.4, timeout * 2)))
                yield {"port": p, "service": svc, "banner": banner,
                       "open": True, "done": done, "total": total}
            else:
                yield {"port": futs[fut], "service": "", "banner": "",
                       "open": False, "done": done, "total": total}
    return
