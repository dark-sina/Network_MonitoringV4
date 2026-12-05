"""Final integration check for the rebuilt app4 shell (offscreen)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4.main_window import MainWindow

app = QApplication(sys.argv)
win = MainWindow(sm.load_settings())
win.show()


def start():
    print(f"PAGES={win.pages.count()} NAV={len(win.nav_btns)} "
          f"MATCH={win.pages.count() == len(win.nav_btns)}")
    # real ping smoke test
    ping = win.pages.widget(1)
    ping.host_input.setText("127.0.0.1")
    ping._add_host()
    QTimer.singleShot(3500, after_ping)


def after_ping():
    ping = win.pages.widget(1)
    st = ping._workers.get("127.0.0.1", {}).get("stats", {})
    print("PING samples n =", st.get("n"))
    # visit all pages
    for i in range(win.pages.count()):
        win._nav(i)
        app.processEvents()
    print("ALL PAGES VISITED OK")
    # language switch
    win.apply_language("en")
    app.processEvents()
    print("LANG EN OK")
    win.apply_language("fa")
    app.processEvents()
    print("LANG FA OK")
    win._really_quit = True
    win.close()
    app.quit()


QTimer.singleShot(2500, start)
rc = app.exec()
print("RC", rc)
