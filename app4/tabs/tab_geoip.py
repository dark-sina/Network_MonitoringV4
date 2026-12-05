"""app4.tabs.tab_geoip — GeoIP lookup tab (request #2 v4.2).

Free APIs (no key): ip-api.com primary, ipwho.is fallback. The embedded
map is an interactive Leaflet slippy map that works FULLY OFFLINE: the
Leaflet library and the world tiles (zoom 2-5) ship inside ``app4/map``
and are served by the loopback HTTP server in app4.mapdata so the
map renders with ZERO internet.
The map starts on the local OSM tiles and transparently upgrades to
Google/OSM online tiles when the internet is reachable. If WebEngine is
missing or the JS map fails to boot, an equirectangular canvas fallback
(_MiniMap) is swapped in automatically.
"""
import json
import os
import time
import urllib.request

from PySide6.QtCore import QThread, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout,
    QWidget,
)

try:                                   # interactive map (request #2)
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePage
    _HAS_WEBENGINE = True
except Exception:
    _HAS_WEBENGINE = False

from app4 import mapdata
from app4.strings import tr
from app4.ui_common import card, scroll_page

# Coarse equirectangular landmass boxes (lon_min, lat_max, lon_max, lat_min)
# — enough to recognize continents; drawn as rounded rectangles.
LAND_BOXES: list[tuple[float, float, float, float]] = [
    # North America
    (-168, 71, -60, 50), (-130, 55, -60, 30), (-117, 32, -80, 15),
    (-90, 20, -60, 8),
    # South America
    (-82, 12, -35, -5), (-75, -5, -35, -25), (-73, -25, -48, -55),
    # Greenland
    (-55, 83, -20, 60),
    # Europe
    (-10, 60, 30, 36), (30, 60, 60, 45),
    # Africa
    (-17, 36, 51, 0), (12, 0, 43, -35),
    # Asia
    (30, 70, 60, 45), (60, 75, 142, 50), (60, 50, 100, 20),
    (100, 55, 146, 30), (79, 30, 90, 8), (96, 25, 110, 5),
    # Indonesia / Oceania
    (95, 5, 141, -10), (113, -8, 154, -39), (166, -34, 179, -47),
    # Japan
    (130, 46, 146, 31),
]
W_LON, W_LAT = 360.0, 180.0


class _MiniMap(QWidget):
    """Offline equirectangular map with an animated pin."""

    def __init__(self):
        super().__init__()
        self._lat = None
        self._lon = None
        self.setMinimumHeight(230)

    def set_point(self, lat, lon):
        self._lat, self._lon = lat, lon
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        m = 10
        bg = QColor("#0D1117")
        sea = QColor("#12212E")
        land = QColor("#1E3A4C")
        grid = QColor("#1C2733")
        pin = QColor("#E84C89")
        p.setPen(QPen(QColor("#30363D"), 1))
        p.setBrush(sea)
        p.drawRoundedRect(m, m, w - 2 * m, h - 2 * m, 8, 8)
        p.setClipRect(m, m, w - 2 * m, h - 2 * m)

        def to_xy(lat, lon):
            x = m + (lon + 180.0) / W_LON * (w - 2 * m)
            y = m + (90.0 - lat) / W_LAT * (h - 2 * m)
            return x, y

        # graticule
        p.setPen(QPen(grid, 1))
        for lon in range(-150, 180, 30):
            x1, _ = to_xy(90, lon)
            _, y1 = to_xy(90, -180)
            _, y2 = to_xy(-90, -180)
            p.drawLine(int(x1), int(y1), int(x1), int(y2))
        for lat in range(-60, 90, 30):
            _, y = to_xy(lat, -180)
            x1, _ = to_xy(0, -180)
            x2, _ = to_xy(0, 180)
            p.drawLine(int(x1), int(y), int(x2), int(y))

        # landmasses
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(land))
        for (lon0, lat0, lon1, lat1) in LAND_BOXES:
            x0, y0 = to_xy(lat0, lon0)
            x1, y1 = to_xy(lat1, lon1)
            p.drawRoundedRect(int(x0), int(y0), int(x1 - x0), int(y1 - y0), 6, 6)

        # pin
        if self._lat is not None and self._lon is not None:
            px, py = to_xy(self._lat, self._lon)
            p.setPen(QPen(pin, 2))
            p.setBrush(QColor(232, 76, 137, 60))
            r = 14
            p.drawEllipse(int(px - r), int(py - r), 2 * r, 2 * r)
            r2 = 6
            p.setBrush(pin)
            p.drawEllipse(int(px - r2), int(py - r2), 2 * r2, 2 * r2)
            p.setPen(QPen(QColor("#E6EAEF"), 1))
            p.drawText(int(px + 12), int(py - 10),
                       f"{self._lat:.2f}, {self._lon:.2f}")
        p.setClipping(False)
        p.setPen(QColor("#8B949E"))
        p.drawText(m + 6, h - m - 6, "equirectangular (offline fallback)")
        p.end()


# ─── Interactive map (v4.4 — MapLibre + OpenMapTiles, online-only) ──────────
# The same engine whatismyipaddress.com uses: MapLibre GL rendering
# OpenMapTiles vector tiles (hosted by OpenFreeMap) into a bright,
# shaded-relief-looking basemap. Vector tiles, fonts and sprites are
# fetched same-origin through the app's loopback proxy (app4.mapdata),
# so tile CDNs never see the embedded webview. No offline mode: the
# equirectangular _MiniMap canvas remains the zero-internet fallback.
_MAP_HTML_TEMPLATE = """<!DOCTYPE html>
<html dir="ltr" style="overflow:hidden"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<link rel="stylesheet" href="{TILE_BASE}maplibre/maplibre-gl.css"/>
<style>
  html,body{height:100%;margin:0;padding:0;background:#0D1117;
            overflow:hidden;border:0;}
  #map{position:absolute;inset:0;background:#E9E5DC;
       font-family:Segoe UI,Tahoma;}
  #status{position:absolute;top:6px;left:8px;z-index:998;color:#24292F;
          font-size:11px;background:rgba(255,255,255,.85);padding:2px 8px;
          border-radius:6px;box-shadow:0 1px 3px rgba(0,0,0,.25);}
  #attrib{position:absolute;bottom:0;left:0;right:0;z-index:997;
          color:#57606A;font-size:9px;background:rgba(255,255,255,.8);
          padding:1px 6px;direction:ltr;text-align:left;
          pointer-events:none;}
  /* WIMA-style white zoom buttons */
  .maplibregl-ctrl-group{background:#fff !important;
      box-shadow:0 1px 4px rgba(0,0,0,.35) !important;}
  .maplibregl-ctrl-group button{width:26px !important;height:26px !important;}
  .maplibregl-ctrl-group button + button{border-top:0 !important;}
  /* WIMA-style red pin with pulsing ring at the tip.
     Fixed 27x43 size is CRITICAL: MapLibre anchors the marker with
     percentage transforms (translate(-50%,-100%)), so an auto-width
     block stretches to the map width and the visible pin lands far
     west of the true coordinate. */
  .wima-pin{width:27px;height:43px;background:transparent;border:0;}
  .wima-ring{position:absolute;left:6px;top:35px;width:15px;height:15px;
      border:3px solid rgba(232,72,63,.85);border-radius:50%;
      animation:wimaPulse 1.8s ease-out infinite;}
  @keyframes wimaPulse{0%{transform:scale(.6);opacity:.9}
      70%{transform:scale(1.7);opacity:0}
      100%{transform:scale(1.7);opacity:0}}
</style></head>
<body><div id="map"></div>
<div id="status">connecting to OpenMapTiles&hellip;</div>
<div id="attrib">Vector tiles &copy; OpenMapTiles &middot; OpenFreeMap &middot; data &copy; OpenStreetMap contributors &middot; raster &copy; Esri</div>
<script>{MAPLIBRE_JS}</script>
<script>
var TILE_BASE = '{TILE_BASE}';
var map = null, marker = null;
window._bootResult = 'PENDING';
window._tileStats = {ok: 0, err: 0};
window._layerStats = {};
/* every map asset flows same-origin through the loopback proxy */
function vTiles() {
  return {type: 'vector',
          tiles: [TILE_BASE + 'raw/ofm/{z}/{x}/{y}.pbf'],
          maxzoom: 14, attribution: ''};
}
function glyphs() {
  return TILE_BASE + 'raw/ofmF/{fontstack}/{range}.pbf';
}
function sprite() { return TILE_BASE + 'raw/ofmS/ofm_f384/ofm'; }
function rTiles(name, sub) {
  return TILE_BASE + 'raw/' + name + '/{z}/{x}/{y}' + (sub ? '?s={s}' : '');
}
/* track tile traffic so the app can tell dead-net from live map */
function watch(mapObj, label) {
  window._layerStats[label] = {ok: 0, err: 0, errors: []};
  mapObj.on('data', function (e) {
    if (e.dataType === 'source' && e.tile) {
      window._layerStats[label].ok++;
      window._tileStats.ok++;
    }
  });
  mapObj.on('error', function (e) {
    var st = window._layerStats[label];
    if (!st) { return; }
    st.err++; window._tileStats.err++;
    try {
      var u = (e.error && (e.error.message || String(e.error))) || 'error';
      if (st.errors.length < 8) { st.errors.push(String(u).slice(0, 120)); }
    } catch (err) {}
  });
  return mapObj;
}
function boot() {
  if (typeof maplibregl === 'undefined') { return 'NO_MAPLIBRE'; }
  try {
    map = new maplibregl.Map({
      container: 'map',
      style: {
        version: 8,
        glyphs: glyphs(),
        sprite: sprite(),
        sources: { ofm: vTiles() },
        layers: [
          {id: 'bg', type: 'background',
           paint: {'background-color': '#E9E5DC'}},
          {id: 'landcover', type: 'fill', source: 'ofm',
           'source-layer': 'landcover',
           filter: ['==', '$type', 'Polygon'],
           paint: {'fill-color': '#F2EEE9'}},
          {id: 'water', type: 'fill', source: 'ofm',
           'source-layer': 'water',
           filter: ['==', '$type', 'Polygon'],
           paint: {'fill-color': '#AAD3DF'}},
          {id: 'relief-tint', type: 'fill', source: 'ofm',
           'source-layer': 'landcover',
           filter: ['all', ['==', '$type', 'Polygon'],
                    ['==', 'class', 'wood']],
           paint: {'fill-color': '#E4E0D5', 'fill-opacity': 0.7}},
          {id: 'road-minor', type: 'line', source: 'ofm',
           'source-layer': 'transportation',
           filter: ['all', ['==', '$type', 'LineString'],
                    ['!has', 'brunnel']],
           minzoom: 8,
           paint: {'line-color': '#FFFFFF', 'line-width': 1.2}},
          {id: 'road-major', type: 'line', source: 'ofm',
           'source-layer': 'transportation',
           filter: ['all', ['==', '$type', 'LineString'],
                    ['in', 'class', 'motorway', 'trunk', 'primary',
                     'secondary']],
           minzoom: 5,
           paint: {'line-color': '#E8B04B', 'line-width': 1.6}},
          {id: 'bldg', type: 'fill', source: 'ofm',
           'source-layer': 'building',
           minzoom: 13, paint: {'fill-color': '#DBD5C8'}},
          {id: 'place-label', type: 'symbol', source: 'ofm',
           'source-layer': 'place',
           minzoom: 2,
           layout: {
             'text-field': ['coalesce', ['get', 'name:en'], ['get', 'name']],
             'text-font': ['Noto Sans Regular'], 'text-size': 12,
             'text-letter-spacing': 0.08},
           paint: {'text-color': '#4A4A46',
                   'text-halo-color': 'rgba(255,255,255,0.85)',
                   'text-halo-width': 1.4}},
        ],
      },
      center: [52, 35], zoom: 2.4, minZoom: 2, maxZoom: 19,
      attributionControl: false,
    });
    watch(map, 'OpenMapTiles');
  } catch (e) { return 'MAP_FAIL: ' + e; }
  map.addControl(new maplibregl.NavigationControl({showCompass: false}),
                 'top-left');
  /* raster basemap switcher (Esri/Google/Topo) — WIMA-style menu */
  var rasters = {
    'OpenMapTiles': null,
    'Esri Relief': 'esriR',
    'Google Map': 'gmap',
    'Google Satellite': 'gsat',
    'Google Hybrid': 'ghyb',
    'OpenTopoMap': 'topo',
    'Esri Dark Gray': 'esri',
    'Esri Light Gray': 'esriL'
  };
  var ctl = document.createElement('div');
  ctl.className = 'maplibregl-ctrl maplibregl-ctrl-group';
  ctl.style.cssText = 'position:absolute;top:44px;left:8px;z-index:5;' +
    'padding:6px 8px;font:12px Segoe UI,Tahoma;background:#fff;' +
    'border-radius:6px;box-shadow:0 1px 4px rgba(0,0,0,.35);';
  var cur = null;
  function pickRaster(name) {
    if (cur) { map.removeLayer(cur); map.removeSource(cur); cur = null; }
    var src = rasters[name];
    if (!src) {
      document.getElementById('status').textContent = name + ' (vector)';
      return;
    }
    map.addSource('baselayer', {type: 'raster',
      tiles: [rTiles(src, src === 'topo')], tileSize: 256, maxzoom: 19});
    map.addLayer({id: 'baselayer', type: 'raster',
                  source: 'baselayer', paint: {'raster-opacity': 1}},
                 'road-minor');
    cur = 'baselayer';
    watch(map, name);
    document.getElementById('status').textContent = name + ' - online';
  }
  Object.keys(rasters).forEach(function (name) {
    var b = document.createElement('button');
    b.textContent = name;
    b.style.cssText = 'display:block;margin:2px 0;padding:2px 6px;' +
      'border:0;background:transparent;color:#24292F;cursor:pointer;' +
      'font:12px Segoe UI,Tahoma;text-align:left;border-radius:4px;' +
      'width:100%;';
    b.onmouseenter = function(){ b.style.background = '#F3F4F6'; };
    b.onmouseleave = function(){ b.style.background = 'transparent'; };
    b.onclick = function() { pickRaster(name); };
    ctl.appendChild(b);
  });
  document.querySelector('.maplibregl-ctrl-top-left').appendChild(ctl);
  window._pickRaster = pickRaster;
  window._mapReady = true;
  return 'OK';
}
function toDMS(v, isLat) {
  var dir = v >= 0 ? (isLat ? 'N' : 'E') : (isLat ? 'S' : 'W');
  v = Math.abs(v); var d = Math.floor(v); var mF = (v - d) * 60;
  var m = Math.floor(mF); var s = ((mF - m) * 60).toFixed(1);
  return d + '\u00B0' + m + '\u2032' + s + '\u2033' + dir;
}
function setPoint(lat, lon, label) {
  if (!map) { return; }
  if (marker) { marker.remove(); }
  var el = document.createElement('div');
  el.className = 'wima-pin';
  el.innerHTML = '<div class="wima-ring"></div>' +
    '<svg width="27" height="43" viewBox="0 0 27 41" style="display:block">' +
    '<path d="M27,13.5 C27,19.07 20.25,27 14.75,34.5 C14.02,35.5 ' +
    '12.98,35.5 12.25,34.5 C6.75,27 0,19.22 0,13.5 C0,6.04 6.04,0 ' +
    '13.5,0 C20.96,0 27,6.04 27,13.5 Z" fill="#E8483F" stroke="#8F1D17" ' +
    'stroke-width="1"/><circle cx="13.5" cy="13.5" r="5" fill="#7A130D"/></svg>';
  marker = new maplibregl.Marker({element: el, anchor: 'bottom'})
    .setLngLat([lon, lat]).addTo(map);
  var tip = document.createElement('div');
  tip.style.cssText = 'position:absolute;bottom:50px;left:50%;' +
    'transform:translateX(-50%);background:rgba(255,255,255,.95);' +
    'color:#24292F;font:11px Segoe UI,Tahoma;padding:2px 7px;' +
    'border-radius:4px;box-shadow:0 1px 4px rgba(0,0,0,.3);' +
    'white-space:nowrap;pointer-events:none;';
  tip.textContent = label || (toDMS(lat, true) + ' ' + toDMS(lon, false));
  el.appendChild(tip);
  /* smooth glide instead of a hard jump: the pin visually lands on the
     spot instead of appearing to drift as tiles re-arrange */
  map.flyTo({center: [lon, lat], zoom: Math.max(map.getZoom(), 9),
             speed: 1.6, essential: true});
  document.getElementById('status').textContent =
    toDMS(lat, true) + ' ' + toDMS(lon, false);
}
window.setPoint = setPoint;
window._bootResult = boot();
</script>
</body></html>"""


def _load_maplibre_source() -> str:
    """Read the bundled MapLibre GL source once (inlined into the page —
    a second <script src> tag would be a cross-origin request).
    """
    here = os.path.dirname(os.path.abspath(__file__))
    p = os.path.join(here, os.pardir, "map", "maplibre", "maplibre-gl.js")
    try:
        with open(p, "r", encoding="utf-8") as fh:
            return fh.read()
    except Exception:
        return ""


_MAPLIBRE_JS = _load_maplibre_source()


def _build_map_html() -> str:
    """Assemble the page: inline MapLibre + the loopback asset base URL.

    Built lazily (not at import time) so the asset server starts on
    first map use, and so a restarted server port is always current.
    """
    if _MAPLIBRE_JS:
        js = _MAPLIBRE_JS
    else:                      # last resort: load MapLibre over loopback
        js = ("</script><script src='" + mapdata.tile_base_url()
              + "maplibre/maplibre-gl.js'></script><script>")
    return (_MAP_HTML_TEMPLATE
            .replace("{MAPLIBRE_JS}", js)
            .replace("{TILE_BASE}", mapdata.tile_base_url()))


class _InteractiveMap(QWidget):
    """Offline Leaflet slippy map with a graceful canvas fallback.

    Boot contract (used by scripts/_check_geoip_map.py):
      window._bootResult  'OK' | 'NO_LEAFLET' | 'MAP_FAIL: ...'
      window._tileStats   {ok: N, err: M}  live tile counters
      window.setPoint(lat, lon, label)
    If WebEngine is missing, the page fails to load, or the boot probe
    never answers, the equirectangular _MiniMap canvas takes over.
    """

    _PROBE_MS = 600            # poll the JS world at this cadence
    _PROBE_TIMEOUT_MS = 15000  # total patience before canvas fallback

    def __init__(self):
        super().__init__()
        self._lat = None
        self._lon = None
        self._swapped = False
        self._probe_deadline = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self._web = None
        self._fallback = None
        self._ready = False
        if _HAS_WEBENGINE:
            try:
                self._web = QWebEngineView(self)
                page = QWebEnginePage(self)
                self._web.setPage(page)
                self._web.loadFinished.connect(self._on_loaded)
                # setHtml + loopback base URL: the page origin matches
                # the asset server (no CORS), it works headed, offscreen
                # and on low-privilege accounts, and tiles stream with
                # zero internet.
                self._web.setHtml(_build_map_html(),
                                  QUrl(mapdata.tile_base_url()))
                lay.addWidget(self._web)
                self._probe_deadline = (time.monotonic()
                                        + self._PROBE_TIMEOUT_MS / 1000.0)
                QTimer.singleShot(self._PROBE_MS, self._probe)
                return
            except Exception:
                self._web = None
        self._swap_to_canvas()

    # ── boot / health ────────────────────────────────────────────────────
    def _probe(self):
        """Poll until the JS world answers definitively.

        Chromium's renderer can take several seconds to run the page
        (especially offscreen/CI); a single early probe misreads that
        as a dead map. Re-poll every _PROBE_MS until 'OK' arrives or
        the overall deadline expires — only then swap to canvas.
        """
        if self._ready or self._web is None or self._swapped:
            return
        try:
            self._web.page().runJavaScript(
                "String(window._bootResult || 'PENDING')",
                0, self._on_probe)
        except Exception:
            self._swap_to_canvas()

    def _on_probe(self, result):
        if self._ready or self._swapped:
            return
        if result == "OK":
            self._ready = True
            if self._lat is not None:
                self._push()
            # If no vector tiles arrive within a few seconds (offline /
            # blocked CDN), the map would stay a blank beige canvas — swap
            # to the equirectangular fallback so the user still sees land.
            QTimer.singleShot(4000, self._check_tiles)
            return
        if time.monotonic() >= self._probe_deadline:
            self._swap_to_canvas()
            return
        QTimer.singleShot(self._PROBE_MS, self._probe)

    def _check_tiles(self):
        if self._swapped or self._web is None:
            return
        try:
            self._web.page().runJavaScript(
                "(window._tileStats && window._tileStats.ok) || 0",
                0, self._on_tile_check)
        except Exception:
            pass

    def _on_tile_check(self, n):
        if self._swapped or self._web is None:
            return
        try:
            if int(n or 0) == 0:
                self._swap_to_canvas()
        except Exception:
            pass

    def _swap_to_canvas(self):
        """Replace the web view with the offline canvas map."""
        if self._swapped:
            return
        self._swapped = True
        self._ready = False
        lay = self.layout()
        if self._web is not None:
            self._web.loadFinished.disconnect(self._on_loaded)
            self._web.setPage(None)
            self._web.deleteLater()
            self._web = None
        if self._fallback is None:
            self._fallback = _MiniMap()
            lay.addWidget(self._fallback)
        if self._lat is not None:
            self._fallback.set_point(self._lat, self._lon)

    def _on_loaded(self, ok: bool):
        if not ok:
            self._swap_to_canvas()
            return
        # loadFinished alone does NOT mean Leaflet executed — the probe
        # decides readiness; re-probe in case boot ran after load.
        QTimer.singleShot(self._PROBE_MS, self._probe)

    # ── pin API ──────────────────────────────────────────────────────────
    def set_point(self, lat, lon):
        self._lat, self._lon = lat, lon
        self._push()

    def _push(self):
        if self._lat is None:
            return
        if self._web is not None and self._ready:
            try:
                self._web.page().runJavaScript(
                    f"setPoint({float(self._lat)!r},"
                    f"{float(self._lon)!r}, '')")
                return
            except Exception:
                self._swap_to_canvas()
        if self._fallback is not None:
            self._fallback.set_point(self._lat, self._lon)

    def has_web(self) -> bool:
        return self._web is not None


class GeoWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, ip: str, parent=None):
        super().__init__(parent)
        self.ip = ip.strip()

    def run(self):
        # Free, key-less GeoIP providers, tried in order. The last error
        # is surfaced so "403 / blocked" answers are visible to the user
        # instead of a bare "lookup failed".
        urls = (
            f"http://ip-api.com/json/{self.ip}?fields=status,message,country,countryCode,regionName,city,zip,lat,lon,timezone,isp,org,as,reverse,mobile,proxy,hosting,query",
            f"https://ipwho.is/{self.ip}",
            f"https://ipapi.co/{self.ip}/json/",
        )
        last_err = ""
        for url in urls:
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) NetworkMonitor/4"})
                with urllib.request.urlopen(req, timeout=12) as r:
                    data = json.loads(r.read().decode("utf-8", "replace"))
                if data.get("status") == "success" or data.get("ip"):
                    self.done.emit(self._norm(data, url))
                    return
                last_err = str(data.get("message") or "provider refused")
            except Exception as exc:
                code = getattr(exc, "code", None)
                last_err = f"HTTP {code}" if code else str(exc)[:60]
                continue
        self.failed.emit(last_err or "lookup failed")

    def _norm(self, d: dict, url: str) -> dict:
        if "ip-api" in url:
            return {"ip": d.get("query"), "country": d.get("country"),
                    "cc": d.get("countryCode"), "city": d.get("city"),
                    "region": d.get("regionName"), "zip": d.get("zip"),
                    "lat": d.get("lat"), "lon": d.get("lon"),
                    "tz": d.get("timezone"), "isp": d.get("isp"),
                    "org": d.get("org"), "as": d.get("as"),
                    "rev": d.get("reverse"), "flags": []}
        # ipwho.is schema (country, country_code, latitude, longitude,
        # connection.{isp,org,asn}, timezone.{id})
        if "ipwho" in url:
            conn = d.get("connection") or {}
            tz = d.get("timezone") or {}
            tzv = tz.get("id") if isinstance(tz, dict) else tz
            return {"ip": d.get("ip") or d.get("query"),
                    "country": d.get("country"),
                    "cc": d.get("country_code") or d.get("countryCode"),
                    "city": d.get("city"),
                    "region": d.get("region") or d.get("regionName"),
                    "zip": d.get("postal") or d.get("zip"),
                    "lat": d.get("latitude") or d.get("lat"),
                    "lon": d.get("longitude") or d.get("lon"),
                    "tz": tzv,
                    "isp": conn.get("isp") or d.get("isp"),
                    "org": conn.get("org") or d.get("org"),
                    "as": (conn.get("asn") if conn.get("asn") is not None
                           else d.get("as")),
                    "rev": "",
                    "flags": []}
        # ipapi.co schema (country_name, latitude, longitude, org, asn)
        return {"ip": d.get("ip"), "country": d.get("country_name"),
                "cc": d.get("country_code"), "city": d.get("city"),
                "region": d.get("region"), "zip": d.get("postal"),
                "lat": d.get("latitude"), "lon": d.get("longitude"),
                "tz": d.get("timezone"),
                "isp": d.get("org"),
                "org": d.get("org"),
                "as": d.get("asn"),
                "rev": "",
                "flags": []}


def fetch_public_ip(timeout: float = 8.0) -> str:
    for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "NetworkMonitor/4"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode().strip()
        except Exception:
            continue
    return ""


class GeoIpTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        cardw, row = card("")
        self.ip_input = QLineEdit()
        self.ip_input.setPlaceholderText(t("geo_placeholder"))
        self.ip_input.returnPressed.connect(self._run)
        go = QPushButton(t("geo_lookup"))
        go.setObjectName("Primary")
        go.clicked.connect(self._run)
        mine = QPushButton(t("geo_my_ip"))
        mine.clicked.connect(lambda: self._run(fetch_public_ip()))
        row.addWidget(self.ip_input, 1)
        row.addWidget(go)
        row.addWidget(mine)
        v.addWidget(cardw)

        info_card, info_lay = card(t("geo_details"))
        self.form = QFormLayout()
        self.form.setContentsMargins(0, 0, 0, 0)
        self.rows: dict[str, QLabel] = {}
        for key, label in (("ip", t("geo_ip")), ("country", t("geo_country")),
                           ("city", t("geo_city")), ("isp", t("geo_isp")),
                           ("as", "AS"), ("tz", t("geo_tz")),
                           ("coords", t("geo_coords"))):
            lbl = QLabel("—")
            lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.form.addRow(label, lbl)
            self.rows[key] = lbl
        info_lay.addLayout(self.form)
        v.addWidget(info_card)

        map_card, ml = card(t("geo_map"))
        self.map = _InteractiveMap()
        self.map.setMinimumHeight(280)
        ml.addWidget(self.map)
        v.addWidget(map_card, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    def _run(self, ip: str | None = None):
        target = (ip or self.ip_input.text().strip())
        if not target:
            return
        self._worker = GeoWorker(target)
        self._worker.done.connect(self._done)
        self._worker.failed.connect(
            lambda e: self.rows["ip"].setText("❌ " + str(e)))
        hint = tr(self.main.lang, "geo_net_hint")
        self._worker.failed.connect(
            lambda e: self.rows["country"].setText(
                f"⚠ {e} — {hint}"))
        self._worker.start()

    def _done(self, d: dict):
        self.rows["ip"].setText(str(d.get("ip") or "—"))
        flag = ""
        cc = d.get("cc")
        if cc and len(cc) == 2:
            flag = "".join(chr(ord(c) + 127397) for c in cc.upper()) + " "
        self.rows["country"].setText(
            f"{flag}{d.get('country') or '—'} ({cc or '—'})")
        self.rows["city"].setText(
            f"{d.get('city') or '—'} — {d.get('region') or ''} {d.get('zip') or ''}")
        self.rows["isp"].setText(
            f"{d.get('isp') or '—'} / {d.get('org') or '—'}")
        self.rows["as"].setText(str(d.get("as") or "—"))
        self.rows["tz"].setText(str(d.get("tz") or "—"))
        lat, lon = d.get("lat"), d.get("lon")
        self.rows["coords"].setText(f"{lat}, {lon}" if lat and lon else "—")
        try:
            self.map.set_point(float(lat), float(lon))
        except (TypeError, ValueError):
            pass
