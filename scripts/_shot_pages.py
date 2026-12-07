"""scripts/_shot_pages.py — render every page to PNG without showing a window.

Uses Qt's own offscreen platform and QWidget.grab(), so it captures exactly
what the app paints (QSS, RTL layout, fonts) while never touching the desktop.

    .venv/Scripts/python.exe scripts/_shot_pages.py [outdir] [restricted]

Pages are written as NN_<navkey>.png. QtWebEngine (the GeoIP map) needs a GPU
process and is skipped by default; pass "web" as a third argument to try it.
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402


def main() -> int:
    outdir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(".backup", "shots")
    restricted = len(sys.argv) > 2 and sys.argv[2] == "restricted"
    skip_web = "web" not in sys.argv[3:]
    lang = "en" if "en" in sys.argv[3:] else None
    # Resolve BEFORE importing app4: netmon._base chdir()s to its own folder
    # on import, which silently sends relative paths somewhere else.
    outdir = os.path.abspath(outdir)
    os.makedirs(outdir, exist_ok=True)

    app = QApplication([])
    from app4 import settings as settings_mod
    settings_mod.save_settings = lambda *a, **k: None   # never touch real settings
    from app4.main_window import MainWindow

    st = settings_mod.load_settings()
    st["_restricted"] = restricted
    if lang:
        st["language"] = lang        # render only; never saved back
    win = MainWindow(st)
    win.resize(1280, 860)
    win.show()
    app.processEvents()
    time.sleep(0.6)
    app.processEvents()

    saved = []
    for i, key in enumerate(win.NAV_KEYS):
        if skip_web and key == "nav_geoip":
            continue
        win._nav(i)
        for _ in range(3):
            app.processEvents()
            time.sleep(0.12)
        path = os.path.join(outdir, f"{i:02d}_{key}.png")
        if win.grab().save(path):
            saved.append(path)

    print(f"{len(saved)} pages -> {os.path.abspath(outdir)}")
    for p in saved:
        print("  ", os.path.basename(p))
    win.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
