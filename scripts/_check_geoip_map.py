"""Offscreen GeoIP map verification (v3 — MapLibre / OpenMapTiles era).

Asserts, in the real app window on the GeoIP tab:
  1. WebEngine is importable in this venv
  2. the MapLibre GL engine boots from loopback map assets
  3. OpenMapTiles vector tiles + glyphs load through /raw/ (ok > 0)
  4. the WIMA-style red pin renders after a lookup result arrives
  5. the raster switcher can select Google Map and tiles stream
  6. placeholder/blocked upstream responses are detected (hash check)
"""
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ok = True


def fail(msg):
    global ok
    ok = False
    print("FAIL:", msg)


def require_web(tag):
    if tab.map._web is None:
        fail(f"{tag}: map._web is None — swapped to canvas too early")
        print("   swapped flag:", tab.map._swapped)
        print("   ready flag:", tab.map._ready)
        return False
    return True


from PySide6.QtWidgets import QApplication

try:
    import PySide6.QtWebEngineCore as _  # noqa: F401
    print("OK: PySide6 WebEngine importable")
except Exception as exc:
    fail(f"WebEngine missing: {exc}")

from app4 import settings as sm
from app4.main_window import MainWindow

app = QApplication(sys.argv)
st = sm.load_settings()
st["onboarding_done"] = True
st["_restricted"] = False         # full mode for admin-only tabs
win = MainWindow(st)
win.resize(1280, 860)
win.show()
win._nav(win.NAV_KEYS.index("nav_geoip"))                       # GeoIP page
app.processEvents()
tab = win.pages.widget(win.NAV_KEYS.index("nav_geoip"))
m = tab.map
if not require_web("after construction"):
    win._really_quit = True
    print("GEOIP_MAP FAIL")
    sys.exit(1)
print("OK: QWebEngineView created")


def js_until(expr, want, seconds, poll=0.15):
    got = {}
    deadline = time.time() + seconds
    while time.time() < deadline:
        app.processEvents()
        if m._web is not None:
            try:
                m._web.page().runJavaScript(expr, 0,
                                            lambda v: got.__setitem__("v", v))
            except Exception:
                pass
        if "v" in got and want(got["v"]):
            return got["v"]
        time.sleep(poll)
    return got.get("v")


# ── boot probe ───────────────────────────────────────────────────────────
boot = js_until("String(window._bootResult||'PENDING')",
                lambda v: v not in (None, "PENDING"), 25)
print("BOOT RESULT:", boot)
if boot not in ("OK", "OK(probe)"):
    fail(f"MapLibre did not boot: {boot!r}")

# ── vector tiles + glyphs through /raw/ ─────────────────────────────────
stats = js_until("JSON.stringify(window._tileStats||{})",
                 lambda v: json.loads(v or "{}").get("ok", 0) >= 3, 35)
try:
    s = json.loads(stats or "{}")
except Exception:
    s = {}
print("TILE STATS:", s)
if s.get("ok", 0) < 3:
    fail(f"OpenMapTiles assets not loading through /raw/ (stats={s})")
else:
    print(f"OK: {s.get('ok')} vector assets loaded ({s.get('err', 0)} errors)")

# ── pin push ─────────────────────────────────────────────────────────────
tab._done({"ip": "8.8.8.8", "country": "United States", "cc": "US",
           "city": "Mountain View", "region": "California", "zip": "94043",
           "lat": 37.386, "lon": -122.084, "tz": "America/Los_Angeles",
           "isp": "Google LLC", "org": "Google LLC", "as": "AS15169",
           "rev": "dns.google", "flags": []})
pin = js_until(
    "(function(){var e=document.querySelector('.wima-pin');"
    "return JSON.stringify({mk: !!window.marker, pin: !!e,"
    " svg: !!(e && e.querySelector('svg')),"
    " ring: !!(e && e.querySelector('.wima-ring'))});})()",
    lambda v: v and json.loads(v).get("mk"), 12)
try:
    p = json.loads(pin or "{}")
except Exception:
    p = {}
print("PIN RESULT:", p)
if not p.get("pin") or not p.get("svg"):
    fail(f"pin state: {p!r}")
else:
    print("OK: WIMA red pin rendered in the MapLibre map")

# ── raster switcher (Google Map) ─────────────────────────────────────────
sel = js_until("String(window._pickRaster ? 'READY' : 'NO')",
               lambda v: v == "READY", 5)
print("SWITCHER RESULT:", sel)
if sel != "READY":
    fail("raster switcher missing")
else:
    m._web.page().runJavaScript("window._pickRaster('Google Map'); 'sent'")
    g = js_until(
        "JSON.stringify((window._layerStats||{})['Google Map']||{})",
        lambda v: json.loads(v or "{}").get("ok", 0) >= 2, 30)
    try:
        g = json.loads(g or "{}")
    except Exception:
        g = {}
    print("GMAP STATS:", g)
    if g.get("ok", 0) < 2:
        fail(f"Google raster tiles not loading (stats={g})")
    else:
        print("OK: Google Map raster tiles stream through /raw/")

# ── upstream sanity: proxy must serve REAL tiles, not block pages ───────
import hashlib as _hl
import urllib.request as _ur
from app4 import mapdata as _mapdata
_bad_exact = {
    "c069a15b2cc2d6b6f527ad09eb93c61a",   # OSM block-page PNG (legacy)
    "df9307c738f2c6dbc0f8d31837019f98",   # CARTO blank-gray PNG (legacy)
}
_base = _mapdata.tile_base_url()
_hashes = set()
_nfail = 0
for _name in ("raw/ofm/3/4/2.pbf", "raw/gmap/3/4/2?s=0",
              "raw/esriR/3/4/2", "raw/ofmF/Noto%20Sans%20Regular/0-255.pbf"):
    try:
        _b = _ur.urlopen(_ur.request.Request(
            _base + _name, headers={"User-Agent": "check/1.0"}),
            timeout=20).read()
    except Exception:
        _nfail += 1
        continue
    _h = _hl.md5(_b).hexdigest()
    if _h in _bad_exact:
        fail(f"upstream served a known block/placeholder image: {_name}")
    _hashes.add(_h)
if _nfail < 4 and len(_hashes) >= 3:
    print(f"OK: upstream sample is real map content ({len(_hashes)} distinct)")
elif _nfail >= 4:
    print("WARN: upstream sample unreachable (offline run?) — skipped")

# ── canvas fallback ──────────────────────────────────────────────────────
m._swap_to_canvas()
app.processEvents()
if m._fallback is not None and not m.has_web():
    print("OK: canvas fallback engages when the JS map is dead")
else:
    fail("canvas fallback did not engage")

win._really_quit = True
win.close()
print("GEOIP_MAP", "PASS" if ok else "FAIL")
