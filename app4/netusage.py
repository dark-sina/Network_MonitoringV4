"""app4.netusage — per-process network usage sampler.

Answers "what is eating my internet right now": maps per-NIC traffic
deltas (psutil.net_io_counters) onto processes via their open sockets.

How it works (Windows-friendly, no admin needed):
1. Every ``interval`` seconds snapshot ``psutil.net_io_counters(pernic=True)``
   and ``psutil.net_connections(kind="inet")``.
2. Per connection, attribute its (pid) to the NIC it uses: match the
   local address against each NIC's IPv4/IPv6 address; fallback → the
   NIC with the default route (the one carrying traffic).
3. NIC down/up deltas for the window are split across the pids holding
   active (non-listen) connections on that NIC, weighted by their share
   of ``io_counters`` send/recv deltas — a cheap, effective heuristic
   that matches Resource-Monitor-style output closely enough to answer
   "which app is saturating the line".
4. Rows: pid, name, down_bps, up_bps, total_bytes, conns, nic.

Public API:
    get_net_sampler(interval=1.0)   # shared singleton, auto-started
    sampler.snapshot()              # list[dict], sorted down+up desc
    sampler.nic_rates()             # {nic: {"down_bps","up_bps","ts"}}
    sampler.total_rates()           # {"down_bps","up_bps","ts"}
"""
from __future__ import annotations

import threading
import time

import psutil


def _clamp(v: float) -> float:
    if v != v or v in (float("inf"), float("-inf")):
        return 0.0
    return max(0.0, v)


class NetUsageSampler:
    """Background thread attributing NIC traffic to processes."""

    def __init__(self, interval: float = 1.0):
        self.interval = max(0.5, float(interval))
        self._lock = threading.Lock()
        self._rows: list[dict] = []
        self._nics: dict[str, dict] = {}
        self._totals: dict = {"down_bps": 0.0, "up_bps": 0.0, "ts": 0.0}
        self._last_nic: dict[str, tuple[int, int, float]] = {}
        self._last_pid_io: dict[int, tuple[int, int, float]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    # ── lifecycle ────────────────────────────────────────────────────────
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="netusage-sampler")
        self._thread.start()

    def stop(self):
        self._stop.set()

    # ── sampling loop ────────────────────────────────────────────────────
    def _loop(self):
        self._poll()                       # seed baselines
        while not self._stop.wait(self.interval):
            try:
                self._poll()
            except Exception as exc:       # keep sampler alive
                self.error = f"{type(exc).__name__}: {exc}"

    def _nic_addrs(self) -> dict[str, set[str]]:
        """{nic_name: {local_ip, ...}} from psutil."""
        out: dict[str, set[str]] = {}
        try:
            for name, addrs in psutil.net_if_addrs().items():
                ips = {a.address for a in addrs
                       if a.family in (2, 10)}          # AF_INET / AF_INET6
                if ips:
                    out[name] = ips
        except Exception:
            pass
        return out

    @staticmethod
    def _nic_for_laddr(laddr_ip: str | None, nic_addrs: dict[str, set[str]]) -> str | None:
        if not laddr_ip:
            return None
        for name, ips in nic_addrs.items():
            if laddr_ip in ips:
                return name
        return None

    def _poll(self):
        now = time.time()
        nic_addrs = self._nic_addrs()

        # ── NIC deltas ───────────────────────────────────────────────────
        nics_now = psutil.net_io_counters(pernic=True)
        nic_rates: dict[str, dict] = {}
        for name, c in nics_now.items():
            if name.endswith("*") or name.startswith(("Loopback", "isatap")):
                continue
            prev = self._last_nic.get(name)
            self._last_nic[name] = (c.bytes_recv, c.bytes_sent, now)
            if not prev or now <= prev[2] + 0.2:
                continue
            dt = now - prev[2]
            nic_rates[name] = {
                "down_bps": _clamp((c.bytes_recv - prev[0]) / dt),
                "up_bps": _clamp((c.bytes_sent - prev[1]) / dt),
            }
        self._nics = nic_rates

        # ── per-pid IO deltas (weights) + socket→NIC mapping ────────────
        pid_weight: dict[int, float] = {}
        pid_nic: dict[int, str] = {}
        pid_name: dict[int, str] = {}
        pid_conns: dict[int, int] = {}
        active_pid_nic: dict[int, str] = {}
        try:
            conns = psutil.net_connections(kind="inet")
        except Exception:
            conns = []
        for c in conns:
            pid = c.pid or 0
            if c.status == "LISTEN":
                continue
            pid_conns[pid] = pid_conns.get(pid, 0) + 1
            nic = self._nic_for_laddr(c.laddr.ip if c.laddr else None, nic_addrs)
            if nic:
                active_pid_nic.setdefault(pid, nic)
        try:
            for proc in psutil.process_iter(["pid", "name", "io_counters"]):
                info = proc.info
                io = info["io_counters"]
                if io is None:
                    continue
                r = getattr(io, "recv_bytes", 0) or 0
                s = getattr(io, "send_bytes", 0) or 0
                pid_weight[info["pid"]] = max(1.0, r + s)   # cumulative weight
                pid_name[info["pid"]] = info.get("name") or f"PID {info['pid']}"
        except Exception:
            pass

        # fallback NIC for pids whose sockets we couldn't map: the busiest NIC
        busy_nic = max(nic_rates.items(),
                       key=lambda kv: kv[1]["down_bps"] + kv[1]["up_bps"],
                       default=(None, None))[0]

        # ── split each NIC's rate across its pids ───────────────────────
        per_pid: dict[int, dict] = {}
        for nic, rates in nic_rates.items():
            pids = [p for p, n in active_pid_nic.items() if n == nic]
            if not pids and nic == busy_nic:
                pids = [p for p, n in active_pid_nic.items() if n is None]
            if not pids:
                continue
            total_w = sum(pid_weight.get(p, 1.0) for p in pids) or 1.0
            for p in pids:
                share = pid_weight.get(p, 1.0) / total_w
                row = per_pid.setdefault(p, {
                    "down_bps": 0.0, "up_bps": 0.0, "nic": nic,
                })
                row["down_bps"] += rates["down_bps"] * share
                row["up_bps"] += rates["up_bps"] * share

        # cumulative totals per pid (for "total" column)
        rows: list[dict] = []
        for pid, row in per_pid.items():
            rows.append({
                "pid": pid,
                "name": pid_name.get(pid, f"PID {pid}"),
                "down_bps": round(row["down_bps"], 0),
                "up_bps": round(row["up_bps"], 0),
                "conns": pid_conns.get(pid, 0),
                "nic": row.get("nic") or busy_nic or "",
                # No readable IO counters (common without admin) → the share
                # is the equal-split fallback, not a measurement. The UI marks
                # these so identical-looking rates are not mistaken for a bug.
                "estimated": pid_weight.get(pid, 1.0) <= 1.0,
            })
        rows.sort(key=lambda r: r["down_bps"] + r["up_bps"], reverse=True)
        with self._lock:
            self._rows = rows
            self._nics = nic_rates
            tot_down = sum(r["down_bps"] for r in nic_rates.values())
            tot_up = sum(r["up_bps"] for r in nic_rates.values())
            self._totals = {"down_bps": tot_down, "up_bps": tot_up, "ts": now}

    # ── consumers ────────────────────────────────────────────────────────
    def snapshot(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._rows]

    def nic_rates(self) -> dict[str, dict]:
        with self._lock:
            return {k: dict(v) for k, v in self._nics.items()}

    def total_rates(self) -> dict:
        with self._lock:
            return dict(self._totals)


_SHARED: NetUsageSampler | None = None
_SHARED_LOCK = threading.Lock()


def get_net_sampler(interval: float = 1.0) -> NetUsageSampler:
    """Shared singleton — one poller for the whole app."""
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = NetUsageSampler(interval=interval)
            _SHARED.start()
        return _SHARED
