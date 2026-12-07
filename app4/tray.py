"""app4.tray — system tray icon for the Qt app (pystray + Pillow).

Runs pystray in its own thread; menu actions are marshalled to the Qt main
thread through TrayBridge signals, because no Qt object may be touched from
the pystray thread.

Why the image is built the way it is
────────────────────────────────────
pystray hands whatever PIL image it receives to Windows as a single-image
.ICO, and Windows then scales it to the notification-area size (16 px at
100 % DPI). Three things went wrong with the old code:

* ``Image.open(icon.ico)`` returns the **256 px** frame, so Windows had to
  throw away 15/16 of the artwork to reach 16 px — the icon turned to mush;
* every frame was thumbnailed to 56 px and pasted onto an **opaque** dark
  64 px square, so the tray showed a dark blob instead of the app icon, and
  it looked broken on a light taskbar;
* the .ico ships 16/24/32 px frames that already are pixel-correct for this
  size — they were never used.

We now pick the frame closest to the tray size and keep its alpha.
"""
import os
import threading

from PySide6.QtCore import QObject, Signal

from app4.strings import tr

ICON_NAME = "netmon_v4"
# 16 px at 100 % DPI, 32 px at 200 %: pick the closest frame the .ico has.
TRAY_PX = 32


class TrayBridge(QObject):
    """Carries tray callbacks from the pystray thread to the Qt thread."""
    toggle = Signal()
    pause = Signal()
    test_channels = Signal()
    quit = Signal()


def init_tray(main_window, lang: str = "fa") -> bool:
    """Create the tray icon; returns True on success."""
    try:
        import pystray
    except Exception:
        return False

    bridge = TrayBridge()

    def t(key: str) -> str:
        return tr(lang, key)

    menu = (
        pystray.MenuItem(t("tray_show_hide"),
                         lambda *_: bridge.toggle.emit(), default=True),
        pystray.MenuItem(t("tray_pause_resume"),
                         lambda *_: bridge.pause.emit()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(t("tray_test"),
                         lambda *_: bridge.test_channels.emit()),
        pystray.MenuItem(t("tray_quit"),
                         lambda *_: bridge.quit.emit()),
    )
    from app4 import __version__ as _ver
    icon = pystray.Icon(ICON_NAME, _icon_image(),
                        f"{t('app_title')} v{_ver}", menu)

    def run():
        try:
            icon.run()
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()
    main_window._tray_icon = icon
    main_window._tray_bridge = bridge
    return True


def _icon_image():
    """The app icon as a PIL image sized for the notification area."""
    from PIL import Image

    try:
        im = Image.open(_icon_path())
    except Exception:
        return _fallback_image()

    try:
        sizes = list(im.info.get("sizes") or [im.size])
        best = min(sizes, key=lambda s: (abs(s[0] - TRAY_PX), -s[0]))
        if best != im.size:
            im.size = best          # ICO plugin: select that native frame
            im.load()
        return im.convert("RGBA")
    except Exception:
        return _fallback_image()


def _fallback_image():
    """Drawn stand-in used only when app_icon.ico cannot be read."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (TRAY_PX, TRAY_PX), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, TRAY_PX - 3, TRAY_PX - 3), outline="#0891B2", width=3)
    d.line((TRAY_PX // 2, 2, TRAY_PX // 2, TRAY_PX - 3), fill="#0891B2", width=2)
    d.line((2, TRAY_PX // 2, TRAY_PX - 3, TRAY_PX // 2), fill="#0891B2", width=2)
    return img


def _icon_path() -> str:
    # Frozen: app4/tray.py lives in _internal/app4, the icon in _internal
    # (the spec ships it at "."); source: both are in the project root.
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "app_icon.ico")
