"""
netmon.history_db
────────────────────
SQLite-backed rolling history store (bandwidth, ping, connections) used
by the History & Reports tab.
"""
from netmon._base import *

class HistoryDB:
    """SQLite-backed history store (pure stdlib). Bandwidth + ping samples
    survive restarts so trends can be charted. Data is pruned to 30 days.
    Each operation uses its own short-lived connection, which makes it safe
    to call from background threads."""

    HISTORY_DAYS = 30

    def __init__(self, path: str = "netmon_history.db"):
        self.path = path
        self._init_db()

    def _connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def _run(self, sql: str, params: tuple = ()) -> None:
        # sqlite3's "with conn:" commits but leaks the handle, and closing()
        # alone rolls back silently — so commit explicitly, then close.
        try:
            with closing(self._connect()) as con:
                con.execute(sql, params)
                con.commit()
        except Exception as exc:
            log.debug("history db write failed: %s", exc)

    def _fetchall(self, sql: str, params: tuple = ()) -> list:
        try:
            with closing(self._connect()) as con:
                return list(con.execute(sql, params).fetchall())
        except Exception as exc:
            log.debug("history db query failed: %s", exc)
            return []

    def _init_db(self):
        cutoff = int(time.time()) - self.HISTORY_DAYS * 86400
        cutoff_day = datetime.date.today() - datetime.timedelta(days=self.HISTORY_DAYS)
        self._run(
            "CREATE TABLE IF NOT EXISTS bandwidth ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "ts REAL, dl REAL, ul REAL)"
        )
        self._run(
            "CREATE TABLE IF NOT EXISTS ping ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "ts INTEGER, host TEXT, ms REAL)"
        )
        self._run("CREATE INDEX IF NOT EXISTS idx_ping_host ON ping(host, ts)")
        # Hosts/IPs the user connected to, aggregated per day.
        self._run(
            "CREATE TABLE IF NOT EXISTS conns ("
            "day TEXT, ip TEXT, port INTEGER, proc TEXT, "
            "first_ts REAL, last_ts REAL, count INTEGER, "
            "PRIMARY KEY (day, ip, port, proc))"
        )
        self._run("CREATE INDEX IF NOT EXISTS idx_conns_last ON conns(last_ts)")
        self._run("DELETE FROM bandwidth WHERE ts < ?", (cutoff,))
        self._run("DELETE FROM ping WHERE ts < ?", (cutoff,))
        self._run("DELETE FROM conns WHERE day < ?", (cutoff_day.isoformat(),))

    def record_bandwidth(self, dl: float, ul: float) -> None:
        self._run(
            "INSERT INTO bandwidth(ts, dl, ul) VALUES(?,?,?)",
            (time.time(), round(dl, 3), round(ul, 3)),
        )

    def record_ping(self, host: str, ms: float | None) -> None:
        self._run(
            "INSERT INTO ping(ts, host, ms) VALUES(?,?,?)",
            (int(time.time()), host, ms if ms is not None else -1.0),
        )

    @staticmethod
    def _is_private_ip(ip: str) -> bool:
        """True for loopback / link-local / multicast / private LAN ranges.
        These are filtered out of the connected-hosts history so the list
        shows real internet hosts instead of DNS/router chatter."""
        low = (ip or "").lower()
        if low.startswith(("127.", "10.", "192.168.", "169.254.", "0.", "::1", "fe80:", "ff")):
            return True
        if low.startswith("172."):
            try:
                return 16 <= int(low.split(".")[1]) <= 31
            except (ValueError, IndexError):
                return False
        return False

    def record_connections(self, conns: list[tuple]) -> None:
        """Aggregate established remote endpoints into the per-day conns table.

        `conns` is an iterable of (remote_ip, remote_port, process_name).
        Private/loopback addresses are skipped. Safe to call from worker
        threads (short-lived connection, commit-then-close)."""
        day = datetime.date.today().isoformat()
        now = time.time()
        rows: dict[tuple, int] = {}
        for ip, port, proc in conns:
            if not ip or not port:
                continue
            if self._is_private_ip(ip):
                continue
            key = (day, ip, int(port), proc or "?")
            rows[key] = rows.get(key, 0) + 1
        if not rows:
            return
        try:
            with closing(self._connect()) as con:
                con.executemany(
                    "INSERT INTO conns(day, ip, port, proc, first_ts, last_ts, count) "
                    "VALUES(?,?,?,?,?,?,?) "
                    "ON CONFLICT(day, ip, port, proc) DO UPDATE SET "
                    "count = count + excluded.count, last_ts = excluded.last_ts",
                    [(d, ip, port, proc, now, now, cnt) for (d, ip, port, proc), cnt in rows.items()],
                )
                con.commit()
        except Exception as exc:
            log.debug("record_connections failed: %s", exc)

    def conn_history(self, days: int = 7, limit: int = 200) -> list[dict]:
        """Recent connected hosts grouped across days: most recent first."""
        cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
        rows = self._fetchall(
            "SELECT ip, port, proc, MIN(first_ts), MAX(last_ts), "
            "SUM(count), COUNT(DISTINCT day) "
            "FROM conns WHERE day >= ? "
            "GROUP BY ip, port, proc ORDER BY MAX(last_ts) DESC LIMIT ?",
            (cutoff, limit),
        )
        return [
            {
                "ip": ip,
                "port": port,
                "proc": proc,
                "first": datetime.datetime.fromtimestamp(f).strftime("%m-%d %H:%M"),
                "last": datetime.datetime.fromtimestamp(l).strftime("%m-%d %H:%M"),
                "times": int(c),
                "days": int(d),
            }
            for ip, port, proc, f, l, c, d in rows
        ]

    def bandwidth_since(self, seconds: int) -> list[tuple[float, float, float]]:
        return self._fetchall(
            "SELECT ts, dl, ul FROM bandwidth WHERE ts >= ? ORDER BY ts",
            (int(time.time()) - seconds,),
        )

    def ping_stats(self, seconds: int = 86400) -> list[dict]:
        rows = self._fetchall(
            "SELECT host, COUNT(*), "
            "MIN(CASE WHEN ms >= 0 THEN ms END), "
            "AVG(CASE WHEN ms >= 0 THEN ms END), "
            "MAX(CASE WHEN ms >= 0 THEN ms END), "
            "SUM(CASE WHEN ms < 0 THEN 1 ELSE 0 END) "
            "FROM ping WHERE ts >= ? GROUP BY host ORDER BY host",
            (int(time.time()) - seconds,),
        )
        return [
            {
                "host": h,
                "samples": n,
                "min": mn,
                "avg": av,
                "max": mx,
                "lost": int(lost or 0),
            }
            for h, n, mn, av, mx, lost in rows
        ]


__all__ = [n for n in list(globals()) if not n.startswith("__")]
