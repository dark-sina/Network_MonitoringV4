"""app4.engine — the monitoring engine (pure logic, zero UI imports).

Runs in a QThread, samples system/network metrics with psutil on a fixed
interval and emits Qt signals. Because it never touches widgets, the same
engine can later drive a CLI or the tray. All heavy/parallel work stays
inside the thread; the GUI thread only receives ready-made snapshots.

CPU metrics (root-cause fix, request #1):
* The Dashboard total and the top-processes table are fed from the SAME
  normalized engine — app4.procmon.get_sampler() — whose per-process
  values are ``Δcpu_time / Δt / logical_cores`` clamped to [0..100] and
  whose system value is measured over the identical Δt window. The old
  raw ``Process.cpu_percent()`` path (which reports multi-core sums like
  133.8% / 1382%) is gone entirely.
* No more blocking ``time.sleep(0.45)`` per tick: the sampler thread
  already measures deltas continuously, so a tick is a cheap read.
"""

import datetime
import socket
import threading
import time

import psutil
from PySide6.QtCore import QThread, Signal

from app4 import notifier
from app4 import procmon
from app4.strings import tr


class EngineSnapshot(dict):
    """A plain dict snapshot; kept a thin subclass for future typing."""


class MonitorEngine(QThread):
    """Background sampler emitting :meth:`snapshot` every interval."""

    snapshot = Signal(object)      # EngineSnapshot
    threshold_hit = Signal(str, float, float)  # metric, value, limit
    failed = Signal(str)           # fatal engine error (Persian-friendly)
    notify_done = Signal(list)     # [(name, ok, detail), ...] from worker

    def __init__(self, interval: float = 2.0, thresholds: dict | None = None,
                 parent=None, lang: str = "fa"):
        super().__init__(parent)
        self.interval = max(0.5, float(interval))
        self.lang = lang
        self.thresholds = thresholds or {}
        self._stop = False
        self._host_ip: str | None = None   # resolved in background (see run())
        self._last_snap: EngineSnapshot | None = None
        self._channels: list[dict] = []
        self._pending_status = False
        self._alert_cooldown: dict[str, float] = {}
        self._sampler: procmon.ProcessSampler | None = None

    # ── thread body ────────────────────────────────────────────────────────
    def run(self):  # noqa: D102 — QThread override
        boot = psutil.boot_time()
        # The shared, normalized process sampler — one thread for the whole
        # app; engine / Processes tab / Game Boost all reuse it.
        try:
            self._sampler = procmon.get_sampler(interval=self.interval)
        except Exception:
            self._sampler = None
        # Resolve the host IP in a background thread: socket.gethostbyname()
        # can block for hundreds of ms (or longer) and would otherwise stall
        # the sampler thread — including stop() handling.
        threading.Thread(target=self._resolve_host_ip, daemon=True,
                         name="netmon-hostip").start()
        while not self._stop:
            t0 = time.time()
            try:
                snap = self._sample(boot)
            except Exception as exc:  # keep the engine alive on transient errors
                self.failed.emit(f"{type(exc).__name__}: {exc}")
                self._sleep(self.interval)
                continue
            self.snapshot.emit(snap)
            self._check_thresholds(snap)
            if self._pending_status:
                self._pending_status = False
                self._send_status(snap)
            self._last_snap = snap
            self._sleep(max(0.2, self.interval - (time.time() - t0)))

    def stop(self):
        self._stop = True

    def _resolve_host_ip(self):
        """Resolve the local host IP off the sampler thread (may block)."""
        try:
            self._host_ip = socket.gethostbyname(socket.gethostname())
        except Exception:
            self._host_ip = "?"

    def set_channels(self, channels: list[dict]):
        """Update notification channels (called from the GUI thread)."""
        self._channels = list(channels or [])

    def request_status_report(self):
        """Ask the worker to send a status report on its next tick."""
        self._pending_status = True

    def _sleep(self, seconds: float):
        # Small steps so stop() reacts quickly.
        end = time.time() + seconds
        while not self._stop and time.time() < end:
            time.sleep(min(0.05, max(0.01, end - time.time())))

    @property
    def last_snapshot(self) -> EngineSnapshot | None:
        """Most recent sampled snapshot (thread-safe read for web panel)."""
        return self._last_snap

    # ── sampling ───────────────────────────────────────────────────────────
    def _sample(self, boot: float) -> EngineSnapshot:
        vm = psutil.virtual_memory()
        net0 = psutil.net_io_counters()
        t0 = time.time()
        self._sleep(0.35)               # short, fixed delta window for net rates (cancellable)
        net1 = psutil.net_io_counters()
        dt = max(1e-6, time.time() - t0)
        dl = max(0, net1.bytes_recv - net0.bytes_recv) / dt
        ul = max(0, net1.bytes_sent - net0.bytes_sent) / dt

        # ── normalized CPU budget (same engine as the Processes tab) ──
        sys_cpu = 0.0
        per_core: list[float] = []
        procs: list[tuple[str, float, float, int]] = []
        if self._sampler is not None:
            try:
                sysd = self._sampler.system_cpu()
                sys_cpu = float(sysd.get("cpu") or 0.0)
                per_core = list(sysd.get("per_core") or [])
                rows = self._sampler.snapshot()
                procs = [(r["name"], float(r["cpu"]), float(r["ram_pct"]),
                          int(r["pid"])) for r in rows]
            except Exception:
                procs = []
        if not per_core:  # sampler not ready yet — direct, cheap fallback
            try:
                per_core = [round(c, 1) for c in
                            psutil.cpu_percent(percpu=True, interval=None)]
                sys_cpu = round(sum(per_core) / len(per_core), 1) if per_core else 0.0
            except Exception:
                pass

        # Top processes by normalized CPU then RAM — already clamped 0..100.
        top = sorted(procs, key=lambda x: (x[1] + x[2]), reverse=True)[:8]

        # Cached value resolved in the background; never block the sampler.
        host_ip = self._host_ip if self._host_ip is not None else "?"

        return EngineSnapshot(
            ts=time.time(),
            time=datetime.datetime.now().strftime("%H:%M:%S"),
            cpu_total=round(sys_cpu, 1),
            cpu_cores=per_core,
            ram_used=vm.percent,
            ram_total_gb=round(vm.total / 2**30, 2),
            dl=dl,
            ul=ul,
            uptime=self._fmt_uptime(time.time() - boot, self.lang),
            top=top,
            host=socket.gethostname(),
            host_ip=host_ip,
        )

    @staticmethod
    def _fmt_uptime(seconds: float, lang: str = "fa") -> str:
        s = int(seconds)
        d, s = divmod(s, 86400)
        h, s = divmod(s, 3600)
        m, s = divmod(s, 60)
        parts = []
        if d:
            parts.append(f"{d} {tr(lang, 'up_day')}")
        if h:
            parts.append(f"{h} {tr(lang, 'up_hour')}")
        parts.append(f"{m} {tr(lang, 'up_min')}")
        return " ".join(parts)

    # ── thresholds ─────────────────────────────────────────────────────
    COOLDOWN = 300.0  # seconds between repeated alerts for the same metric

    def _check_thresholds(self, snap: EngineSnapshot):
        th = self.thresholds or {}
        now = time.time()
        labels = {"cpu_total": tr(self.lang, "metric_cpu"),
                  "ram_used": tr(self.lang, "metric_ram")}
        for key, label in labels.items():
            limit = th.get(key)
            if not limit or snap[key] < float(limit):
                continue
            if now - self._alert_cooldown.get(key, 0.0) < self.COOLDOWN:
                continue
            self._alert_cooldown[key] = now
            self.threshold_hit.emit(label, float(snap[key]), float(limit))
            if self._channels:
                text = (f"🚨 <b>{label}</b> {tr(self.lang, 'alert_threshold')}\n"
                        + tr(self.lang, "alert_value").format(
                            value=f"{snap[key]:.0f}", limit=f"{float(limit):.0f}")
                        + "\n" + tr(self.lang, "alert_host").format(
                            host=host_fqdn())
                        + "\n" + tr(self.lang, "alert_time").format(
                            time=snap["time"]))
                self.notify_done.emit(
                    notifier.send_all(self._channels, text, self.lang))

    def _send_status(self, snap: EngineSnapshot):
        """Build the status text and push it through all channels."""
        text = (f"📡 <b>{tr(self.lang, 'app_title')} v4</b>\n"
                f"🖥 {host_fqdn()}\n"
                f"⏱ {snap['time']}\n"
                f"🧠 CPU: {snap['cpu_total']}%   💾 RAM: {snap['ram_used']}%\n"
                f"⬇ {snap['dl']:,.0f} B/s   ⬆ {snap['ul']:,.0f} B/s\n"
                f"⏳ Uptime: {snap['uptime']}")
        if not self._channels:
            self.notify_done.emit([])
            return
        self.notify_done.emit(notifier.send_all(self._channels, text, self.lang))


_HOST_FQDN_CACHE: str | None = None


def host_fqdn() -> str:
    """Human-friendly 'host (ip)' for status reports (cached)."""
    global _HOST_FQDN_CACHE
    if _HOST_FQDN_CACHE is not None:
        return _HOST_FQDN_CACHE
    host = socket.gethostname()
    try:
        _HOST_FQDN_CACHE = f"{host} ({socket.gethostbyname(host)})"
    except Exception:
        _HOST_FQDN_CACHE = host
    return _HOST_FQDN_CACHE
