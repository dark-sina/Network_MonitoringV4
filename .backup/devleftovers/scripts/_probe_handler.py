"""Probe the map:// scheme handler directly with fake jobs."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QUrl, QCoreApplication

app = QCoreApplication(sys.argv)

from app4 import mapdata
mapdata.install_scheme_handler()

captured = {}


class FakeJob:
    def __init__(self, url):
        self._u = url

    def requestUrl(self):
        return QUrl(self._u)

    def fail(self, e):
        captured.clear()
        captured["fail"] = str(e)

    def reply(self, mime, buf):
        captured.clear()
        captured["mime"] = bytes(mime).decode()
        captured["size"] = buf.size()


h = mapdata._handler
for u in ("map://tiles/5_28_10.png", "map://leaflet/leaflet.js",
          "map://geoip/"):
    h.requestStarted(FakeJob(u))
    print(u, "->", captured, flush=True)
print("HANDLER PROBE DONE")
