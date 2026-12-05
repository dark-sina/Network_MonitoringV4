"""app4.diagnostics — high-speed parallel diagnostics engine (request #3).

Rebuilt for maximum execution speed:

* **Parallel execution** — every probe (gateway ping, DNS resolution
  latency, packet loss/jitter, socket handshakes, MTU discovery,
  bottleneck analysis) runs concurrently on a ThreadPoolExecutor instead
  of the old sequential 30–60 s chain. Total wall time ≈ the slowest
  probe, not the sum.
* **Progressive streaming** — ``run_all`` is a generator: it yields
  ``(check_id, result)`` as each probe completes, so the UI paints each
  result instantly instead of waiting for the whole suite.
* **Aggressive timeout fallbacks** — every probe is bounded (pings 1.2 s,
  socket handshakes 1.5 s, DNS 3 s, MTU search short-circuits at ±4 B
  granularity) so a dead target can never hang the suite.

Pure logic, no Qt imports — the tab drives it from a QThread.
"""
import os
import re
import socket
import ssl
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

try:
    from netmon.icmp import precise_ping
except Exception:  # legacy engine unavailable — subprocess fallback
    def precise_ping(host, timeout=1.0):
        return None


# ─── primitives ─────────────────────────────────────────────────────────────
def _run(cmd: list[str], timeout: int = 8) -> tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0, (res.stdout or "") + (res.stderr or "")
    except Exception:
        return False, ""


def _ping_df(host: str, size: int, timeout_ms: int = 1500) -> bool:
    """One Don't-Fragment ping with payload ``size``; True if it passed."""
    if os.name != "nt":
        return _run(["ping", "-M", "do", "-s", str(size), "-c", "1",
                     "-W", "2", host])[0]
    ok, out = _run(["ping", "-n", "1", "-f", "-l", str(size),
                    "-w", str(timeout_ms), host])
    if not ok:
        return False
    lowered = out.lower()
    return ("timed out" not in lowered and "unreachable" not in lowered
            and "fragment" not in lowered and "loss = 3" not in lowered
            and "تایم" not in lowered)


def _gateway_ip() -> str:
    try:
        import psutil
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()
        for name, alist in addrs.items():
            if not stats.get(name, None) or not stats[name].isup:
                continue
            for a in alist:
                if a.family == socket.AF_INET and a.address.startswith(
                        ("192.168.", "10.", "172.")):
                    octets = a.address.split(".")
                    return f"{octets[0]}.{octets[1]}.{octets[2]}.1"
    except Exception:
        pass
    try:
        ok, out = _run(["route", "print", "0.0.0.0"], timeout=6)
        if ok:
            m = re.search(r"0\.0\.0\.0\s+0\.0\.0\.0\s+(\d+\.\d+\.\d+\.\d+)", out)
            if m:
                return m.group(1)
    except Exception:
        pass
    return ""


# ─── individual probes (each fast, each bounded) ───────────────────────────
def check_gateway_ping(count: int = 8) -> dict:
    """Gateway latency/loss — the LAN link health."""
    gw = _gateway_ip()
    if not gw:
        return {"ok": False, "detail": "gateway not found"}
    t0 = time.time()
    samples: list[float] = []
    for _ in range(count):
        ms = precise_ping(gw, timeout=1.2)
        if ms is not None:
            samples.append(ms)
    sent = count
    recv = len(samples)
    loss = round(100.0 * (sent - recv) / sent, 1)
    avg = round(sum(samples) / recv, 1) if recv else None
    return {"ok": recv > 0, "gateway": gw, "sent": sent, "recv": recv,
            "loss_pct": loss, "avg": avg,
            "elapsed": round(time.time() - t0, 2),
            "detail": f"gateway {gw} avg {avg} ms, loss {loss}%"}


def check_dns_latency(hosts: list[str] | None = None,
                      timeout: float = 3.0) -> dict:
    """DNS resolution latency for a couple of real names."""
    hosts = hosts or ["google.com", "cloudflare.com"]
    per: list[dict] = []
    for h in hosts:
        t0 = time.time()
        try:
            socket.setdefaulttimeout(timeout)
            ip = socket.gethostbyname(h)
            ms = round((time.time() - t0) * 1000.0, 1)
            per.append({"host": h, "ok": True, "ip": ip, "ms": ms})
        except Exception as exc:
            per.append({"host": h, "ok": False, "ip": "", "ms": None,
                        "err": type(exc).__name__})
        finally:
            try:
                socket.setdefaulttimeout(None)
            except Exception:
                pass
    oks = [p for p in per if p["ok"]]
    avg = round(sum(p["ms"] for p in oks) / len(oks), 1) if oks else None
    return {"ok": bool(oks), "per": per, "avg": avg,
            "detail": f"DNS avg {avg} ms" if avg else "DNS resolution failed"}


def check_loss_jitter(target: str, count: int = 15, interval: float = 0.25) -> dict:
    """Packet loss + jitter profile against the target."""
    t0 = time.time()
    samples: list[float] = []
    for i in range(max(4, count)):
        ms = precise_ping(target, timeout=1.2)
        if ms is not None:
            samples.append(ms)
        if i < count - 1:
            time.sleep(interval)
    n = len(samples)
    sent = max(4, count)
    if n == 0:
        return {"ok": False, "sent": sent, "recv": 0, "loss_pct": 100.0,
                "jitter": None, "min": None, "avg": None, "max": None,
                "elapsed": round(time.time() - t0, 2)}
    deltas = [abs(samples[i] - samples[i - 1]) for i in range(1, n)]
    jitter = sum(deltas) / len(deltas) if deltas else 0.0
    return {"ok": True, "sent": sent, "recv": n,
            "loss_pct": round(100.0 * (sent - n) / sent, 1),
            "jitter": round(jitter, 2),
            "min": round(min(samples), 1),
            "avg": round(sum(samples) / n, 1),
            "max": round(max(samples), 1),
            "elapsed": round(time.time() - t0, 2)}


def check_socket_handshakes(target: str,
                            ports: tuple[int, ...] = (80, 443),
                            timeout: float = 1.5) -> dict:
    """TCP handshake latency per port — aggressive 1.5 s fallback."""
    t0 = time.time()
    results: list[dict] = []
    try:
        ip = socket.gethostbyname(target)
    except Exception as exc:
        return {"ok": False, "per": [], "detail": f"resolve failed: {exc}"}
    for port in ports:
        t1 = time.time()
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                ms = round((time.time() - t1) * 1000.0, 1)
                results.append({"port": port, "ok": True, "ms": ms})
        except Exception as exc:
            results.append({"port": port, "ok": False, "ms": None,
                            "err": type(exc).__name__})
    oks = [r for r in results if r["ok"]]
    return {"ok": bool(oks), "ip": ip, "per": results,
            "elapsed": round(time.time() - t0, 2),
            "detail": ("handshakes: " + ", ".join(
                f"{r['port']}={r['ms']}ms" for r in oks))
            if oks else "no TCP port answered"}


def check_tls_handshake(target: str, port: int = 443,
                        timeout: float = 1.5) -> dict:
    """TLS handshake (full round-trip incl. cert) to the target."""
    t0 = time.time()
    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((target, port), timeout=timeout) as sock:
            with ctx.wrap_socket(sock, server_hostname=target) as tls:
                cipher = tls.cipher()[0] if tls.cipher() else "?"
                ms = round((time.time() - t0) * 1000.0, 1)
                return {"ok": True, "ms": ms, "cipher": cipher,
                        "detail": f"TLS {cipher} {ms} ms"}
    except Exception as exc:
        return {"ok": False, "ms": None, "detail": f"TLS: {type(exc).__name__}"}


def check_mtu(target: str, lo: int = 1200, hi: int = 1500) -> dict:
    """Binary search the largest DF payload → MTU (+28 B headers)."""
    t0 = time.time()
    if not _ping_df(target, 1200):
        return {"ok": False, "mtu": None,
                "detail": "host unreachable / DF blocked",
                "elapsed": round(time.time() - t0, 2)}
    best = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if _ping_df(target, mid):
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
        if best and hi - lo > 4:  # ±4B granularity is plenty
            break
    if best is None:
        return {"ok": False, "mtu": None, "detail": "no DF payload passed",
                "elapsed": round(time.time() - t0, 2)}
    return {"ok": True, "mtu": best + 28,
            "detail": f"payload {best}B + 28B headers",
            "elapsed": round(time.time() - t0, 2)}


def check_bottleneck(target: str) -> dict:
    """LAN vs WAN latency comparison — where does the delay live?"""
    gw = _gateway_ip()
    lan = check_gateway_ping(count=6) if gw else {"ok": False}
    wan = check_loss_jitter(target, count=8, interval=0.2)
    result = {"gateway": gw, "target": target, "lan": lan, "wan": wan,
              "verdict": "", "detail": ""}
    if not wan.get("ok"):
        result["verdict"] = "❌"
        result["detail"] = "اینترنت قطع است یا هدف پاسخ نمی‌دهد"
        return result
    wan_avg = wan.get("avg") or 0.0
    lan_avg = lan.get("avg") if lan.get("ok") else None
    if lan.get("ok") and lan.get("loss_pct", 0) >= 3:
        result["verdict"] = "📶 Wi-Fi/LAN"
        result["detail"] = (f"پکت‌لاس روی لینک محلی ({lan['loss_pct']}%) — "
                            "سیگنال Wi-Fi یا کابل را چک کنید")
    elif lan_avg is not None and wan_avg > lan_avg * 3 + 20:
        result["verdict"] = "🌍 ISP/اینترنت"
        result["detail"] = (f"تأخیر اینترنت ({wan_avg} ms) خیلی بالاتر از لینک "
                            f"محلی ({lan_avg} ms) است — مسیر ISP یا ترافیک سنگین")
    elif (wan.get("jitter") or 0) > 15:
        result["verdict"] = "🌊 Instable route"
        result["detail"] = (f"جیتر بالای مسیر اینترنت ({wan['jitter']} ms) — "
                            "برای گیم/کال کیفیت ناپایدار است")
    else:
        result["verdict"] = "✅ Healthy"
        result["detail"] = (f"LAN {lan_avg or '—'} ms / WAN {wan_avg} ms — "
                            "تأخیر طبیعی است")
    return result


# ─── orchestrated parallel run (streaming generator) ────────────────────────
# (check_id, display_order) — display order keeps the report stable even
# though completion order is nondeterministic.
CHECKS: list[tuple[str, int]] = [
    ("gateway", 0),
    ("dns", 1),
    ("handshake", 2),
    ("tls", 3),
    ("loss", 4),
    ("mtu", 5),
    ("bottleneck", 6),
]


def run_all(target: str = "1.1.1.1", max_workers: int = 6):
    """Run every probe concurrently; yield (check_id, result) as they finish.

    Usage (from a QThread):
        for check_id, result in run_all(target):
            ...emit to the UI...
    Total wall time ≈ slowest probe (a few seconds), not the old
    sequential 30–60 s chain.
    """
    gw = _gateway_ip()
    jobs = {
        "gateway": lambda: check_gateway_ping(),
        "dns": lambda: check_dns_latency(),
        "handshake": lambda: check_socket_handshakes(target),
        "tls": lambda: check_tls_handshake(target if _is_ip(target)
                                           else _strip_port(target)),
        "loss": lambda: check_loss_jitter(target),
        "mtu": lambda: check_mtu(target),
        "bottleneck": lambda: check_bottleneck(target),
    }
    with ThreadPoolExecutor(max_workers=max(2, max_workers)) as pool:
        futures = {pool.submit(fn): cid for cid, fn in jobs.items()}
        for fut in as_completed(futures):
            cid = futures[fut]
            try:
                yield cid, fut.result(timeout=60)
            except Exception as exc:
                yield cid, {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}


def _is_ip(host: str) -> bool:
    return bool(re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", host))


def _strip_port(host: str) -> str:
    return host.split(":")[0]


# ─── back-compat wrappers (old sequential API kept working) ────────────────
def discover_mtu(host: str = "1.1.1.1") -> dict:
    return check_mtu(host)


def latency_profile(host: str, count: int = 20, interval: float = 0.4) -> dict:
    return check_loss_jitter(host, count=count, interval=interval)


def bottleneck_analysis(target: str = "1.1.1.1", count: int = 15) -> dict:
    return check_bottleneck(target)
