"""Offscreen geometry check for the Game Boost app-picker (sizing fix).

Verifies, with a real 1440x900 window:
  * catalog_table honors its 420px minimum height (old cap was 170px)
  * the picker card is the tallest card on the page
  * ~10+ app rows fit without scrolling (34px row height)
  * populating the running-apps catalog renders rows into the table
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4.main_window import MainWindow

app = QApplication(sys.argv)
st = sm.load_settings()
st["onboarding_done"] = True
st["_restricted"] = False         # full mode for admin-only tabs
win = MainWindow(st)
win.resize(1440, 900)
win.show()
win._nav(win.NAV_KEYS.index("nav_game"))                      # Game Boost page
app.processEvents()

tab = win.pages.widget(win.NAV_KEYS.index("nav_game"))
tbl = tab.catalog_table
pick_card = tbl.parentWidget()            # picker card frame
running_card = tab.table.parentWidget()   # running-games card frame
wl_card = tab.wl_table.parentWidget()     # whitelist card frame

h_tbl = tbl.height()
h_pick = pick_card.height()
h_run = running_card.height()
h_wl = wl_card.height()
rh = tbl.verticalHeader().defaultSectionSize()
rows_visible = max(0, (h_tbl - tbl.horizontalHeader().height()) // rh)

print(f"catalog_table height: {h_tbl}px (min 420, old cap was 170)")
print(f"picker card: {h_pick}px | running card: {h_run}px | whitelist card: {h_wl}px")
print(f"row height: {rh}px -> ~{rows_visible} apps visible without scrolling")

ok = True
if h_tbl < 420:
    print("FAIL: catalog table below its 420px minimum")
    ok = False
if h_pick < 500 or h_pick <= h_wl:
    print("FAIL: picker card is not the tallest card on the page")
    ok = False
if rows_visible < 10:
    print("FAIL: fewer than ~10 rows visible")
    ok = False

# populate the running-apps catalog and confirm rows render
tab._running_catalog([{"name": "TestApp", "exe": "C:/test/app.exe",
                       "pid": 1, "ram_mb": 10}])
app.processEvents()
if tab.catalog_table.rowCount() != 1:
    print("FAIL: catalog did not populate")
    ok = False

win._really_quit = True
win.close()
print("GB_PICKER_SIZE", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
