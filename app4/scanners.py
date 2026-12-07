"""app4.scanners — fast, dependency-free network scanning engine.

Three public entry points, all blocking generators meant to be driven from a
QThread:

* ``subnet_scan(cidr)``     — concurrent host discovery. TCP connect probes
  (80/443/22/445/3389) run in parallel; ICMP is only used as a fallback. The
  reverse-DNS lookup for live hosts happens on a *separate* pool of daemon
  threads, so name resolution can never stall the scan — rows appear
  immediately and the hostname is delivered later as an update event.
* ``deep_port_scan(host, ports)`` — TCP connect scan with service names.
  Ports are probed in parallel and banners are fetched *after* the connect
  phase on another pool, again delivered as update events. The old version
  grabbed each banner inline, which could add 1.5 s per open port.
* ``parse_ports(spec)``    — ``'80,443,1000-2000'`` → sorted unique ports.

Event shapes (always dicts):

    {"row": {...}, "done": n, "total": t}      discovery / scan result
    {"update": {"ip": ..., "hostname": ...}}   hostname arrived (subnet)
    {"update": {"port": ..., "service": ...,
                "banner": ...}}                 banner arrived (port scan)

Every scan accepts ``should_stop`` — a zero-argument callable polled between
items so the UI's stop button reacts within milliseconds instead of after the
whole range finished.
"""
import concurrent.futures
import ipaddress
import queue
import re
import select
import socket
import threading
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
    5900: "VNC", 5901: "VNC-1", 5984: "CouchDB", 5985: "WinRM-HTTP",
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
    ports: set[int] = set()
    for part in (spec or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                a, b = part.split("-", 1)
                lo = max(1, min(65535, int(a)))
                hi = max(1, min(65535, int(b)))
                if lo > hi:      # reversed range: ignore it (see tests)
                    continue
                ports.update(range(lo, hi + 1))
            except ValueError:
                continue
        else:
            try:
                p = int(part)
                if 1 <= p <= 65535:
                    ports.add(p)
            except ValueError:
                continue
    return sorted(ports)


# ─── reverse DNS pool ────────────────────────────────────────────────────────
class _Resolver:
    """Fixed pool of daemon threads doing reverse-DNS lookups.

    ``socket.gethostbyaddr`` can block for seconds on a dead DNS server, so
    the lookups never run on the scanning thread. A module-level singleton
    keeps the thread count constant across scans.
    """

    def __init__(self, workers: int = 12) -> None:
        self._in: queue.Queue[str] = queue.Queue()
        self._out: queue.Queue[dict] = queue.Queue()
        self._pending = 0
        self._lock = threading.Lock()
        for _ in range(workers):
            threading.Thread(target=self._loop, daemon=True,
                             name="scan-rdns").start()

    def request(self, ip: str) -> None:
        with self._lock:
            self._pending += 1
        self._in.put(ip)

    def _loop(self) -> None:
        while True:
            ip = self._in.get()
            try:
                name = socket.gethostbyaddr(ip)[0]
            except Exception:
                name = ""
            self._out.put({"ip": ip, "hostname": name})
            with self._lock:
                self._pending = max(0, self._pending - 1)

    def drain(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self._out.get_nowait())
            except queue.Empty:
                return out

    @property
    def pending(self) -> int:
        with self._lock:
            return self._pending


_RESOLVER = _Resolver()


def _stopped(should_stop) -> bool:
    return bool(should_stop and should_stop())


# ─── Subnet discovery ────────────────────────────────────────────────────────
# Ports probed per host. The first open one wins; TCP is far more reliable
# through host firewalls than ICMP, and needs no raw-socket privilege.
_PROBE_PORTS = (80, 443, 445, 22, 3389, 8080, 139)


def _tcp_probe(ip: str, timeout: float = 0.15) -> float | None:
    """Return RTT (ms) when any probe port accepts a connection.

    All ports are connected *simultaneously* with non-blocking sockets and a
    single ``select`` window. The old code waited 120 ms per port, so a dead
    host cost up to 840 ms before its ICMP fallback even started.
    """
    pending = []
    try:
        for port in _PROBE_PORTS:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.setblocking(False)
            t0 = time.perf_counter()
            err = sock.connect_ex((ip, port))
            if err == 0:
                sock.close()
                return (time.perf_counter() - t0) * 1000.0
            pending.append((sock, t0))
    except Exception:
        pass

    deadline = time.perf_counter() + timeout
    while pending:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        try:
            _r, writable, _x = select.select([], [p[0] for p in pending], [],
                                             remaining)
        except Exception:
            break
        if not writable:
            break
        for sock in writable:
            try:
                if sock.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR) == 0:
                    match = next((t for s, t in pending if s is sock), None)
                    rtt = ((time.perf_counter() - match) * 1000.0)
                    for s, _t in pending:
                        try:
                            s.close()
                        except Exception:
                            pass
                    return rtt
            except Exception:
                pass
            pending = [(s, t) for s, t in pending if s is not sock]
            try:
                sock.close()
            except Exception:
                pass
    for sock, _t in pending:
        try:
            sock.close()
        except Exception:
            pass
    return None


def _raw_icmp_available() -> bool:
    """True only for the fast raw-socket engine (never the ping.exe path)."""
    try:
        from netmon.icmp import _ICMPEngine
        return bool(_ICMPEngine.available())
    except Exception:
        return False


def _icmp_probe(ip: str, timeout: float = 0.2) -> float | None:
    if not _raw_icmp_available():
        return None
    try:
        from netmon.icmp import precise_ping
        return precise_ping(ip, timeout=timeout)
    except Exception:
        return None


def _parse_host_range(text: str) -> list[str]:
    """'192.168.1.10-50' / '192.168.1.10-192.168.1.50' → IPv4 addresses.

    The IP-scan tab has always accepted this shorthand in its placeholder,
    but the scanner only understood CIDR and raised ValueError on it.
    An empty list means "not a range" (the caller falls back to CIDR).
    """
    body = (text or "").strip()
    if "/" in body or "-" not in body:
        return []
    left, _, right = body.partition("-")
    left, right = left.strip(), right.strip()
    try:
        start = ipaddress.IPv4Address(left)
    except Exception:
        return []
    if "." in right:
        try:
            end = ipaddress.IPv4Address(right)
        except Exception as exc:
            raise ValueError(f"invalid host range: {text}") from exc
    else:
        if not right.isdigit():
            raise ValueError(f"invalid host range: {text}")
        base = str(start).rsplit(".", 1)[0]
        octet = int(right)
        if not 0 <= octet <= 255:
            raise ValueError(f"invalid host range: {text}")
        end = ipaddress.IPv4Address(f"{base}.{octet}")
    lo, hi = sorted((int(start), int(end)))
    if hi - lo > 4096:
        raise ValueError(f"host range too large (max 4096): {text}")
    return [str(ipaddress.IPv4Address(i)) for i in range(lo, hi + 1)]


def subnet_scan(cidr: str, max_workers: int = 0, should_stop=None):
    """Scan a CIDR concurrently, yielding live hosts as they answer.

    ``max_workers`` defaults to 256 (or the host count when smaller); the
    old 64-worker ceiling left most of a /24 idle behind probe timeouts.
    """
    hosts = _parse_host_range(cidr)
    if not hosts:
        try:
            hosts = [str(h) for h in
                     ipaddress.ip_network(cidr, strict=False).hosts()]
        except Exception as exc:
            raise ValueError(f"invalid CIDR: {exc}") from exc
    if not hosts:
        return

    total = len(hosts)
    done = 0
    workers = max_workers or min(256, max(16, total))

    def probe(ip: str):
        ms = _tcp_probe(ip)
        if ms is not None:
            return ip, ms
        return ip, _icmp_probe(ip)

    executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    try:
        futs = {executor.submit(probe, ip): ip for ip in hosts}
        for fut in concurrent.futures.as_completed(futs):
            if _stopped(should_stop):
                executor.shutdown(wait=False, cancel_futures=True)
                return
            done += 1
            try:
                ip, ms = fut.result()
            except Exception:
                ip, ms = futs[fut], None
            row = {"ip": ip, "hostname": "", "rtt": ms, "online": ms is not None}
            if ms is not None:
                _RESOLVER.request(ip)
            yield {"row": row, "done": done, "total": total}
            for ev in _RESOLVER.drain():
                yield {"update": ev}

        # The probe phase is over; give pending names a short, bounded window
        # so the UI still fills hostnames without ever hanging the scan.
        deadline = time.monotonic() + 0.8
        while _RESOLVER.pending and time.monotonic() < deadline \
                and not _stopped(should_stop):
            got = _RESOLVER.drain()
            for ev in got:
                yield {"update": ev}
            if not got:
                time.sleep(0.1)
        for ev in _RESOLVER.drain():
            yield {"update": ev}
    finally:
        executor.shutdown(wait=False)


# ─── Deep port scan ──────────────────────────────────────────────────────────
_BANNER_PORTS = {80: b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
                 8080: b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
                 8000: b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
                 8008: b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
                 8888: b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n",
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
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect((host, port))
        if payload:
            sock.sendall(payload)
        data = sock.recv(256)
        if not data:
            return ""
        txt = "".join(chr(b) if 32 <= b < 127 else "." for b in data)
        txt = re.sub(r"^\.+|\.+$", "", txt)
        return txt[:60]
    except Exception:
        return ""
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass


def deep_port_scan(host: str, ports: list[int], timeout: float = 0.6,
                   grab: bool = True, max_workers: int = 0,
                   should_stop=None):
    """Concurrent TCP connect scan with *asynchronous* banner grabbing.

    Open ports are yielded the moment their connect succeeds; banners arrive
    afterwards as ``{"update": {...}}`` events, fetched in parallel. Nothing
    in this generator blocks the caller for longer than one connect timeout.
    """
    total = len(ports)
    if total == 0:
        return
    workers = max_workers or min(256, max(16, total))

    def probe(port: int):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(timeout)
            return port if sock.connect_ex((host, port)) == 0 else None
        except Exception:
            return None
        finally:
            if sock is not None:
                try:
                    sock.close()
                except Exception:
                    pass

    done = 0
    open_ports: list[int] = []
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=workers)
    try:
        futs = {executor.submit(probe, p): p for p in ports}
        for fut in concurrent.futures.as_completed(futs):
            if _stopped(should_stop):
                executor.shutdown(wait=False, cancel_futures=True)
                break
            done += 1
            try:
                port = fut.result()
            except Exception:
                port = None
            if port:
                open_ports.append(port)
                yield {"port": port, "service": SERVICE_NAMES.get(port, "?"),
                       "banner": "", "open": True, "done": done, "total": total}
            else:
                yield {"port": futs[fut], "service": "", "banner": "",
                       "open": False, "done": done, "total": total}
    finally:
        executor.shutdown(wait=False)

    if not grab or not open_ports or _stopped(should_stop):
        return

    # Banner phase: every open port in parallel, results stream in as updates.
    with concurrent.futures.ThreadPoolExecutor(
            max_workers=min(32, len(open_ports))) as bex:
        bfuts = {bex.submit(_grab_banner, host, p,
                            min(1.5, max(0.4, timeout * 2))): p
                 for p in open_ports}
        for fut in concurrent.futures.as_completed(bfuts):
            if _stopped(should_stop):
                break
            p = bfuts[fut]
            try:
                banner = fut.result()
            except Exception:
                banner = ""
            if banner:
                yield {"update": {"port": p,
                                  "service": SERVICE_NAMES.get(p, "?"),
                                  "banner": banner}}
