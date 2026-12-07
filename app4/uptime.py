"""app4.uptime — uptime / outage monitor (request #11).

The dashboard answers "how fast is it right now?"; this answers "was the line
up, and when did it drop?". A background QThread probes every target every
``SAMPLE_SECONDS`` and folds each result into a **per-minute bucket**, so 30
days of history stays a few hundred KB instead of millions of rows.

Targets
    * ``gateway`` — the default gateway of the active adapter
    * ``dns``     — the system DNS server
    * any host the user adds (stored in ``settings["uptime_targets"]``)

Both auto targets are resolved inside the worker thread (``ipconfig`` takes
seconds), so app startup is never blocked by this module.

Public API
    ``UptimeStore``  — buckets, summaries, 24h series, outage windows, purge
    ``UptimeEngine`` — QThread sampler with up/down transition alerts
"""
import contextlib
import os
import sqlite3
import time

from PySide6.QtCore import QThread, Signal

from app4.settings import _user_dir

try:
    from netmon.icmp import precise_ping
except Exception:                       # pragma: no cover - netmon always ships
    def precise_ping(host, timeout=1.0):
        return None

SAMPLE_SECONDS = 5.0
BUCKET_SECONDS = 60
RETENTION_DAYS = 30
DB_NAME = "uptime4.db"
FAIL_THRESHOLD = 2          # consecutive failed samples = an outage
_AUTO_REFRESH_SEC = 1800.0  # re-read gateway/DNS every 30 min


def db_path() -> str:
    return os.path.join(_user_dir(), DB_NAME)


class UptimeStore:
    """Per-minute buckets keyed by (target, minute).

    A bucket keeps ok/fail counts and an RTT sum, which is everything the
    uptime %, the timeline strip and the outage list need.
    """

    def __init__(self, path: str | None = None):
        self.path = path or db_path()
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=5)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except Exception:
            pass
        return conn

    @contextlib.contextmanager
    def _db(self):
        """One short-lived connection per operation; ``with sqlite3.connect``
        commits but never closes, which leaks handles and keeps WAL files
        locked (and broke test teardown on Windows)."""
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init(self):
        try:
            with self._db() as conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS buckets ("
                    " target TEXT NOT NULL, bucket INTEGER NOT NULL,"
                    " ok INTEGER NOT NULL DEFAULT 0,"
                    " fail INTEGER NOT NULL DEFAULT 0,"
                    " rtt_sum REAL NOT NULL DEFAULT 0,"
                    " rtt_n INTEGER NOT NULL DEFAULT 0,"
                    " PRIMARY KEY (target, bucket))")
        except Exception:
            pass

    # ── writes ────────────────────────────────────────────────────────────
    def add(self, target: str, ts: float, ok: bool, rtt: float | None):
        bucket = int(ts // BUCKET_SECONDS) * BUCKET_SECONDS
        with self._db() as conn:
            conn.execute(
                "INSERT INTO buckets(target,bucket,ok,fail,rtt_sum,rtt_n)"
                " VALUES(?,?,?,?,?,?)"
                " ON CONFLICT(target,bucket) DO UPDATE SET"
                " ok=ok+excluded.ok, fail=fail+excluded.fail,"
                " rtt_sum=rtt_sum+excluded.rtt_sum,"
                " rtt_n=rtt_n+excluded.rtt_n",
                (target, bucket, 1 if ok else 0, 0 if ok else 1,
                 rtt or 0.0, 0 if rtt is None else 1))

    def purge(self, now: float | None = None):
        cutoff = int((now or time.time()) - RETENTION_DAYS * 86400)
        with self._db() as conn:
            conn.execute("DELETE FROM buckets WHERE bucket < ?", (cutoff,))

    def clear(self):
        with self._db() as conn:
            conn.execute("DELETE FROM buckets")

    # ── reads ─────────────────────────────────────────────────────────────
    def summary(self, target: str, hours: float = 24.0,
                now: float | None = None) -> dict:
        since = int((now or time.time()) - hours * 3600)
        with self._db() as conn:
            ok, fail, rsum, rn = conn.execute(
                "SELECT COALESCE(SUM(ok),0), COALESCE(SUM(fail),0),"
                " COALESCE(SUM(rtt_sum),0), COALESCE(SUM(rtt_n),0)"
                " FROM buckets WHERE target=? AND bucket>=?",
                (target, since)).fetchone()
        total = ok + fail
        return {"ok": ok, "fail": fail, "samples": total,
                "uptime": (100.0 * ok / total) if total else None,
                "avg_rtt": (rsum / rn) if rn else None}

    def series(self, target: str, hours: float = 24.0,
               now: float | None = None) -> list[dict]:
        since = int((now or time.time()) - hours * 3600)
        with self._db() as conn:
            rows = conn.execute(
                "SELECT bucket, ok, fail FROM buckets"
                " WHERE target=? AND bucket>=? ORDER BY bucket",
                (target, since)).fetchall()
        return [{"bucket": b, "ok": ok, "fail": fail} for b, ok, fail in rows]

    def outages(self, target: str | None = None, hours: float = 24.0,
                now: float | None = None, min_fail: int = FAIL_THRESHOLD
                ) -> list[dict]:
        """Consecutive failed minutes grouped into outage windows."""
        since = int((now or time.time()) - hours * 3600)
        sql = ("SELECT target, bucket, fail FROM buckets"
               " WHERE bucket>=? AND fail>=?")
        args: list = [since, min_fail]
        if target:
            sql += " AND target=?"
            args.append(target)
        sql += " ORDER BY target, bucket"
        with self._db() as conn:
            rows = conn.execute(sql, args).fetchall()

        windows: list[dict] = []
        cur: dict | None = None
        for tgt, bucket, fail in rows:
            if (cur and cur["target"] == tgt
                    and bucket == cur["_end"] + BUCKET_SECONDS):
                cur["_end"] = bucket
                cur["failures"] += fail
                continue
            if cur:
                windows.append(cur)
            cur = {"target": tgt, "_end": bucket, "start": bucket,
                   "failures": fail}
        if cur:
            windows.append(cur)
        for w in windows:
            end = w.pop("_end")
            w["end"] = end + BUCKET_SECONDS
            w["seconds"] = w["end"] - w["start"]
        windows.sort(key=lambda w: w["start"], reverse=True)
        return windows


class UptimeEngine(QThread):
    """Sample every target; emit state each tick and one alert per transition."""

    tick = Signal(dict)         # {target_key: {"ok": bool, "rtt": float|None}}
    alert = Signal(bool, str)   # went_down?, target_key

    def __init__(self, store: UptimeStore, targets: list[str] | None = None,
                 parent=None, interval: float = SAMPLE_SECONDS):
        super().__init__(parent)
        self.store = store
        self.targets = [t for t in (targets or []) if t]
        self.interval = interval
        self._stop = False
        self._fails: dict[str, int] = {}
        self._down: set[str] = set()
        self._auto: dict[str, str] = {}
        self._auto_ts = 0.0
        self._purge_ts = 0.0
        self.last_states: dict[str, dict] = {}

    # ── control ───────────────────────────────────────────────────────────
    def stop(self):
        self._stop = True

    def set_targets(self, targets: list[str]):
        self.targets = [t for t in (targets or []) if t]

    def keys(self) -> list[str]:
        return list(self._probe_list().keys())

    # ── internals ─────────────────────────────────────────────────────────
    def _refresh_auto(self):
        now = time.time()
        if self._auto and now - self._auto_ts < _AUTO_REFRESH_SEC:
            return
        try:
            from netmon.net_info import get_gateway_and_dns
            gw, dns = get_gateway_and_dns()
        except Exception:
            gw = dns = "—"
        auto = {}
        if gw and gw != "—":
            auto["gateway"] = gw
        if dns and dns != "—":
            auto["dns"] = dns
        self._auto = auto
        self._auto_ts = now

    def _probe_list(self) -> dict[str, str]:
        """{display/DB key: address to ping}."""
        out: dict[str, str] = dict(self._auto)
        for t in self.targets:
            out.setdefault(t, t)
        return out

    def run(self):
        self._refresh_auto()
        while not self._stop:
            started = time.monotonic()
            self._refresh_auto()
            states: dict[str, dict] = {}
            for key, host in self._probe_list().items():
                if self._stop:
                    break
                try:
                    rtt = precise_ping(host, timeout=1.0)
                except Exception:
                    rtt = None
                ok = rtt is not None
                try:
                    self.store.add(key, time.time(), ok, rtt)
                except Exception:
                    pass
                states[key] = {"ok": ok, "rtt": rtt}
                if ok:
                    self._fails[key] = 0
                    if key in self._down:
                        self._down.discard(key)
                        self.alert.emit(False, key)
                else:
                    n = self._fails.get(key, 0) + 1
                    self._fails[key] = n
                    if n >= FAIL_THRESHOLD and key not in self._down:
                        self._down.add(key)
                        self.alert.emit(True, key)
            self.last_states = states
            self.tick.emit(states)

            if time.time() - self._purge_ts > 3600:
                self._purge_ts = time.time()
                try:
                    self.store.purge()
                except Exception:
                    pass

            remaining = self.interval - (time.monotonic() - started)
            while remaining > 0 and not self._stop:
                step = min(0.1, remaining)
                self.msleep(int(step * 1000))
                remaining -= step


def targets_from_settings(settings: dict) -> list[str]:
    """User-added hosts only; gateway/DNS are added by the engine itself."""
    return [str(t).strip() for t in settings.get("uptime_targets", [])
            if str(t).strip()]
