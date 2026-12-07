"""app4.procmon — accurate, thread-safe process metrics sampler.

Root-cause fix for the CPU% bug family ("1382%" and "133.8%"):

* psutil's ``Process.cpu_percent()`` is accumulated across ALL logical
  cores — a single fully-busy core on a 14-core box reports 100%×14.
  The Task-Manager-equivalent value is:

      cpu% = (Δcpu_time / Δwall_time) / logical_cores × 100

  clamped hard to [0.0, 100.0].

* Windows charges ALL idle CPU time to PID 0 (System Idle Process) —
  measured on a 16-core box at 33 s of cpu_time during a 2 s window.
  Summing PID 0 like a real process creates a phantom ~100% row and
  inflates the per-process total ~9× above real system busy. It is
  excluded from per-process accounting (Task-Manager-equivalent).

* This module keeps ONE background sampler thread that polls on a fixed
  interval, computes per-PID deltas itself (thread-safe via a lock) and
  — critically — measures SYSTEM CPU over the exact same Δt window from
  ``cpu_times()`` so the Dashboard "Total CPU" widget and the process
  table can never disagree: both draw from the same normalized budget.
  Because per-process deltas are drawn from that same finite system
  budget, their sum is mathematically bounded by 100% (modulo a few
  percent of sampling skew / AccessDenied processes — Task Manager
  shows the same behaviour).

Public API:
    sampler = get_sampler(interval=2.0)   # shared singleton, auto-started
    sampler = ProcessSampler(interval=2.0)  # explicit instance
    sampler.start() / stop()
    rows = sampler.snapshot()      # list[dict] — always a fresh copy
    sys  = sampler.system_cpu()    # {"cpu": 0..100, "per_core": [...], "ts"}

Snapshot row keys: pid, name, exe, cpu (0..100), ram_mb, ram_pct,
read_bps, write_bps, conns (socket count).
"""
import threading
import time

import psutil


def _clamp_pct(v: float) -> float:
    """Hard clamp to [0.0, 100.0] — no NaN, no negative, no >100."""
    if v != v or v in (float("inf"), float("-inf")):   # NaN / inf guard
        return 0.0
    return min(100.0, max(0.0, v))


class ProcessSampler:
    """Single-threaded poller producing normalized, clamped metrics."""

    def __init__(self, interval: float = 2.0):
        self.interval = max(0.5, float(interval))
        self._lock = threading.Lock()
        self._rows: list[dict] = []
        self._last: dict[int, dict] = {}     # pid -> {cpu_t, io_r, io_w, ts}
        self._last_sys: dict | None = None   # same-window system cpu_times
        self._sys: dict = {"cpu": 0.0, "per_core": [], "ts": 0.0}
        self._cores = psutil.cpu_count(logical=True) or 1
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    # ── lifecycle ────────────────────────────────────────────────────────
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True,
                                        name="procmon-sampler")
        self._thread.start()

    def stop(self):
        self._stop.set()

    @property
    def cores(self) -> int:
        return self._cores

    # ── sampling loop ────────────────────────────────────────────────────
    def _loop(self):
        # First pass seeds baselines (deltas need 2 samples).
        self._poll()
        while not self._stop.wait(self.interval):
            try:
                self._poll()
            except Exception as exc:  # keep the sampler alive
                self.error = f"{type(exc).__name__}: {exc}"

    def _poll(self):
        now = time.time()
        cores = self._cores
        new_last: dict[int, dict] = {}
        rows: list[dict] = []

        # ── system CPU over the SAME window as per-process deltas ──
        try:
            sys_t = psutil.cpu_times()
            per_core = psutil.cpu_percent(percpu=True, interval=None)
            sys_cpu = 0.0
            prev_sys = self._last_sys
            if prev_sys and now > prev_sys["ts"] + 0.2:
                dt_s = now - prev_sys["ts"]
                total = sum(getattr(sys_t, f) - getattr(prev_sys["ct"], f)
                            for f in sys_t._fields)
                idle = getattr(sys_t, "idle", 0.0) - getattr(prev_sys["ct"], "idle", 0.0)
                if total > 0:
                    sys_cpu = _clamp_pct(100.0 * (1.0 - idle / total))
            self._last_sys = {"ct": sys_t, "ts": now}
            self._sys = {"cpu": sys_cpu, "per_core": [round(c, 1) for c in per_core],
                         "ts": now}
        except Exception:
            pass

        for proc in psutil.process_iter(["pid", "name", "exe", "status",
                                         "memory_info", "memory_percent",
                                         "cpu_times", "io_counters"]):
            info = proc.info
            pid = info["pid"]
            if pid == 0:
                # ROOT CAUSE (measured): Windows charges ALL idle CPU time
                # to PID 0 (System Idle Process) — on this 16-core box it
                # accumulated 33 s of cpu_time during a 2 s window. Summing
                # it like a real process produced a phantom ~100% row and
                # inflated the per-process total ~9× above system busy.
                # Task-Manager-equivalent accounting excludes it.
                continue
            try:
                cpu_t = sum(info["cpu_times"]) if info["cpu_times"] else 0.0
                mem = info["memory_info"]
                ram_mb = (mem.rss / (1024 * 1024)) if mem else 0.0
                io = info["io_counters"]
                io_read = getattr(io, "read_bytes", 0) or 0
                io_write = getattr(io, "write_bytes", 0) or 0
                io_recv = getattr(io, "recv_bytes", io_read)
                io_send = getattr(io, "send_bytes", io_write)
            except (psutil.NoSuchProcess, psutil.AccessDenied,
                    psutil.ZombieProcess):
                continue
            except Exception:
                continue

            cpu_pct = 0.0
            read_bps = write_bps = 0.0
            prev = self._last.get(pid)
            if prev and now > prev["ts"] + 0.2:
                dt = now - prev["ts"]
                # Task-Manager semantics: normalized across ALL logical cores
                # and clamped — a process can never display more than 100%.
                cpu_pct = _clamp_pct(
                    (cpu_t - prev["cpu_t"]) / dt / cores * 100.0)
                read_bps = max(0.0, (io_recv - prev["io_r"]) / dt)
                write_bps = max(0.0, (io_send - prev["io_w"]) / dt)

            new_last[pid] = {"cpu_t": cpu_t, "io_r": io_recv, "io_w": io_send,
                             "ts": now}
            rows.append({
                "pid": pid,
                "name": info.get("name") or f"PID {pid}",
                "exe": info.get("exe") or "",
                "cpu": round(cpu_pct, 1),
                "ram_mb": round(ram_mb, 1),
                "ram_pct": round(info.get("memory_percent") or 0.0, 1),
                "read_bps": round(read_bps, 0),
                "write_bps": round(write_bps, 0),
                "conns": 0,
                # "stopped" is what the Processes tab paints as ⏸
                "state": (info.get("status") or "running").lower(),
            })

        # prune dead pids
        self._last = new_last
        with self._lock:
            self._rows = rows

    # ── consumers ────────────────────────────────────────────────────────
    def snapshot(self) -> list[dict]:
        """Thread-safe copy of the latest rows."""
        with self._lock:
            return [dict(r) for r in self._rows]

    def system_cpu(self) -> dict:
        """{"cpu": 0..100, "per_core": [...], "ts": epoch}.

        Measured over the same Δt window as the per-process deltas, so the
        Dashboard total and the process table always agree.
        """
        with self._lock:
            return dict(self._sys, per_core=list(self._sys.get("per_core", [])))

    def attach_connection_counts(self, counts: dict[int, int]) -> None:
        """Merge {pid: n_sockets} produced by the socket inspector."""
        with self._lock:
            for r in self._rows:
                r["conns"] = counts.get(r["pid"], 0)


# ── shared singleton (engine + processes tab + automation all reuse it) ─────
_SHARED: ProcessSampler | None = None
_SHARED_LOCK = threading.Lock()


def get_sampler(interval: float = 2.0) -> ProcessSampler:
    """Return the shared sampler, starting it on first use.

    Every consumer (engine snapshot, Processes tab, Game Boost) must use
    this singleton — two independent samplers would double the polling
    cost and their windows would disagree.
    """
    global _SHARED
    with _SHARED_LOCK:
        if _SHARED is None:
            _SHARED = ProcessSampler(interval=interval)
            _SHARED.start()
        return _SHARED
