"""app4.game_watcher — automatic Game Mode.

A QThread that polls every 5 s for known game executables (v3's
KNOWN_GAME_PROCESSES list). When a new game starts it raises its CPU
priority (and optionally trims RAM / switches the power plan), emits a
signal for the UI and can push a notification through the configured
channels.
"""
import time

import psutil
from PySide6.QtCore import QThread, Signal


class GameWatcher(QThread):
    game_started = Signal(str, str, int)   # name, exe, pid
    boosted = Signal(str, bool, str)       # name, ok, detail

    def __init__(self, auto_boost: bool = True, notify: bool = True,
                 channels: list | None = None, parent=None):
        super().__init__(parent)
        self.auto_boost = auto_boost
        self.notify = notify
        self.channels = channels or []
        self._stop = False
        self._seen: set[int] = set()

    def stop(self):
        self._stop = True

    def set_channels(self, channels: list):
        self.channels = list(channels or [])

    def run(self):
        try:
            from netmon.data_tables import KNOWN_GAME_PROCESSES
        except Exception:
            KNOWN_GAME_PROCESSES = {}
        # seed with current processes so already-running games are not announced
        for p in psutil.process_iter(["pid"]):
            try:
                self._seen.add(p.info["pid"])
            except Exception:
                continue
        while not self._stop:
            try:
                for p in psutil.process_iter(["name", "exe", "pid"]):
                    pid = p.info.get("pid")
                    if pid in self._seen:
                        continue
                    self._seen.add(pid)
                    name = (p.info.get("name") or "").lower()
                    key = next((k for k in KNOWN_GAME_PROCESSES
                                if name == k or name.endswith("\\" + k)), None)
                    if not key:
                        continue
                    display = KNOWN_GAME_PROCESSES[key]
                    exe = p.info.get("exe") or name
                    self.game_started.emit(display, exe, pid)
                    if self.auto_boost:
                        ok, detail = self._boost(pid)
                        self.boosted.emit(display, ok, detail)
                        if self.notify and self.channels:
                            from app4 import notifier
                            icon = "🎮"
                            text = (f"{icon} <b>Game Mode</b>\n"
                                    f"{display} started"
                                    + (f"\n⚡ priority boosted" if ok else ""))
                            for _n, _ok, _d in notifier.send_all(self.channels, text):
                                pass
            except Exception:
                pass
            # small-step sleep (5 s total)
            end = time.time() + 5
            while not self._stop and time.time() < end:
                time.sleep(0.2)

    @staticmethod
    def _boost(pid: int) -> tuple[bool, str]:
        try:
            from netmon.win_boost import win_enable_increase_priority_privilege
            try:
                win_enable_increase_priority_privilege()
            except Exception:
                pass
            hi = getattr(psutil, "HIGH_PRIORITY_CLASS", 128)
            psutil.Process(pid).nice(hi)
            return True, "CPU High"
        except Exception as exc:
            return False, str(exc)
