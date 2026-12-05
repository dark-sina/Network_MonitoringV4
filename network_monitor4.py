"""network_monitor4.py — V4 launcher.

Runs the new PySide6 GUI (app4). On start the user picks the launch mode
(Qt Yes/No): Yes → relaunch elevated (UAC) with every feature enabled;
No → restricted mode, admin-only pages are hidden.

A machine-wide single-instance lock guarantees the window you see is the
instance you launched: a stale non-elevated copy (e.g. hiding in the
tray) can no longer be mistaken for the freshly elevated one.
"""

import atexit
import os
import sys

# Automated tests / the elevated relaunch itself skip prompt + lock.
_SKIP_LOCK = "--no-admin-ask" in sys.argv or os.environ.get("NADMIN") == "1"

_LOCK_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "netmon_v4.lock")
_lock_fh = None


def _acquire_single_instance(wait_secs: float = 3.0) -> bool:
    """True if THIS process now holds the machine-wide v4 lock.

    When an elevated relaunch races the exiting non-elevated instance we
    politely wait up to ``wait_secs`` for the lock to be released before
    reporting "already running".
    """
    global _lock_fh
    if _SKIP_LOCK:
        return True
    import time

    deadline = time.time() + wait_secs
    while True:
        try:
            fh = open(_LOCK_PATH, "a+")
            locked = _try_lock(fh)
            if locked:
                _lock_fh = fh
                fh.seek(0)
                fh.truncate()
                fh.write(str(os.getpid()))
                fh.flush()
                atexit.register(_release_lock)
                return True
            fh.close()
        except Exception:
            return True              # never block the app on lock issues
        if time.time() >= deadline:
            return False
        time.sleep(0.25)


def _try_lock(fh):
    try:
        if sys.platform == "win32":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False
    except Exception:
        return True                  # exotic platform → don't block


def _release_lock():
    global _lock_fh
    try:
        if _lock_fh is not None:
            if sys.platform == "win32":
                import msvcrt
                _lock_fh.seek(0)
                msvcrt.locking(_lock_fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(_lock_fh.fileno(), fcntl.LOCK_UN)
            _lock_fh.close()
            _lock_fh = None
        os.remove(_LOCK_PATH)
    except Exception:
        pass


def main() -> int:
    from app4 import settings as settings_mod
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox

    from app4.strings import tr

    app = QApplication(sys.argv)
    app.setApplicationName("NetworkMonitor4")
    # English UI reads left-to-right; Persian stays RTL.
    _lang = settings_mod.load_settings().get("language", "fa")
    app.setLayoutDirection(Qt.RightToLeft if _lang == "fa"
                           else Qt.LeftToRight)

    icon_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "app_icon.ico")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    settings = settings_mod.load_settings()
    os.environ.setdefault("APP_LANG", settings.get("language", "fa"))
    lang = settings.get("language", "fa")

    # ── single instance: an elevated relaunch waits for the old copy ────
    if not _acquire_single_instance():
        QMessageBox.information(None, app.applicationName(),
                                tr(lang, "admin_already_running"))
        return 0

    # ── admin gate (Qt Yes/No before the window exists) ─────────────────
    from app4 import privilege
    if (not privilege.is_admin()
            and "--no-admin-ask" not in sys.argv
            and os.environ.get("NADMIN") != "1"):
        if privilege.ask_launch_mode(None):
            if privilege.relaunch_elevated():
                return 0                  # elevated instance started; exit
            # UAC declined or failed → say so, stay in restricted mode
            QMessageBox.warning(None, app.applicationName(),
                                tr(lang, "admin_elevate_failed"))

    settings["_restricted"] = not privilege.is_admin()

    from app4.main_window import MainWindow
    win = MainWindow(settings)
    win.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
