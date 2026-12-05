"""
netmon.net_usage
──────────────────
Per-process REAL network usage monitoring (NetworkUsageMonitor) plus
the small NetworkDiff helper it returns per sample.
"""
from netmon._base import *
from netmon.win_tcp_estats import *

# ─── NetworkDiff Helper Class ────────────────────────────────────────────────
class NetworkDiff:
    """Helper class to hold network speed differences."""

    def __init__(self, bytes_recv: int, bytes_sent: int):
        self.bytes_recv = bytes_recv
        self.bytes_sent = bytes_sent


# ─── Per-process REAL network usage monitor ──────────────────────────────────
class NetworkUsageMonitor:
    """
    Measures REAL internet (socket-level) traffic per process — completely
    independent of disk read/write activity. There is no single cross-platform
    OS API for this, so each platform uses the correct native source:

      • Windows : TCP ESTATS (iphlpapi.dll) — actual bytes sent/received per
                  TCP connection, read straight from the kernel's TCP stack.
      • Linux   : `ss -tinp` — kernel tcp_info counters (bytes_acked /
                  bytes_received), the same source tools like `ss`/`nethogs`
                  style utilities use.
      • macOS   : `nettop -P` — built-in per-process network byte counters.

    All backends return CUMULATIVE byte counters. This class keeps the
    previous reading per connection/process and converts the difference
    between two ticks into "percent of link speed", exactly like the rest
    of the app already reports bandwidth.
    """

    def __init__(self):
        self._cache: dict = {}  # key -> (bytes_in, bytes_out, timestamp)
        self._win_enabled_keys = (
            set()
        )  # Windows: connections already enabled for ESTATS

    def sample(
        self,
        link_speed_bps: float,
        min_dt: float = 0.05,
        connections: list | None = None,
    ) -> dict[int, dict]:
        """
        Returns {pid: {"percent": float, "bytes_in_ps": float, "bytes_out_ps": float}}
        using REAL socket byte counters (percent = % of link speed; bytes_*_ps = raw
        measured throughput in bytes/sec for that process).

        `connections` (optional): a pre-fetched list of psutil connection tuples
        (kind="inet") from the caller's own polling tick. When provided, the
        Windows backend filters it down to tcp4 itself instead of issuing its
        own separate psutil.net_connections() call — avoiding a redundant,
        relatively expensive syscall on every tick.
        """
        if IS_WINDOWS:
            raw = self._sample_windows(connections)
        elif IS_LINUX:
            raw = self._sample_linux()
        elif IS_MACOS:
            raw = self._sample_macos()
        else:
            raw = {}

        now = time.time()
        result: dict[int, dict] = defaultdict(
            lambda: {"percent": 0.0, "bytes_in_ps": 0.0, "bytes_out_ps": 0.0}
        )
        seen_keys = set()

        for key, (b_in, b_out) in raw.items():
            pid = key[0] if isinstance(key, tuple) else key
            seen_keys.add(key)
            prev = self._cache.get(key)
            self._cache[key] = (b_in, b_out, now)
            if prev is None:
                continue  # first time we see this connection/process — no delta yet
            p_in, p_out, p_ts = prev
            dt = now - p_ts
            if dt < min_dt:
                continue
            d_in = max(0, b_in - p_in)
            d_out = max(0, b_out - p_out)
            in_ps, out_ps = d_in / dt, d_out / dt
            entry = result[pid]
            entry["bytes_in_ps"] += in_ps
            entry["bytes_out_ps"] += out_ps
            if link_speed_bps > 0:
                entry["percent"] += (in_ps + out_ps) * 8 / link_speed_bps * 100

        # Drop cache entries for connections/processes that disappeared,
        # so a closed+reopened connection doesn't produce a bogus delta.
        for key in list(self._cache.keys()):
            if key not in seen_keys:
                del self._cache[key]

        return dict(result)

    # ── Windows: TCP ESTATS, keyed per TCP connection ─────────────────────
    def _sample_windows(self, connections: list | None = None) -> dict:
        out = {}
        if connections is None:
            # No shared list was provided (e.g. called standalone) — fall
            # back to fetching it ourselves, same as before.
            try:
                conns = psutil.net_connections(kind="tcp4")
            except (psutil.AccessDenied, RuntimeError):
                return out
        else:
            # Reuse the caller's already-fetched kind="inet" list — just
            # filter it down to tcp4 (family=AF_INET, type=SOCK_STREAM),
            # which is exactly what kind="tcp4" would have returned.
            conns = [
                c
                for c in connections
                if c.family == socket.AF_INET and c.type == socket.SOCK_STREAM
            ]

        current_keys = set()
        for c in conns:
            if (
                not c.pid
                or c.status != psutil.CONN_ESTABLISHED
                or not c.laddr
                or not c.raddr
            ):
                continue
            key = (c.pid, c.laddr.ip, c.laddr.port, c.raddr.ip, c.raddr.port)
            current_keys.add(key)
            try:
                row = _win_make_tcprow(
                    c.laddr.ip, c.laddr.port, c.raddr.ip, c.raddr.port
                )
            except OSError:
                continue  # e.g. malformed/loopback edge case

            if key not in self._win_enabled_keys:
                _win_enable_tcp_estats(row)
                self._win_enabled_keys.add(key)
                continue  # give the kernel this tick to start collecting

            stats = _win_read_tcp_estats(row)
            if stats is not None:
                b_in, b_out = stats
                out[key] = (b_in, b_out)

        # Only prune enabled-tracking for connections that actually closed —
        # NOT for ones that were just enabled and haven't been read yet.
        # (Bug fix: previously this was intersected against `seen_keys` inside
        # sample(), which only contains keys with a *successful read*, so a
        # freshly-enabled connection was wiped before it ever got a chance to
        # be read — every connection was stuck "just enabled" forever and the
        # UI always showed 0.00%.)
        self._win_enabled_keys &= current_keys
        return out

    # ── Linux: `ss -tinp` (kernel tcp_info bytes_acked/bytes_received) ────
    def _sample_linux(self) -> dict:
        out = defaultdict(lambda: [0, 0])
        try:
            raw = subprocess.check_output(
                ["ss", "-tinp"], timeout=3, stderr=subprocess.DEVNULL
            ).decode("utf-8", errors="ignore")
        except Exception as exc:
            log.debug(
                "ss -tinp failed (per-process network usage unavailable): %s", exc
            )
            return {}

        current_pid = None
        for line in raw.splitlines():
            if line.startswith((" ", "\t")):
                if current_pid is None:
                    continue
                m_in = re.search(r"bytes_received:(\d+)", line)
                m_out = re.search(r"bytes_acked:(\d+)", line)
                if m_in:
                    out[current_pid][0] += int(m_in.group(1))
                if m_out:
                    out[current_pid][1] += int(m_out.group(1))
            else:
                current_pid = None
                m = re.search(r"pid=(\d+)", line)
                if m:
                    current_pid = int(m.group(1))
        return {pid: tuple(v) for pid, v in out.items()}

    # ── macOS: `nettop -P` (built-in per-process byte counters) ───────────
    def _sample_macos(self) -> dict:
        out = {}
        try:
            raw = subprocess.check_output(
                ["nettop", "-P", "-x", "-l", "1", "-J", "bytes_in,bytes_out"],
                timeout=4,
                stderr=subprocess.DEVNULL,
            ).decode("utf-8", errors="ignore")
        except Exception as exc:
            log.debug("nettop failed (per-process network usage unavailable): %s", exc)
            return {}

        lines = [ln for ln in raw.strip().splitlines() if ln.strip()]
        if len(lines) < 2:
            return {}
        header = [h.strip() for h in lines[0].split(",")]
        try:
            idx_in = header.index("bytes_in")
            idx_out = header.index("bytes_out")
        except ValueError:
            return {}

        for line in lines[1:]:
            parts = line.split(",")
            if len(parts) <= max(idx_in, idx_out):
                continue
            m = re.search(r"\.(\d+)$", parts[0].strip())
            if not m:
                continue
            pid = int(m.group(1))
            try:
                b_in, b_out = int(parts[idx_in]), int(parts[idx_out])
            except ValueError:
                continue
            if pid in out:
                out[pid] = (out[pid][0] + b_in, out[pid][1] + b_out)
            else:
                out[pid] = (b_in, b_out)
        return out


__all__ = [n for n in list(globals()) if not n.startswith("__")]
