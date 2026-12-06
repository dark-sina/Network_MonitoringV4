# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for Network Monitor v4.

Build (from the project root, inside the venv):

    .venv\\Scripts\\pyinstaller.exe --noconfirm network_monitor4.spec

Produces ``dist/NetworkMonitor4/NetworkMonitor4.exe`` (one-folder on purpose:
startup is much faster than one-file, and per-user settings/history already
live next to the exe or in %APPDATA%).

Assets that MUST ship, because the code opens them by path at runtime:
  * app_icon.ico                     — window/tray icon
  * app4/webpanel.html               — the phone web panel
  * app4/map/maplibre/maplibre-gl.*  — the offline GeoIP map (mapdata.py)
They are loaded relative to ``app4/__file__`` which, when frozen, resolves to
``<_MEIPASS>/app4`` — hence the destination folders below.
"""

import os

block_cipher = None

ROOT = os.path.abspath(os.getcwd())

datas = [
    (os.path.join(ROOT, "app_icon.ico"), "."),
    (os.path.join(ROOT, "app4", "webpanel.html"), os.path.join("app4")),
    (os.path.join(ROOT, "app4", "map"), os.path.join("app4", "map")),
]

hiddenimports = [
    # Qt modules imported lazily so the app still starts if a module is absent
    "PySide6.QtNetwork",
    # tray backends are selected at runtime
    "pystray._win32",
    "PIL.ImageDraw",
    "PIL.ImageFont",
    # imported inside functions / threads
    "netmon.icmp",
    "netmon.history_db",
    "netmon.win_boost",
    "netmon.net_info",
    "netmon.data_tables",
    "netmon.updater",
    "netmon.admin",
    "netmon.firewall",
    "netmon.tabs.security_audit",
]

a = Analysis(
    ["network_monitor4.py"],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # dev-only tooling that must not bloat the build
        "pytest", "IPython", "notebook", "tkinter.test",
        # the GeoIP map is QPainter + raster tiles: WebEngine is ~195 MB of
        # DLLs that nothing imports any more.
        "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
        "PySide6.QtWebEngineQuick", "PySide6.QtWebEngineQuickDelegatesQml",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NetworkMonitor4",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,          # GUI app: no console window
    disable_windowed_traceback=False,
    icon=os.path.join(ROOT, "app_icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NetworkMonitor4",
)
