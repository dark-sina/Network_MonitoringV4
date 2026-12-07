"""app4.tabs._ping_worker — QThread that pings one host on an interval."""
import time

from PySide6.QtCore import QThread, Signal


class PingWorker(QThread):
    """Pings ``host`` every ~1s, emitting (host, ms_or_None, error)."""
    sample = Signal(str, object, str)

    def __init__(self, host: str, interval: float = 1.0, parent=None):
        super().__init__(parent)
        self.host = host
        self.interval = interval
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            from netmon.icmp import precise_ping
        except Exception as exc:  # legacy engine unavailable
            self.sample.emit(self.host, None, f"engine: {exc}")
            return
        while not self._stop:
            t0 = time.time()
            try:
                ms = precise_ping(self.host, timeout=1.0)
                err = "" if ms is not None else "timeout"
            except Exception as exc:
                ms, err = None, str(exc)
            self.sample.emit(self.host, ms, err)
            # small-step sleep so stop() is quick
            while not self._stop and time.time() - t0 < self.interval:
                time.sleep(0.05)
