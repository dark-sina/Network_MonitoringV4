import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

app = QApplication(sys.argv)
from app4 import settings as sm
from app4.main_window import MainWindow

st = sm.load_settings()
st["onboarding_done"] = True
win = MainWindow(st)
print("pages:", win.pages.count(), "| nav:", len(win.nav_btns))
print("nav_netmon idx:", win.NAV_KEYS.index("nav_netmon"))
idx = win.NAV_KEYS.index("nav_netmon")
win._nav(idx)
app.processEvents()
tab = win.pages.widget(idx)
print("tab class:", type(tab).__name__)
print("rows now:", tab.table.rowCount())
print("totals len:", len(tab.totals.text()))
print("QUALITY len:", len(tab.quality.text()))
win._really_quit = True
win.close()
print("QUICK OK")
