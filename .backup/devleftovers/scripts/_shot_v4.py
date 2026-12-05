"""Temporary: take offscreen screenshots of the V4 GUI pages."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4.main_window import MainWindow
import os as _os
OUT_DIR = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
_os.chdir(OUT_DIR)

app = QApplication(sys.argv)
win = MainWindow(sm.load_settings())
win.resize(1280, 800)
win.show()

SEQUENCE = [("_v4_dash.png", 0), ("_v4_ping.png", 1), ("_v4_capture.png", 10),
            ("_v4_game.png", 11), ("_v4_sec.png", 13), ("_v4_notif.png", 15),
            ("_v4_settings.png", 17)]
step = {"i": 0}


def next_shot():
    if step["i"] >= len(SEQUENCE):
        win.stop_engine()
        app.quit()
        return
    name, idx = SEQUENCE[step["i"]]
    win._nav(idx)
    QTimer.singleShot(350, lambda: (win.grab().save(name),
                                    step.__setitem__("i", step["i"] + 1),
                                    next_shot()))


QTimer.singleShot(3500, next_shot)
app.exec()
print("shots done")
