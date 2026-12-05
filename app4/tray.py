"""app4.tray — system tray support for the Qt app (pystray + Pillow).

Same behavior as v3: starts hidden-menu icon, Show/Hide on double-click,
Pause/Resume of the monitor engine, a Test Channels action and Quit.
Runs pystray in its own thread; UI actions are marshalled to the Qt main
thread via a QTimer signal.
"""
import os
import threading

from PySide6.QtCore import QObject, Signal


class TrayBridge(QObject):
    """Carries tray callbacks from the pystray thread to the Qt thread."""
    toggle = Signal()
    pause = Signal()
    test_channels = Signal()
    quit = Signal()


def init_tray(main_window) -> bool:
    """Create the tray icon; returns True on success."""
    try:
        import pystray
        from PIL import Image
    except Exception:
        return False

    bridge = TrayBridge()

    def image():
        try:
            icon = Image.open(_icon_path()).convert("RGBA")
            icon.thumbnail((56, 56), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (64, 64), "#0C1117")
            canvas.alpha_composite(icon, ((64 - icon.width) // 2,
                                          (64 - icon.height) // 2))
            return canvas
        except Exception:
            img = Image.new("RGB", (64, 64), "#0C1117")
            from PIL import ImageDraw
            d = ImageDraw.Draw(img)
            d.ellipse((12, 12, 52, 52), outline="#0891B2", width=4)
            d.line((32, 12, 32, 52), fill="#0891B2", width=3)
            d.line((12, 32, 52, 32), fill="#0891B2", width=3)
            return img

    menu = (
        pystray.MenuItem("Show / Hide", lambda *_: bridge.toggle.emit(),
                         default=True),
        pystray.MenuItem("Pause / Resume", lambda *_: bridge.pause.emit()),
        pystray.MenuItem("Test channels", lambda *_: bridge.test_channels.emit()),
        pystray.MenuItem("Quit", lambda *_: bridge.quit.emit()),
    )
    icon = pystray.Icon("netmon_v4", image(),
                        f"Network Monitor v{__import__('app4', fromlist=['__version__']).__version__}",
                        menu)

    def run():
        try:
            icon.run()
        except Exception:
            pass

    threading.Thread(target=run, daemon=True).start()
    main_window._tray_icon = icon
    main_window._tray_bridge = bridge
    return True


def _icon_path() -> str:
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(root, "app_icon.ico")
