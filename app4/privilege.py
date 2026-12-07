"""app4.privilege — admin-mode gate for the V4 app.

Behaviour (user request): at startup ask — with a Qt Yes/No dialog —
whether to run as administrator.

* **Yes**  → the app relaunches itself with the UAC ``runas`` verb and the
  non-elevated instance exits. The elevated instance shows ALL options
  (packet capture, firewall rules, DNS changes, process actions...).
* **No**   → the app runs in *restricted mode*: pages/actions that need
  admin are hidden (nav buttons removed) and the remaining pages show a
  small notice where an admin-only action would have been.

Public API:
    is_admin() -> bool
    relaunch_elevated() -> bool     # True = elevated process started
    ask_launch_mode(parent) -> bool # True = user chose "Yes" (admin)
    ADMIN_ONLY_KEYS                 # NAV_KEYS hidden in restricted mode
    restricted_banner_text(lang)    # short Persian/English banner
"""
from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtWidgets import QMessageBox

# NAV_KEYS entries that are useless without admin. Everything else works
# with normal user rights (monitoring, ping, net usage, wifi, geoip...).
ADMIN_ONLY_KEYS = ("nav_capture", "nav_firewall", "nav_dnsset", "nav_security")

_is_admin: bool | None = None          # cached per process


def is_admin() -> bool:
    """Single source of truth: is THIS process elevated?"""
    global _is_admin
    if _is_admin is None:
        try:
            if sys.platform == "win32":
                _is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
            else:
                _is_admin = os.getuid() == 0
        except Exception:
            _is_admin = False
    return _is_admin


def ask_launch_mode(parent=None) -> bool:
    """Qt Yes/No dialog. True → user wants admin mode."""
    from app4.strings import tr as _tr
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Question)
    msg.setWindowTitle("Network Monitor v4")
    lang = os.environ.get("APP_LANG", "fa")
    msg.setText(_tr(lang, "admin_ask"))
    yes = msg.addButton(QMessageBox.Yes)
    msg.addButton(QMessageBox.No)
    msg.setDefaultButton(yes)
    return msg.exec() == QMessageBox.Yes


def relaunch_elevated() -> bool:
    """Restart this app with UAC elevation; exits the current process.

    Returns True if the elevated process was spawned (current process
    should exit), False on any failure (caller continues non-elevated).

    The elevated instance is spawned with ``--no-admin-ask`` so it skips
    the launch prompt (the launcher's single-instance lock grace wait
    covers the shutdown overlap of this non-elevated instance).
    """
    if sys.platform != "win32":
        return False
    script = os.path.abspath(sys.argv[0])
    try:
        if script.lower().endswith(".py"):
            # running from source: elevate python.exe with the script arg
            args = [script] + list(sys.argv[1:])
            if "--no-admin-ask" not in args:
                args.append("--no-admin-ask")
            params = " ".join(f'"{a}"' for a in args)
            exe = sys.executable
        else:
            argv = [a for a in sys.argv[1:] if a != "--no-admin-ask"]
            params = " ".join(f'"{a}"' for a in argv) + " --no-admin-ask"
            exe = script
        ret = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", exe, params.strip(), None, 1)   # SW_SHOWNORMAL
        return ret > 32
    except Exception:
        return False


def restricted_banner_text(lang: str) -> str:
    from app4.strings import tr as _tr
    return _tr(lang, "admin_restricted_banner")


def admin_badge_text(lang: str) -> str:
    from app4.strings import tr as _tr
    return _tr(lang, "admin_mode_badge")
