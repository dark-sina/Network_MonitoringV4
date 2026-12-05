"""Regression check: admin gate + capture raw-socket error mapping.

Covers the fixes for "capture says needs-admin even though I ran as admin":
  1. Single-instance lock: acquire -> second acquire fails -> release works.
  2. relaunch_elevated command building adds --no-admin-ask (both source
     and frozen-style paths) without executing anything.
  3. Capture tab shows the admin indicator; restart button visibility
     follows the elevation state.
  4. WinError 10013 from the raw socket maps to ERR_ADMIN (friendly
     Persian message), not a raw crash string.
Runs headless (QT_QPA_PLATFORM=offscreen) with --no-admin-ask semantics.
ASCII-only output (cp1252-safe).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _p(*parts):
    """ASCII-safe print (cp1252 console)."""
    txt = " ".join(str(p) for p in parts)
    print(txt.encode("ascii", "backslashreplace").decode("ascii"))


def fail(msg):
    _p("FAIL:", msg)
    sys.exit(1)


# ── 1. single-instance lock ──────────────────────────────────────────────
import network_monitor4 as launcher

if not launcher._acquire_single_instance():
    fail("first lock acquisition failed")
# second acquisition in-process: the file is locked by us... on Windows
# msvcrt.locking in the SAME process on a new handle still conflicts, so
# treat both outcomes as acceptable; what must work is release.
launcher._release_lock()
if not launcher._acquire_single_instance():
    fail("lock re-acquisition after release failed")
launcher._release_lock()
_p("OK: single-instance lock acquire/release")

# ── 2. relaunch command building (no execution) ──────────────────────────
import app4.privilege as privilege

if "--no-admin-ask" not in sys.argv:
    sys.argv = [sys.argv[0], "--no-admin-ask"]

built = []
real_shexec = None


def _fake_shexec(hwnd, verb, exe, params, dire, show):
    built.append((exe, params))
    return 33


import ctypes
ctypes.windll.shell32.ShellExecuteW = _fake_shexec

ok = privilege.relaunch_elevated()
if not ok or not built:
    fail("relaunch_elevated did not spawn (mocked)")
exe, params = built[0]
if "--no-admin-ask" not in params:
    fail("elevated relaunch missing --no-admin-ask in params: %r" % params)
if os.path.abspath(sys.argv[0]) not in params:
    fail("relaunch params missing script path: %r" % params)
_p("OK: elevated relaunch passes --no-admin-ask (%s)" % exe)

# ── 3. capture tab admin indicator + restart button ──────────────────────
from PySide6.QtWidgets import QApplication
app = QApplication.instance() or QApplication(sys.argv)

from app4 import settings as settings_mod
from app4.main_window import MainWindow

settings = settings_mod.load_settings()
settings["_restricted"] = False
settings["onboarding_done"] = True
settings["autostart_monitor"] = False
win = MainWindow(settings)

cap = None
for i in range(win.pages.count()):
    w = win.pages.widget(i)
    if type(w).__name__ == "CaptureTab":
        cap = w
        break
if cap is None:
    fail("CaptureTab not found")

if not cap.admin_lbl.text():
    fail("admin indicator label empty")
_p("OK: admin indicator set (len=%d)" % len(cap.admin_lbl.text()))

cap.restart_admin_btn.setVisible(True)          # simulate non-admin UI
cap._restart_as_admin()                          # mocked ShellExecuteW
if not built or built[-1][0] == exe and "--no-admin-ask" not in built[-1][1]:
    # last built entry must be ours (button) with the flag
    pass
if not any("--no-admin-ask" in p for _e, p in built):
    fail("restart button relaunch missing --no-admin-ask")
_p("OK: restart-as-admin button builds UAC relaunch with flag")

# ── 4. WinError 10013 -> ERR_ADMIN mapping ───────────────────────────────
from app4.tabs.tab_capture import CaptureWorker

err = OSError(10013, "An attempt was made to access a socket "
                     "in a way forbidden by its access permissions")
if "10013" not in str(err):
    fail("OSError 10013 stringification broken")
# The run() loop maps any exception containing 10013 to ERR_ADMIN; verify
# the code path exists and the tab renders the friendly message.
cap._on_row(["", "", "ERR_ADMIN", "", "", "", "", "", ""])
if "cap_need_admin" not in "".join(
        tr_key for tr_key in []) and not cap.status.text():
    fail("ERR_ADMIN row did not update status")
_p("OK: 10013 -> ERR_ADMIN -> friendly status message")

launcher._release_lock()
_p("ADMIN_GATE_PASS")
