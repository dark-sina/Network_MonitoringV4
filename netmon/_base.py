"""
netmon._base
────────────
Foundational imports and globals shared by every other module in the
package: standard-library imports, third-party imports (customtkinter,
matplotlib, psutil), logging setup, platform detection, the single
instance lock, atomic JSON writes and the process-info namedtuple.

Every other netmon module starts with ``from netmon._base import *``.
"""

import csv
import datetime
import heapq
import ipaddress
import json
import locale
import logging
import os
import platform
import queue
import re
import shutil
import socket
import sqlite3
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from collections import defaultdict, deque, namedtuple
import concurrent.futures
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from logging.handlers import RotatingFileHandler
from tkinter import Canvas, Menu, messagebox, ttk

import customtkinter as ctk
import matplotlib
import psutil

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import ticker
from matplotlib.figure import Figure
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

# Keep the displayed version in one place so the window, tray icon and help
# page cannot drift apart between releases.
APP_VERSION = "4.0.3"

# --- Process Info Helper ---
ProcessInfo = namedtuple(
    "ProcessInfo",
    ["pid", "name", "cpu", "ram", "conns", "remotes", "exe", "net_percent"],
)

# --- Change to the app's base directory ---
# This ensures that relative paths for logs, etc., work correctly,
# especially when run as admin, which can change the CWD to C:\Windows\system32.
# When packaged (PyInstaller), __file__ lives inside the private bundle dir, so
# runtime files (settings, logs, db) are kept next to the executable instead.
if getattr(sys, "frozen", False):
    _BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    _BASE_DIR = os.path.dirname(os.path.abspath(__file__))
try:
    os.chdir(_BASE_DIR)
except Exception:
    pass  # Fallback if __file__ is not available (e.g. in some frozen environments)

# The source tree keeps the icon beside ``network_monitor.py`` while a
# packaged build keeps it beside the executable.  Resolve both layouts once
# so the window and the system tray always use the same artwork.
APP_ICON_PATH = os.path.join(_BASE_DIR, "app_icon.ico")
if not os.path.exists(APP_ICON_PATH):
    APP_ICON_PATH = os.path.join(os.path.dirname(_BASE_DIR), "app_icon.ico")
# ─── Logging ──────────────────────────────────────────────────────────────
# The file handler records EVERYTHING, including the DEBUG probes the
# exception handlers all over the code base rely on — with the log level at
# WARNING those probes never reached any handler, so every swallowed failure
# left no trace at all. The console handler stays at WARNING (or DEBUG when
# NETMON_DEBUG is set in the environment) so the terminal remains readable.
_log_file = RotatingFileHandler(
    "netmon.log", maxBytes=5_000_000, backupCount=3, encoding="utf-8"
)
_log_file.setLevel(logging.DEBUG)
_log_console = logging.StreamHandler()
_log_console.setLevel(logging.DEBUG if os.environ.get("NETMON_DEBUG") else logging.WARNING)
# Log messages contain emoji and Persian text; a legacy console code page
# (e.g. cp1252) cannot encode them, which made the handler itself raise
# UnicodeEncodeError and print a noisy "--- Logging error ---" traceback.
# Escape what the console can't render instead of failing on it.
try:
    _log_console.stream.reconfigure(errors="backslashreplace")
except Exception:
    pass
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[_log_file, _log_console],
)
# The netmon logger always lets DEBUG through; each handler decides whether it
# is worth writing down (see above). Ancestor handler levels are what matter
# here, so this is unaffected by the root level.
log = logging.getLogger("netmon")
log.setLevel(logging.DEBUG)

# ─── Platform detection ───────────────────────────────────────────────────
_SYS = platform.system().lower()
IS_WINDOWS = _SYS == "windows"
IS_LINUX = _SYS == "linux"
IS_MACOS = _SYS == "darwin"

# ─── DPI awareness (Windows) — keeps the UI crisp on high-DPI displays ────
if IS_WINDOWS:
    try:
        import ctypes as _ctypes

        try:
            _ctypes.windll.shcore.SetProcessDpiAwareness(1)  # system DPI aware
        except Exception:
            _ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# ─── Global handler for uncaught thread exceptions ────────────────────────
# Background workers (ping, scans, QoS, automation, ...) must never die
# silently: any uncaught exception now lands in netmon.log with a traceback.
def _thread_excepthook(args):
    log.error(
        "Unhandled exception in thread %r: %s: %s",
        getattr(args.thread, "name", "?"),
        getattr(args.exc_type, "__name__", "?"),
        args.exc_value,
    )
    if args.exc_traceback:
        log.error("Unhandled exception traceback:\n" + "".join(traceback.format_tb(args.exc_traceback)))


threading.excepthook = _thread_excepthook

# ─── Optional system tray support (pystray + Pillow) ──────────────────────
try:
    import pystray  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore

    _TRAY_AVAILABLE = True
except Exception:
    _TRAY_AVAILABLE = False


# ─── Atomic JSON writes ───────────────────────────────────────────────────
def _atomic_write_json(path: str, data) -> None:
    """Write JSON atomically (tmp file + os.replace). A crash or power loss
    mid-write can never corrupt the user's saved data."""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


# ─── Single-instance lock ─────────────────────────────────────────────────
# Module-level so the fd stays open for the process lifetime (POSIX flock).
_lock_fd = None
_lock_handle = None

def _acquire_single_instance_lock() -> bool:
    """Returns True if this process may run (no other instance holds the lock)."""
    global _lock_fd, _lock_handle
    if IS_WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            _kernel32.CreateMutexW.restype = wintypes.HANDLE
            handle = _kernel32.CreateMutexW(None, False, "Local\\NetMonV2_SingleInstance")
            if not handle:
                return True  # couldn't create it — don't block the user
            _lock_handle = handle
            return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
        except Exception:
            return True
    try:
        import fcntl

        lock_path = os.path.join(tempfile.gettempdir(), "netmon_v2.lock")
        _lock_fd = open(lock_path, "w", encoding="utf-8")
        fcntl.flock(_lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _lock_fd.write(str(os.getpid()))
        _lock_fd.flush()
        return True
    except OSError:
        return False
    except Exception:
        return True


def _release_single_instance_lock() -> None:
    """Give the lock up early, so an already-started replacement instance
    (the elevated relaunch from the I/O panel) is not told to quit."""
    global _lock_fd, _lock_handle
    if IS_WINDOWS:
        try:
            if _lock_handle:
                import ctypes

                ctypes.WinDLL("kernel32").CloseHandle(_lock_handle)
        except Exception as exc:
            log.debug("could not release the instance lock: %s", exc)
        _lock_handle = None
        return
    try:
        if _lock_fd is not None:
            _lock_fd.close()
    except Exception as exc:
        log.debug("could not release the instance lock: %s", exc)
    _lock_fd = None


CREATION_FLAGS = 0
if IS_WINDOWS:
    try:
        from subprocess import CREATE_NO_WINDOW

        CREATION_FLAGS = CREATE_NO_WINDOW
    except ImportError:
        pass

    try:
        import ctypes

        _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        _user32 = ctypes.WinDLL("user32", use_last_error=True)
        # Explicit prototypes: a HANDLE is pointer-sized, but ctypes defaults to
        # a 32-bit return/argument, so on 64-bit Windows the handle the callers
        # below receive (and hand to CloseHandle / other APIs) is truncated.
        _kernel32.OpenProcess.restype = wintypes.HANDLE
        _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        _kernel32.CloseHandle.restype = wintypes.BOOL
        _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        _SW_HIDE = 0

        def hide_console_window() -> None:
            hwnd = _kernel32.GetConsoleWindow()
            if hwnd:
                _user32.ShowWindow(hwnd, _SW_HIDE)

    except Exception:

        def hide_console_window() -> None:
            pass

else:

    def hide_console_window() -> None:
        pass


__all__ = [n for n in list(globals()) if not n.startswith("__")]
