"""Diagnostic v2: is the handler called? Does the JS world run?"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QUrl
from PySide6.QtWidgets import QApplication
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineCore import (
    QWebEngineProfile, QWebEngineUrlRequestJob,
    QWebEngineUrlScheme, QWebEngineUrlSchemeHandler,
)

CALLS = []


class Spy(QWebEngineUrlSchemeHandler):
    def __init__(self, real, parent=None):
        super().__init__(parent)
        self._real = real

    def requestStarted(self, job):
        CALLS.append(job.requestUrl().toString())
        self._real.requestStarted(job)


from app4 import mapdata

app = QApplication(sys.argv)
mapdata.install_scheme_handler()
prof = QWebEngineProfile.defaultProfile()
print("handler identity:", mapdata._handler, "| profile:", prof)
# re-install the SAME handler under a spy to trace calls:
spy = Spy(mapdata._handler, prof)
prof.installUrlSchemeHandler(b"map", spy)

HTML = """<!DOCTYPE html><html><head>
<script src="map://leaflet/leaflet.js"></script>
<script>window._r = (typeof L !== 'undefined') ? 'L_OK' : 'L_MISSING';
console.log('RESULT=' + window._r);</script>
</head><body></body></html>"""

web = QWebEngineView()
page = QWebEnginePage(web)
web.setPage(page)
ev = {}
page.loadFinished.connect(lambda ok: ev.setdefault("load", ok))
msgs = []
page.javaScriptConsoleMessage = lambda lvl, m, ln, src: msgs.append(m)
web.setHtml(HTML, QUrl("map://geoip/spy"))
web.show()
t0 = time.time()
while time.time() - t0 < 8:
    app.processEvents()
    time.sleep(0.05)
    if "load" in ev:
        page.runJavaScript("String(window._r)", 0,
                           lambda v: ev.setdefault("js", v))
    if "js" in ev:
        break

print("HANDLER CALLS:", CALLS)
print("CONSOLE:", msgs[:6])
print("EVENTS:", ev)
web.close()
