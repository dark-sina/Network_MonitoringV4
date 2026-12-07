"""app4.webremote — remote web panel: manage the whole app/PC from a phone.

A small threaded HTTP server that serves a
mobile-friendly Persian panel (webpanel.html) and a JSON API for every
app capability: monitor engine, network tools, DNS, Wi-Fi, processes,
power control, firewall, game boost, history, logs.

Security model (LAN tool, not internet-facing):
  * Login with a PIN set inside the desktop app (PBKDF2-HMAC-SHA256).
  * Per-IP sliding-window rate limit on failed logins (5 fails → lockout).
  * Random 256-bit session token in an HttpOnly SameSite=Lax cookie.
  * All mutating POSTs require an "X-NM4" header (CSRF can't add headers).
  * Host-header must be an IP literal or localhost (DNS-rebinding guard).
  * The server only ever serves the panel and /api/* — no file system.
"""
from __future__ import annotations

import hashlib
import json
import re
import os
import secrets
import socket
import struct
import sys
import threading
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app4.strings import tr

_DIR = os.path.dirname(os.path.abspath(__file__))
PANEL_PATH = os.path.join(_DIR, "webpanel.html")

DEFAULT_PORT = 8756
# Loopback by default: the panel is a LAN tool but it must never be reachable
# from the network unless the user explicitly enables "phone on same Wi-Fi".
DEFAULT_BIND = "127.0.0.1"
SESSION_TTL = 12 * 3600          # 12 h
PBKDF2_ITERS = 120_000
_MAX_BODY = 64 * 1024
_LOGIN_WINDOW = 120.0            # seconds
_LOGIN_MAX_FAILS = 5

# ── PIN hashing ─────────────────────────────────────────────────────────────
def hash_pin(pin: str, salt: str | None = None) -> tuple[str, str]:
    """Return (salt_hex, hash_hex) for a new PIN."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"),
                                 bytes.fromhex(salt), PBKDF2_ITERS)
    return salt, digest.hex()


def verify_pin(pin: str, salt_hex: str, hash_hex: str) -> bool:
    try:
        _salt, test = hash_pin(pin, salt_hex)
        return secrets.compare_digest(test, hash_hex)
    except Exception:
        return False


# ── GUI bridge (Qt objects may only be touched on the main thread) ─────────
_gui_exec = None                  # callable(fn, timeout) -> result | None
_hooks: dict = {}                 # name -> callable (executed on GUI thread)


def set_gui_executor(fn) -> None:
    """fn(callable, timeout) runs the callable synchronously on the Qt main
    thread and returns its result (or None on timeout / no GUI)."""
    global _gui_exec
    _gui_exec = fn


def set_hooks(hooks: dict) -> None:
    """Register app-side capability providers (engine, notifications…)."""
    _hooks.clear()
    _hooks.update(hooks)


def _call_hook(name: str, timeout: float = 8.0):
    """Run hook *name* on the GUI thread; None when unavailable."""
    fn = _hooks.get(name)
    if fn is None or _gui_exec is None:
        return None
    try:
        return _gui_exec(fn, timeout)
    except Exception:
        return None


# ── server state ────────────────────────────────────────────────────────────
class _State:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.sessions: dict[str, float] = {}       # token -> expiry ts
        self.fails: dict[str, list[float]] = {}    # ip -> fail timestamps
        self.settings: dict | None = None          # live settings reference
        self.httpd: ThreadingHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.last_error: str = ""
        self.bind = DEFAULT_BIND
        self.port = 0
        self.started_ts = 0.0
        self._io_prev: tuple[float, tuple] | None = None
        self._io_rate: tuple[float, float] = (0.0, 0.0)   # dl, ul  B/s

    # -- pin from live settings (change in app applies immediately)
    def pin_pair(self) -> tuple[str, str] | None:
        r = (self.settings or {}).get("remote", {})
        salt, h = r.get("pin_salt", ""), r.get("pin_hash", "")
        return (salt, h) if salt and h else None

    # -- sessions
    def new_session(self) -> str:
        token = secrets.token_hex(32)
        with self.lock:
            now = time.time()
            self.sessions = {t: e for t, e in self.sessions.items() if e > now}
            self.sessions[token] = now + SESSION_TTL
        return token

    def has_session(self, token: str) -> bool:
        if not token:
            return False
        with self.lock:
            exp = self.sessions.get(token)
        return bool(exp and exp > time.time())

    def drop_session(self, token: str) -> None:
        with self.lock:
            self.sessions.pop(token, None)

    # -- login rate limiting (sliding window per IP)
    def login_allowed(self, ip: str) -> bool:
        now = time.time()
        with self.lock:
            recent = [t for t in self.fails.get(ip, []) if now - t < _LOGIN_WINDOW]
            self.fails[ip] = recent
            return len(recent) < _LOGIN_MAX_FAILS

    def login_fail(self, ip: str) -> None:
        with self.lock:
            self.fails.setdefault(ip, []).append(time.time())

    def login_ok(self, ip: str) -> None:
        with self.lock:
            self.fails.pop(ip, None)

    # -- network throughput (independent of the Qt engine)
    def io_rate(self) -> tuple[float, float]:
        try:
            import psutil
            now = time.time()
            c = psutil.net_io_counters()
            cur = (c.bytes_recv, c.bytes_sent)
            if self._io_prev:
                dt, (pr, ps) = now - self._io_prev[0], self._io_prev[1]
                if dt > 0:
                    self._io_rate = (max(0.0, (cur[0] - pr) / dt),
                                     max(0.0, (cur[1] - ps) / dt))
            self._io_prev = (now, cur)
        except Exception:
            pass
        return self._io_rate


_state = _State()


# ── capability implementations (plain Python, no Qt) ───────────────────────
def _psutil_or_err():
    try:
        import psutil
        return psutil
    except Exception as exc:            # pragma: no cover
        raise RuntimeError(f"psutil unavailable: {exc}")


def api_overview() -> dict:
    psutil = _psutil_or_err()
    vm = psutil.virtual_memory()
    up = max(0, time.time() - psutil.boot_time())
    snap = _call_hook("snapshot") or {}
    dl, ul = snap.get("dl"), snap.get("ul")
    if dl is None or ul is None:
        dl, ul = _state.io_rate()
    st = _call_hook("engine_state")
    running = bool(st.get("running")) if isinstance(st, dict) else False
    return {
        "cpu": psutil.cpu_percent(interval=None),
        "ram": vm.percent,
        "ram_used_gb": round((vm.total - vm.available) / 2**30, 2),
        "ram_total_gb": round(vm.total / 2**30, 2),
        "dl": round(float(dl or 0) * 8 / 1e6, 2),   # Mbps
        "ul": round(float(ul or 0) * 8 / 1e6, 2),
        "uptime_s": int(up),
        "engine_running": running,
    }


def _windows_label() -> str:
    """Human OS name — sys.getwindowsversion() reports 10.0 even on
    Windows 11; the build number is what separates them (≥22000 = 11)."""
    if sys.platform != "win32":
        return sys.platform
    build = sys.getwindowsversion().build
    name = "Windows 11" if build >= 22000 else "Windows 10"
    return f"{name} (build {build})"


def api_system() -> dict:
    psutil = _psutil_or_err()
    vm = psutil.virtual_memory()
    du = psutil.disk_usage(os.path.abspath(os.sep))
    try:
        import ctypes
        admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        admin = os.name != "nt" and os.geteuid() == 0
    from app4 import __version__
    return {
        "hostname": socket.gethostname(),
        "os": _windows_label(),
        "cpu_count": psutil.cpu_count(logical=True),
        "ram_total_gb": round(vm.total / 2**30, 1),
        "disk_free_gb": round(du.free / 2**30, 1),
        "disk_total_gb": round(du.total / 2**30, 1),
        "boot": time.strftime("%Y-%m-%d %H:%M", time.localtime(psutil.boot_time())),
        "is_admin": admin,
        "app_version": __version__,
    }


def api_engine(action: str) -> dict:
    if action == "start":
        _call_hook("engine_start", timeout=10.0)
    elif action == "stop":
        _call_hook("engine_stop", timeout=10.0)
    st = _call_hook("engine_state")
    running = st.get("running", False) if isinstance(st, dict) else False
    return {"ok": True, "running": running}


def api_interfaces() -> dict:
    psutil = _psutil_or_err()
    out = []
    for name, addrs in psutil.net_if_addrs().items():
        ips = [a.address for a in addrs if a.family == socket.AF_INET]
        stats = psutil.net_if_stats().get(name)
        out.append({"name": name, "ips": ips,
                    "up": bool(stats.isup) if stats else False,
                    "speed_mbps": getattr(stats, "speed", 0) or 0})
    return {"interfaces": out}


def api_ping(host: str, count: int = 4, timeout: float = 1.0) -> dict:
    from netmon.icmp import precise_ping
    count = max(1, min(int(count), 20))
    results = []
    for _ in range(count):
        t0 = time.time()
        ms = precise_ping(host, timeout=max(0.2, min(timeout, 4.0)))
        results.append({"ok": ms is not None, "ms": round(ms, 2) if ms else None,
                        "s": round(time.time() - t0, 2)})
        time.sleep(0.15)
    oks = [r["ms"] for r in results if r["ok"]]
    return {"host": host, "results": results,
            "avg": round(sum(oks) / len(oks), 2) if oks else None,
            "loss_pct": round(100 * (count - len(oks)) / count, 1)}


def api_geoip(host: str) -> dict:
    import urllib.request
    host = (host or "").strip()
    # A raw query value must never be pasted into a provider URL.
    if host and not re.fullmatch(r"[0-9A-Fa-f:.]{2,45}", host):
        return {"error": "invalid IP address"}
    # Try ip-api, then ipwho.is, then ipapi.co (robust fallback).
    targets = []
    if host:
        targets.append(f"http://ip-api.com/json/{host}?fields=status,message,country,city,isp,org,as,query,lat,lon")
        targets.append(f"https://ipwho.is/{host}")
        targets.append(f"https://ipapi.co/{host}/json/")
    else:
        # Ask several echo services and use the majority address: one
        # provider can be reached through a different path than the rest of
        # the machine's traffic and then reports a foreign IP.
        try:
            from app4.vpn_check import consensus_public_ip
            my_ip, _votes = consensus_public_ip(timeout=5.0)
        except Exception:
            my_ip = None
        if my_ip:
            targets.append(f"https://ipwho.is/{my_ip}")
            targets.append(f"https://ipapi.co/{my_ip}/json/")
        else:
            targets.append("http://ip-api.com/json/?fields=status,message,country,city,isp,org,as,query,lat,lon")
            targets.append("https://ipwho.is/")
            targets.append("https://ipapi.co/json/")
    last_err = "lookup failed"
    for url in targets:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            if "ip-api" in url:
                if data.get("status") == "success":
                    return data
                last_err = data.get("message") or last_err
                continue
            if "ipwho" in url:
                if data.get("success", True) and (data.get("ip") or data.get("latitude")):
                    conn = data.get("connection") or {}
                    tz = data.get("timezone") or {}
                    tzv = tz.get("id") if isinstance(tz, dict) else tz
                    return {"status": "success", "query": data.get("ip"),
                            "country": data.get("country"),
                            "city": data.get("city"),
                            "isp": conn.get("isp") or data.get("isp"),
                            "org": conn.get("org") or data.get("org"),
                            "as": conn.get("asn"),
                            "lat": data.get("latitude"),
                            "lon": data.get("longitude")}
                last_err = data.get("message") or last_err
                continue
            # ipapi.co
            if data.get("latitude") is not None or data.get("ip"):
                return {"status": "success", "query": data.get("ip"),
                        "country": data.get("country_name"),
                        "city": data.get("city"),
                        "isp": data.get("org"), "org": data.get("org"),
                        "as": data.get("asn"),
                        "lat": data.get("latitude"),
                        "lon": data.get("longitude")}
            last_err = data.get("error") or last_err
        except Exception as exc:
            code = getattr(exc, "code", None)
            last_err = f"HTTP {code}" if code else str(exc)[:60]
            continue
    return {"error": last_err}


def api_ipscan(cidr: str) -> dict:
    import ipaddress
    from app4.scanners import subnet_scan
    try:
        net = ipaddress.ip_network(cidr, strict=False)
    except Exception as exc:
        return {"error": f"invalid range: {exc}"}
    if net.num_addresses > 1024:
        return {"error": "range too large (max 1024 hosts)"}
    # subnet_scan yields events; only rows carry the online flag.
    alive = [ev["row"] for ev in subnet_scan(str(net))
             if "row" in ev and ev["row"].get("online")]
    return {"count": len(alive), "hosts": alive[:512]}


def api_portscan(host: str, ports: str) -> dict:
    from app4.scanners import deep_port_scan, parse_ports
    plist = parse_ports(ports or "1-1024")
    if len(plist) > 2048:
        return {"error": "too many ports (max 2048)"}
    rows = [r for r in deep_port_scan(host, plist) if r.get("open")]
    return {"host": host, "count": len(rows), "open": rows}


def api_processes(sort: str = "cpu", flt: str = "", limit: int = 40) -> dict:
    psutil = _psutil_or_err()
    rows = []
    for p in psutil.process_iter(["pid", "name", "username"]):
        try:
            with p.oneshot():
                cpu = p.cpu_percent(interval=None)
                ram = p.memory_percent()
                rows.append({"pid": p.info["pid"], "name": p.info["name"] or "?",
                             "user": p.info["username"] or "",
                             "cpu": round(cpu, 1), "ram": round(ram, 1)})
        except Exception:
            continue
    for p in psutil.process_iter():
        try:
            p.cpu_percent(interval=None)     # prime counters
        except Exception:
            pass
    key = (lambda r: r["ram"]) if sort == "ram" else (lambda r: r["cpu"])
    rows.sort(key=key, reverse=True)
    if flt:
        rows = [r for r in rows if flt.lower() in r["name"].lower()
                or flt in str(r["pid"])]
    return {"rows": rows[: max(5, min(int(limit), 100))]}


def api_kill(pid: int) -> dict:
    psutil = _psutil_or_err()
    pid = int(pid)
    if pid <= 4 or pid == psutil.Process().pid:
        return {"error": "refusing to kill this PID"}
    try:
        psutil.Process(pid).kill()
        return {"ok": True, "pid": pid}
    except Exception as exc:
        return {"error": str(exc)}


def api_connections() -> dict:
    psutil = _psutil_or_err()
    try:
        conns = psutil.net_connections(kind="inet")
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc} (admin needed?)"}
    names: dict[int, str] = {}
    rows = []
    for c in conns[:400]:
        pname = "?"
        if c.pid:
            if c.pid not in names:
                try:
                    names[c.pid] = psutil.Process(c.pid).name()
                except Exception:
                    names[c.pid] = f"pid {c.pid}"
            pname = names[c.pid]
        rows.append({"proto": str(c.family).replace("AddressFamily.", ""),
                     "local": f"{c.laddr.ip}:{c.laddr.port}" if c.laddr else "",
                     "remote": f"{c.raddr.ip}:{c.raddr.port}" if c.raddr else "",
                     "status": c.status, "pid": c.pid or 0, "name": pname})
    return {"rows": rows}


def api_power(action: str) -> dict:
    import subprocess
    if sys.platform != "win32":
        return {"error": "power control is Windows-only"}
    cmds = {
        "lock": ["rundll32.exe", "user32.dll,LockWorkStation"],
        "sleep": ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
        "shutdown": ["shutdown", "/s", "/t", "10"],
        "restart": ["shutdown", "/r", "/t", "10"],
        "cancel": ["shutdown", "/a"],
    }
    if action not in cmds:
        return {"error": "unknown action"}
    try:
        subprocess.Popen(cmds[action], creationflags=0x08000000)  # CREATE_NO_WINDOW
        return {"ok": True, "action": action}
    except Exception as exc:
        return {"error": str(exc)}


def _dns_mod():
    from app4 import dns_manager
    return dns_manager


def api_dns_get() -> dict:
    dm = _dns_mod()
    try:
        return {"adapters": dm.list_adapters(), "current": dm.current_dns(),
                "is_admin": dm.is_admin()}
    except Exception as exc:
        return {"error": str(exc)}


def api_dns_post(body: dict) -> dict:
    dm = _dns_mod()
    action = body.get("action", "")
    try:
        if action == "flush":
            ok, msg = dm.flush_dns_cache()
        elif action == "set":
            adapter = body.get("adapter", "")
            prim = [body.get("primary", "")] if body.get("primary") else []
            sec = [body.get("secondary", "")] if body.get("secondary") else []
            ok, msg = dm.set_dns(adapter, prim + sec)
        elif action == "reset":
            ok, msg = dm.reset_dns(body.get("adapter", ""))
        else:
            return {"error": "unknown action"}
        return {"ok": ok, "message": msg}
    except Exception as exc:
        return {"error": str(exc)}


def api_wifi_get() -> dict:
    from app4 import wifi_manager
    try:
        return {"interfaces": wifi_manager.interfaces(),
                "networks": wifi_manager.networks(),
                "profiles": wifi_manager.profiles()}
    except Exception as exc:
        return {"error": str(exc)}


def api_wifi_post(body: dict) -> dict:
    from app4 import wifi_manager
    try:
        if body.get("action") == "disconnect":
            ok, msg = wifi_manager.disconnect()
        else:
            ok, msg = wifi_manager.connect(body.get("ssid", ""),
                                           body.get("profile"))
        return {"ok": ok, "message": msg}
    except Exception as exc:
        return {"error": str(exc)}


def api_boost(body: dict) -> dict:
    from app4 import game_boost
    action = body.get("action", "")
    try:
        if action == "trim":
            ok, msg = game_boost.trim_ram()
        elif action == "throttle":
            ok, msg = game_boost.throttle_background_apps()
        elif action == "power":
            ok, msg = (game_boost.set_high_power() if body.get("tier") != "ultimate"
                       else game_boost.set_ultimate_power())
        elif action == "full":
            exe = (body.get("exe") or "").strip()
            if not exe:
                return {"error": "exe name required"}
            res = game_boost.full_boost(exe)
            steps = [{"step": k, "ok": ok, "message": msg}
                     for k, ok, msg in res.get("steps", [])]
            return {"ok": bool(res.get("ok")), "steps": steps,
                    "message": " | ".join(
                        f"{s['step']}:{'OK' if s['ok'] else 'FAIL'}"
                        for s in steps)}
        else:
            return {"error": "unknown action"}
        return {"ok": ok, "message": msg}
    except Exception as exc:
        return {"error": str(exc)}


def api_firewall_get() -> dict:
    from app4 import firewall_controller as fc
    try:
        return {"rules": fc.list_rules()[:100], "is_admin": fc.is_admin()}
    except Exception as exc:
        return {"error": str(exc)}


def api_firewall_post(body: dict) -> dict:
    from app4 import firewall_controller as fc
    try:
        if body.get("action") == "stealth":
            ok, msg = fc.stealth_mode(bool(body.get("on", True)))
            return {"ok": ok, "message": msg}
        return {"error": "unknown action"}
    except Exception as exc:
        return {"error": str(exc)}


def _panel_lang() -> str:
    """Language the phone panel should render in (follows the desktop app)."""
    return "en" if str((_state.settings or {}).get("language", "fa")) == "en" \
        else "fa"


def api_history(seconds: int = 3600) -> dict:
    try:
        from netmon.history_db import HistoryDB
        rows = HistoryDB().bandwidth_since(max(300, min(int(seconds), 86400)))
        return {"rows": [{"ts": r[0], "dl": r[1], "ul": r[2]} for r in rows[-500:]]}
    except Exception as exc:
        return {"error": str(exc)}


def api_notifications() -> dict:
    lines = _call_hook("notifications")
    if lines is None:
        return {"lines": [tr(_panel_lang(), "wp_not_connected")]}
    return {"lines": list(lines)[-80:]}


def api_logs(lines: int = 150) -> dict:
    path = os.path.join(_DIR, os.pardir, "netmon", "netmon.log")
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return {"lines": fh.read().splitlines()[-max(10, min(lines, 500)):]}
    except Exception as exc:
        return {"error": f"log unavailable: {exc}"}


def api_speedtest() -> dict:
    """Quick phone-friendly download test with URL failover."""
    import urllib.request
    from netmon.icmp import precise_ping
    lat = precise_ping("1.1.1.1", 1.5)
    urls = ("https://speed.cloudflare.com/__down?bytes=25000000",
            "https://proof.ovh.net/files/10Mb.dat",
            "https://speed.hetzner.de/10MB.bin")
    last = ""
    for url in urls:
        try:
            t0 = time.time()
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0",
                              "Accept-Encoding": "identity"})
            n = 0
            with urllib.request.urlopen(req, timeout=25) as resp:
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    n += len(chunk)
                    if time.time() - t0 > 12:
                        break
            dt = max(1e-3, time.time() - t0)
            if n < 200_000:
                last = "server returned too little data"
                continue
            return {"mbps": round(n * 8 / dt / 1e6, 1),
                    "mb_down": round(n / 2**20, 2),
                    "latency_ms": round(lat, 1) if lat else None,
                    "server": url.split("/")[2]}
        except Exception as exc:
            last = str(exc)[:90]
            continue
    return {"error": f"speedtest failed: {last or 'unreachable'}"}


# ── request plumbing ────────────────────────────────────────────────────────
def _client_ip(handler: BaseHTTPRequestHandler) -> str:
    return handler.client_address[0] if handler.client_address else "?"


def _host_ok(handler: BaseHTTPRequestHandler) -> bool:
    host = (handler.headers.get("Host") or "").split(":")[0].lower()
    if host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        socket.inet_aton(host)
        return True
    except OSError:
        return False


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "NM4"

    def log_message(self, fmt, *args):      # quiet
        pass

    # -- helpers
    def _send(self, code: int, body: bytes, ctype: str,
              extra: dict | None = None) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                "connect-src 'self'")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code: int = 200, extra: dict | None = None) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8", extra)

    def _cookie_token(self) -> str:
        c = SimpleCookie(self.headers.get("Cookie", ""))
        m = c.get("nm4s")
        return m.value if m else ""

    def _authed(self) -> bool:
        return _state.has_session(self._cookie_token())

    def _body_json(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > _MAX_BODY:
            return {}
        raw = self.rfile.read(n)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    # -- HTTP methods
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/panel"):
            return self._serve_panel()
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        if not path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        if not _host_ok(self):
            return self._json({"error": "bad host header"}, 403)
        if not self._authed():
            return self._json({"error": "unauthorized"}, 401)
        try:
            return self._route_get(path)
        except Exception as exc:
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def do_POST(self):
        if not _host_ok(self):
            return self._json({"error": "bad host header"}, 403)
        if self.headers.get("X-NM4") != "1" and self.path != "/api/login":
            return self._json({"error": "bad request"}, 403)
        body = self._body_json()
        try:
            if self.path == "/api/login":
                return self._handle_login(body)
            if not self._authed():
                return self._json({"error": "unauthorized"}, 401)
            return self._route_post(self.path, body)
        except Exception as exc:
            return self._json({"error": f"{type(exc).__name__}: {exc}"}, 500)

    def _serve_panel(self):
        try:
            # One static file, two languages: the token is filled from the live
            # app language so the phone panel matches the desktop.
            lang = _panel_lang()
            title = ("Network Monitor — remote panel" if lang == "en"
                     else "نظارت‌گر شبکه — پنل راه دور")
            with open(PANEL_PATH, "r", encoding="utf-8") as fh:
                html = fh.read()
            html = (html.replace("__NM_LANG__", lang)
                        .replace("__NM_TITLE__", title))
            self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
        except Exception as exc:
            self._json({"error": f"panel missing: {exc}"}, 500)

    # -- login / logout / session
    def _handle_login(self, body: dict):
        pair = _state.pin_pair()
        if not pair:
            return self._json({"error": "pin_not_set"}, 400)
        ip = _client_ip(self)
        if not _state.login_allowed(ip):
            return self._json(
                {"error": "locked — try again in a minute"}, 429)
        pin = str(body.get("pin", ""))
        if not pin or len(pin) > 64 or not verify_pin(pin, pair[0], pair[1]):
            _state.login_fail(ip)
            return self._json({"error": "wrong pin"}, 401)
        _state.login_ok(ip)
        token = _state.new_session()
        cookie = (f"nm4s={token}; Path=/; HttpOnly; SameSite=Lax; "
                  f"Max-Age={SESSION_TTL}")
        return self._json({"ok": True}, extra={"Set-Cookie": cookie})

    def _route_get(self, path: str):
        from urllib.parse import parse_qs
        qs = parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
        arg = lambda k, d="": (qs.get(k, [d])[0])

        if path == "/api/session":
            return self._json({
                "auth": True, "app": "nm4",
                "hostname": socket.gethostname(),
                "version": _api_version(),
                "uptime_s": int(time.time() - _state.started_ts),
            })
        if path == "/api/overview":
            return self._json(api_overview())
        if path == "/api/system":
            return self._json(api_system())
        if path == "/api/interfaces":
            return self._json(api_interfaces())
        if path == "/api/processes":
            return self._json(api_processes(arg("sort", "cpu"),
                                            arg("filter", ""),
                                            int(arg("limit", "40") or 40)))
        if path == "/api/connections":
            return self._json(api_connections())
        if path == "/api/dns":
            return self._json(api_dns_get())
        if path == "/api/wifi":
            return self._json(api_wifi_get())
        if path == "/api/firewall":
            return self._json(api_firewall_get())
        if path == "/api/history":
            return self._json(api_history(int(arg("seconds", "3600") or 3600)))
        if path == "/api/notifications":
            return self._json(api_notifications())
        if path == "/api/logs":
            return self._json(api_logs(int(arg("lines", "150") or 150)))
        return self._json({"error": "not found"}, 404)

    def _route_post(self, path: str, body: dict):
        if path == "/api/logout":
            return self._do_logout()      # sends its own clearing cookie
        routes = {
            "/api/engine": lambda: api_engine(body.get("action", "")),
            "/api/ping": lambda: api_ping(str(body.get("host", "")).strip(),
                                          int(body.get("count", 4) or 4),
                                          float(body.get("timeout", 1.0) or 1.0)),
            "/api/geoip": lambda: api_geoip(str(body.get("host", "")).strip()),
            "/api/ipscan": lambda: api_ipscan(str(body.get("cidr", "")).strip()),
            "/api/portscan": lambda: api_portscan(str(body.get("host", "")).strip(),
                                                  str(body.get("ports", "")).strip()),
            "/api/kill": lambda: api_kill(body.get("pid", 0)),
            "/api/power": lambda: api_power(body.get("action", "")),
            "/api/dns": lambda: api_dns_post(body),
            "/api/wifi": lambda: api_wifi_post(body),
            "/api/boost": lambda: api_boost(body),
            "/api/firewall": lambda: api_firewall_post(body),
            "/api/speedtest": api_speedtest,
        }
        fn = routes.get(path)
        if fn is None:
            return self._json({"error": "not found"}, 404)
        return self._json(fn())

    def _do_logout(self):
        _state.drop_session(self._cookie_token())
        # Clear the browser cookie too, not just the server-side session:
        # otherwise a stale token keeps being sent on every request.
        cookie = "nm4s=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
        return self._json({"ok": True}, extra={"Set-Cookie": cookie})


def _api_version() -> str:
    try:
        from app4 import __version__
        return __version__
    except Exception:
        return "4"


# ── lifecycle ───────────────────────────────────────────────────────────────
def start(port: int = DEFAULT_PORT, settings: dict | None = None,
          bind: str = DEFAULT_BIND) -> int:
    """Start the panel server; returns the bound port.

    Raises ``RuntimeError`` with a readable message when the port cannot be
    bound (in use / permission) or the listener does not answer — the old
    version let the OSError escape into a Qt slot, so pressing “start” did
    nothing visible and the panel stayed off.

    ``bind`` defaults to loopback. Pass ``0.0.0.0`` only when the user asked
    for phone access on the local network (settings['remote']['allow_lan']).
    """
    stop()
    _state.settings = settings if settings is not None else {}
    _state.bind = bind
    _state.last_error = ""
    try:
        httpd = ThreadingHTTPServer((bind, int(port)), _Handler)
    except OSError as exc:
        _state.last_error = str(exc)
        raise RuntimeError(str(exc)) from exc
    httpd.daemon_threads = True
    _state.httpd = httpd
    _state.port = httpd.server_address[1]
    _state.started_ts = time.time()
    th = threading.Thread(target=httpd.serve_forever, name="nm4-webremote",
                          daemon=True)
    th.start()
    _state.thread = th
    # Prove the listener is really answering before reporting success.
    host = "127.0.0.1" if bind in ("0.0.0.0", "", "::") else bind
    try:
        with socket.create_connection((host, _state.port), timeout=2.0):
            pass
    except Exception as exc:
        _state.last_error = f"listener not answering: {exc}"
        stop()
        raise RuntimeError(_state.last_error) from exc
    return _state.port


def stop() -> None:
    httpd, _state.httpd = _state.httpd, None
    _state.thread = None
    if httpd is not None:
        try:
            httpd.shutdown()
        except Exception:
            pass
        try:
            httpd.server_close()
        except Exception:
            pass


def is_running() -> bool:
    th = _state.thread
    return _state.httpd is not None and (th is None or th.is_alive())


def last_error() -> str:
    return _state.last_error


def shutdown_hook() -> None:
    """Called from MainWindow.closeEvent — same as stop()."""
    stop()


def bound_port() -> int:
    return _state.port


def pin_is_set(settings: dict | None = None) -> bool:
    s = settings if settings is not None else _state.settings
    if not s:
        return False
    r = s.get("remote", {})
    return bool(r.get("pin_salt") and r.get("pin_hash"))


def urls() -> list[str]:
    """http://<ip>:<port> for every local IPv4 (plus localhost).

    When the server is bound to loopback only, the LAN addresses are not
    reachable — advertising them would just produce a dead link on the phone.
    """
    port = _state.port or DEFAULT_PORT
    out = [f"http://127.0.0.1:{port}"]
    if _state.bind in ("127.0.0.1", "localhost", "::1"):
        return out
    seen = {"127.0.0.1"}
    try:
        import psutil
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET and a.address not in seen:
                    seen.add(a.address)
                    out.append(f"http://{a.address}:{port}")
    except Exception:
        pass
    return out
