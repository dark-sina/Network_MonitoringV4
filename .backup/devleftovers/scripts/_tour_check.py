"""Onboarding tour smoke test (offscreen)."""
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

win.start_tour(force=True)   # creates and shows the overlay lazily
app.processEvents()
tour = win._tour
tour.start()
app.processEvents()

print("TOUR visible:", tour.isVisible())
print("steps:", len(tour._steps))
print("hole valid (dashboard):", tour._hole.isValid() and not tour._hole.isEmpty())

# walk forward through all steps
for i in range(len(tour._steps) - 1):
    tour._next()
    app.processEvents()
print("last step reached:", tour._idx == len(tour._steps) - 1)

tour._finish()
app.processEvents()
print("finished:", not tour.isVisible())
print("flag saved:", win.settings.get("onboarding_done"))

# tour with force=True restarts
win.start_tour(force=True)
app.processEvents()
print("force restart visible:", win._tour.isVisible(), "idx:", win._tour._idx)
win._tour._finish()

win._really_quit = True
win.close()
app.quit()
print("RC 0")
