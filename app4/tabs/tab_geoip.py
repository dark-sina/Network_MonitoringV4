"""app4.tabs.tab_geoip — GeoIP lookup + a real, always-working map.

Why a hand-rolled tile widget instead of an embedded browser?
The previous versions used QWebEngine + Leaflet/MapLibre. On many Windows
setups WebEngine renders a blank page (GPU/ANGLE problems), so the map looked
broken no matter which tile server was configured. This widget paints raster
tiles with QPainter: no browser, no GPU, no JavaScript — it cannot go blank.

Map providers are tried in order and can be switched by the user:

1. **Google** (`mt1.google.com`) — the most reliably reachable tile host from
   Iran; used by every map app that works there.
2. **OpenStreetMap** — the open fallback.
3. **Esri World Street Map** — second fallback.

If every provider fails (no internet / all blocked), the widget draws an
offline equirectangular world map with the pin instead of an empty box.
Tiles are cached in memory and fetched on daemon threads, so panning stays
smooth and app exit never waits for the network.
"""
import json
import math
import os
import queue
import threading
import time
import urllib.request

from PySide6.QtCore import QPoint, QRect, Qt, QThread, Signal
from PySide6.QtGui import (
    QBrush, QColor, QFont, QPainter, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from app4.strings import tr
from app4.ui_common import card, row_card, scroll_page

TILE = 256
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")

# (label, url template, attribution, short key)
PROVIDERS: list[tuple[str, str, str, str]] = [
    ("Google", "https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
     "© Google", "g"),
    ("OpenStreetMap", "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
     "© OpenStreetMap contributors", "o"),
    ("Esri Street",
     "https://server.arcgisonline.com/ArcGIS/rest/services/"
     "World_Street_Map/MapServer/tile/{z}/{y}/{x}",
     "© Esri, HERE, Garmin, OpenStreetMap", "e"),
]

IRAN_LAT, IRAN_LON, IRAN_ZOOM = 32.4, 53.7, 4
MAX_ZOOM, MIN_ZOOM = 17, 2

# Coarse equirectangular landmass boxes (lon_min, lat_max, lon_max, lat_min)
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
    # Iran (highlighted in the offline map)
    (44, 40, 63.5, 25),
    # Indonesia / Oceania
    (95, 5, 141, -10), (113, -8, 154, -39), (166, -34, 179, -47),
    # Japan
    (130, 46, 146, 31),
]
W_LON, W_LAT = 360.0, 180.0


# ─── tile math ──────────────────────────────────────────────────────────────
def _lat_lon_to_tile(lat: float, lon: float, z: int) -> tuple[float, float]:
    n = 2.0 ** z
    lat = max(-85.05112878, min(85.05112878, lat))
    x = (lon + 180.0) / 360.0 * n
    rad = math.radians(lat)
    y = (1.0 - math.log(math.tan(rad) + 1.0 / math.cos(rad)) / math.pi) / 2 * n
    return x, y


def _tile_to_lat_lon(x: float, y: float, z: int) -> tuple[float, float]:
    n = 2.0 ** z
    lon = x / n * 360.0 - 180.0
    lat = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return lat, lon


def _fetch_tile(url: str) -> bytes:
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA, "Accept": "image/avif,image/webp,image/*,*/*"})
    with urllib.request.urlopen(req, timeout=8) as r:
        data = r.read(600_000)
    if not data or data[:1] == b"<":
        raise ValueError("not an image")
    return data


class _TileLoader:
    """Daemon-thread tile downloader (never blocks app shutdown)."""

    def __init__(self, callback, workers: int = 6):
        self._q: queue.Queue = queue.Queue()
        self._cb = callback
        self._alive = True
        for _ in range(workers):
            threading.Thread(target=self._loop, daemon=True,
                             name="geomap-tile").start()

    def submit(self, key: str, url: str) -> None:
        self._q.put((key, url))

    def stop(self) -> None:
        self._alive = False

    def _loop(self) -> None:
        while self._alive:
            try:
                key, url = self._q.get(timeout=0.4)
            except queue.Empty:
                continue
            try:
                data = _fetch_tile(url)
            except Exception:
                data = b""
            try:
                self._cb(key, data)
            except Exception:
                pass


def _paint_world(p: QPainter, rect: QRect, lat, lon, note: str) -> None:
    """Equirectangular offline map (used when no tile can be fetched)."""
    m = 10
    x0, y0 = rect.left() + m, rect.top() + m
    w, h = rect.width() - 2 * m, rect.height() - 2 * m
    if w < 20 or h < 20:
        return
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#30363D"), 1))
    p.setBrush(QColor("#12212E"))
    p.drawRoundedRect(x0, y0, w, h, 8, 8)
    p.setClipRect(x0, y0, w, h)

    def to_xy(la, lo):
        return (x0 + (lo + 180.0) / W_LON * w,
                y0 + (90.0 - la) / W_LAT * h)

    # graticule
    p.setPen(QPen(QColor("#1C2733"), 1))
    for lo in range(-150, 180, 30):
        px, _ = to_xy(90, lo)
        p.drawLine(int(px), y0, int(px), y0 + h)
    for la in range(-60, 90, 30):
        _, py = to_xy(la, -180)
        p.drawLine(x0, int(py), x0 + w, int(py))

    # landmasses
    p.setPen(Qt.NoPen)
    for i, (lo0, la0, lo1, la1) in enumerate(LAND_BOXES):
        is_iran = i == len(LAND_BOXES) - 1 - 4      # Iran box above
        p.setBrush(QColor("#24506B") if is_iran else QColor("#1E3A4C"))
        ax, ay = to_xy(la0, lo0)
        bx, by = to_xy(la1, lo1)
        p.drawRoundedRect(int(ax), int(ay), int(bx - ax), int(by - ay), 6, 6)

    # pin
    if lat is not None and lon is not None:
        px, py = to_xy(float(lat), float(lon))
        p.setBrush(QColor(232, 76, 137, 55))
        p.setPen(QPen(QColor("#E84C89"), 2))
        p.drawEllipse(int(px - 13), int(py - 13), 26, 26)
        p.setBrush(QColor("#E84C89"))
        p.setPen(Qt.NoPen)
        p.drawEllipse(int(px - 5), int(py - 5), 10, 10)
        p.setPen(QPen(QColor("#E6EAEF"), 1))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(int(px + 14), int(py - 8), f"{float(lat):.2f}, {float(lon):.2f}")

    p.setClipping(False)
    if note:
        p.setFont(QFont("Segoe UI", 9))
        p.setPen(QColor("#8B949E"))
        p.drawText(x0 + 8, y0 + h - 8, note)
    p.restore()


class _MiniMap(QWidget):
    """Offline equirectangular world map with a pin (kept for compatibility)."""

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
        _paint_world(p, self.rect(), self._lat, self._lon,
                     tr("fa", "geo_offline_note"))
        p.end()


class _TileMap(QWidget):
    """Raster tile map with pan/zoom, provider failover and offline fallback.

    Boot contract used by the smoke checks:
      set_point(lat, lon)  → centers the map and drops the pin
      provider()           → name of the provider currently in use
      tiles_loaded()       → number of successfully painted tiles
    """

    tile_ready = Signal(str, bytes)

    def __init__(self, parent=None, lang: str = "fa"):
        super().__init__(parent)
        self._lang = lang
        self._lat = None
        self._lon = None
        self._center_lat, self._center_lon = IRAN_LAT, IRAN_LON
        self._zoom = IRAN_ZOOM
        self._prov = 0
        self._errs = [0, 0, 0]
        self._failed: dict[str, float] = {}
        self._inflight: set[str] = set()
        self._cache: dict[str, QPixmap] = {}
        self._order: list[str] = []
        self._loaded = 0
        self._offline_until = 0.0
        self._press: QPoint | None = None
        self._center0 = (0.0, 0.0)
        self.setMinimumHeight(300)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)
        self.tile_ready.connect(self._on_tile)
        self._loader = _TileLoader(self.tile_ready.emit, workers=6)
        # Language switches rebuild every page; without this the old map's
        # loader threads would keep the widget alive for the whole session.
        self.destroyed.connect(lambda *_: self._loader.stop())

    # ── public API ────────────────────────────────────────────────────────
    def provider(self) -> str:
        return PROVIDERS[self._prov][0]

    def tiles_loaded(self) -> int:
        return self._loaded

    def set_provider(self, idx: int) -> None:
        if 0 <= idx < len(PROVIDERS) and idx != self._prov:
            self._prov = idx
            self._errs[idx] = 0
            self._failed.clear()
            self._offline_until = 0.0
            self.update()

    def center_iran(self) -> None:
        self._center_lat, self._center_lon = IRAN_LAT, IRAN_LON
        self._zoom = IRAN_ZOOM
        if self._lat is not None:
            self._center_lat, self._center_lon = self._lat, self._lon
            self._zoom = max(self._zoom, 6)
        self.update()

    def set_point(self, lat: float, lon: float) -> None:
        self._lat, self._lon = lat, lon
        self._center_lat, self._center_lon = lat, lon
        self._zoom = max(self._zoom, 7)
        self._offline_until = 0.0
        self.update()

    # ── tiles ─────────────────────────────────────────────────────────────
    def _key(self, z: int, x: int, y: int) -> str:
        return f"{PROVIDERS[self._prov][3]}:{z}:{x}:{y}"

    def _request(self, z: int, x: int, y: int) -> None:
        key = self._key(z, x, y)
        if key in self._cache or key in self._inflight:
            return
        failed_at = self._failed.get(key)
        if failed_at is not None and time.monotonic() - failed_at < 45:
            return
        self._inflight.add(key)
        url = (PROVIDERS[self._prov][1]
               .replace("{z}", str(z))
               .replace("{x}", str(x))
               .replace("{y}", str(y)))
        self._loader.submit(key, url)

    def _on_tile(self, key: str, data: bytes) -> None:
        self._inflight.discard(key)
        if not data:
            self._failed[key] = time.monotonic()
            idx = self._prov
            self._errs[idx] += 1
            if self._errs[idx] >= 8 and idx + 1 < len(PROVIDERS):
                # This provider is unreachable from here — move to the next.
                self._prov = idx + 1
                self._errs[self._prov] = 0
                self._failed.clear()
            elif all(self._errs[i] >= 8 for i in range(len(PROVIDERS))):
                self._offline_until = time.monotonic() + 60.0
            self.update()
            return
        img = QPixmap()
        if not img.loadFromData(data):
            self._failed[key] = time.monotonic()
            return
        self._cache[key] = img
        self._order.append(key)
        self._loaded += 1
        while len(self._order) > 480:
            old = self._order.pop(0)
            self._cache.pop(old, None)
        self.update()

    # ── interaction ───────────────────────────────────────────────────────
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = event.position().toPoint()
            self._center0 = (self._center_lat, self._center_lon)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._press is None:
            return
        dx = event.position().x() - self._press.x()
        dy = event.position().y() - self._press.y()
        cx, cy = _lat_lon_to_tile(self._center0[0], self._center0[1],
                                  self._zoom)
        lat, lon = _tile_to_lat_lon(cx - dx / TILE, cy - dy / TILE, self._zoom)
        self._center_lat = max(-85.0, min(85.0, lat))
        self._center_lon = max(-180.0, min(180.0, lon))
        self.update()

    def mouseReleaseEvent(self, event):
        self._press = None
        self.setCursor(Qt.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self._zoom_at(event.position().x(), event.position().y(), 1)

    def wheelEvent(self, event):
        step = 1 if event.angleDelta().y() > 0 else -1
        self._zoom_at(event.position().x(), event.position().y(), step)

    def _zoom_at(self, px: float, py: float, step: int):
        z0 = self._zoom
        z1 = max(MIN_ZOOM, min(MAX_ZOOM, z0 + step))
        if z1 == z0:
            return
        # Keep the point under the cursor stable while zooming.
        cx, cy = _lat_lon_to_tile(self._center_lat, self._center_lon, z0)
        off_x = (px - self.width() / 2) / TILE
        off_y = (py - self.height() / 2) / TILE
        scale = 2.0 ** (z1 - z0)
        ncx = (cx + off_x) * scale - off_x
        ncy = (cy + off_y) * scale - off_y
        lat, lon = _tile_to_lat_lon(ncx, ncy, z1)
        self._center_lat = max(-85.0, min(85.0, lat))
        self._center_lon = max(-180.0, min(180.0, lon))
        self._zoom = z1
        self.update()

    # ── painting ──────────────────────────────────────────────────────────
    def paintEvent(self, event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        offline = time.monotonic() < self._offline_until
        if offline and self._loaded == 0:
            _paint_world(p, self.rect(), self._lat, self._lon,
                         tr(self._lang, "geo_offline_note"))
            p.end()
            return

        p.fillRect(0, 0, w, h, QColor("#0F1C27"))
        z = self._zoom
        n = 2 ** z
        cx, cy = _lat_lon_to_tile(self._center_lat, self._center_lon, z)
        left = cx * TILE - w / 2
        top = cy * TILE - h / 2
        x0 = int(math.floor(left / TILE))
        x1 = int(math.floor((left + w) / TILE))
        y0 = int(math.floor(top / TILE))
        y1 = int(math.floor((top + h) / TILE))
        drawn = 0
        for ty in range(max(0, y0), min(n - 1, y1) + 1):
            for tx in range(x0, x1 + 1):
                wx = tx % n
                pm = self._cache.get(self._key(z, wx, ty))
                dx = int(tx * TILE - left)
                dy = int(ty * TILE - top)
                if pm is not None:
                    p.drawPixmap(dx, dy, pm)
                    drawn += 1
                else:
                    p.fillRect(dx, dy, TILE, TILE, QColor("#13222E"))
                    self._request(z, wx, ty)

        if drawn == 0:
            _paint_world(p, self.rect(), self._lat, self._lon,
                         tr(self._lang, "geo_map_loading"))
            p.end()
            return

        # pin
        if self._lat is not None and self._lon is not None:
            tx, ty = _lat_lon_to_tile(float(self._lat), float(self._lon), z)
            px = tx * TILE - left
            py = ty * TILE - top
            if -50 < px < w + 50 and -50 < py < h + 50:
                p.setRenderHint(QPainter.Antialiasing)
                p.setPen(QPen(QColor("#B3261E"), 2))
                p.setBrush(QColor(232, 72, 63, 70))
                p.drawEllipse(int(px - 16), int(py - 16), 32, 32)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#E8483F"))
                p.drawEllipse(int(px - 7), int(py - 7), 14, 14)
                p.setBrush(QColor("#7A130D"))
                p.drawEllipse(int(px - 3), int(py - 3), 6, 6)

        # overlays
        p.setFont(QFont("Segoe UI", 8))
        label = (f"{self.provider()}  ·  z{z}  ·  "
                 f"{self._center_lat:.2f}, {self._center_lon:.2f}")
        p.setPen(QColor("#E6EAEF"))
        p.fillRect(0, 0, w, 20, QColor(13, 17, 23, 190))
        p.drawText(8, 14, label)
        p.fillRect(0, h - 18, w, 18, QColor(13, 17, 23, 170))
        p.setPen(QColor("#9AA4AE"))
        p.drawText(8, h - 6, PROVIDERS[self._prov][2])
        p.fillRect(w - 110, h - 18, 110, 18, QColor(13, 17, 23, 170))
        p.drawText(w - 104, h - 6, "wheel = zoom")
        p.end()

    def closeEvent(self, event):
        self._loader.stop()
        super().closeEvent(event)


# Backwards-compatible name used by older callers / checks.
class _InteractiveMap(_TileMap):
    def has_web(self) -> bool:
        return False


# ─── GeoIP lookup ───────────────────────────────────────────────────────────
class GeoWorker(QThread):
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, ip: str, parent=None):
        super().__init__(parent)
        self.ip = (ip or "").strip()

    def run(self):
        # Free, key-less providers, tried in order. The last error is shown so
        # "403 / blocked" answers are visible instead of a bare failure.
        urls = (
            f"http://ip-api.com/json/{self.ip}?fields=status,message,country,"
            "countryCode,regionName,city,zip,lat,lon,timezone,isp,org,as,"
            "reverse,mobile,proxy,hosting,query",
            f"https://ipwho.is/{self.ip}",
            f"https://ipapi.co/{self.ip}/json/",
        )
        last_err = ""
        for url in urls:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": _UA})
                with urllib.request.urlopen(req, timeout=10) as r:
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
                    "rev": "", "flags": []}
        return {"ip": d.get("ip"), "country": d.get("country_name"),
                "cc": d.get("country_code"), "city": d.get("city"),
                "region": d.get("region"), "zip": d.get("postal"),
                "lat": d.get("latitude"), "lon": d.get("longitude"),
                "tz": d.get("timezone"),
                "isp": d.get("org"), "org": d.get("org"),
                "as": d.get("asn"), "rev": "", "flags": []}


class _MyIpWorker(QThread):
    done = Signal(str)

    def run(self):
        self.done.emit(fetch_public_ip())


def fetch_public_ip(timeout: float = 8.0) -> str:
    """The IP most providers agree on.

    A single provider can be reached through a different path than normal
    traffic (some Iranian ISPs proxy particular CDNs), which is why this one
    used to report a foreign address for a user in Iran.
    """
    try:
        from app4.vpn_check import consensus_public_ip
        ip, _votes = consensus_public_ip(timeout=min(timeout, 6.0))
        if ip:
            return ip
    except Exception:
        pass
    for url in ("https://checkip.amazonaws.com", "https://icanhazip.com",
                "https://ipwho.is/"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": _UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode("utf-8", "replace").strip()
            if url.endswith("ipwho.is/"):
                try:
                    text = str(json.loads(text).get("ip") or "")
                except Exception:
                    text = ""
            if text and len(text) < 60:
                return text
        except Exception:
            continue
    return ""


class GeoIpTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._workers: list[QThread] = []
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        cardw, row = row_card()
        self.ip_input = QLineEdit()
        self.ip_input.setPlaceholderText(t("geo_placeholder"))
        self.ip_input.returnPressed.connect(self._run)
        go = QPushButton(t("geo_lookup"))
        go.setObjectName("Primary")
        go.clicked.connect(self._run)
        self.mine_btn = QPushButton(t("geo_my_ip"))
        self.mine_btn.clicked.connect(self._my_ip)
        row.addWidget(self.ip_input, 1)
        row.addWidget(go)
        row.addWidget(self.mine_btn)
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
        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel(t("geo_provider")))
        self.provider_box = QComboBox()
        self.provider_box.addItems([p[0] for p in PROVIDERS])
        self.provider_box.currentIndexChanged.connect(self._set_provider)
        toolbar.addWidget(self.provider_box)
        iran = QPushButton("🇮🇷 " + t("geo_iran"))
        iran.clicked.connect(self._show_iran)
        toolbar.addWidget(iran)
        self.map_hint = QLabel("")
        self.map_hint.setObjectName("Muted")
        toolbar.addWidget(self.map_hint, 1)
        ml.addLayout(toolbar)
        self.map = _TileMap(lang=self.main.lang)
        self.map.setMinimumHeight(320)
        ml.addWidget(self.map, 1)      # use all the card's height
        v.addWidget(map_card, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    def _my_ip(self):
        """Fetch the public IP off the GUI thread (three URLs × 8 s would
        otherwise freeze the window while the button is pressed)."""
        self.mine_btn.setEnabled(False)
        self.rows["ip"].setText("⏳ …")
        w = _MyIpWorker()
        w.done.connect(self._my_ip_done)
        self._workers = [x for x in self._workers if x.isRunning()]
        self._workers.append(w)
        w.start()

    def _my_ip_done(self, ip: str):
        self.mine_btn.setEnabled(True)
        if ip:
            self.ip_input.setText(ip)
            self._run(ip)
        else:
            self._failed(tr(self.main.lang, "geo_net_hint"))

    def _set_provider(self, idx: int):
        self.map.set_provider(idx)
        self.map.update()

    def _show_iran(self):
        self.map.set_point(IRAN_LAT, IRAN_LON)
        self.map_hint.setText("")

    def _run(self, ip: str | None = None):
        target = (ip or self.ip_input.text().strip())
        if not target:
            return
        self.rows["country"].setText("⏳ …")
        w = GeoWorker(target)
        w.done.connect(self._done)
        w.failed.connect(self._failed)
        self._workers = [x for x in self._workers if x.isRunning()]
        self._workers.append(w)
        w.start()

    def _failed(self, err: str):
        hint = tr(self.main.lang, "geo_net_hint")
        self.rows["ip"].setText("❌ " + str(err))
        self.rows["country"].setText(f"⚠ {err} — {hint}")
        self.map_hint.setText(f"⚠ {err}")

    def _done(self, d: dict):
        self.rows["ip"].setText(str(d.get("ip") or "—"))
        flag = ""
        cc = d.get("cc")
        if cc and len(cc) == 2:
            flag = "".join(chr(ord(c) + 127397) for c in cc.upper()) + " "
        self.rows["country"].setText(
            f"{flag}{d.get('country') or '—'} ({cc or '—'})")
        self.rows["city"].setText(
            f"{d.get('city') or '—'} — {d.get('region') or ''} "
            f"{d.get('zip') or ''}")
        self.rows["isp"].setText(
            f"{d.get('isp') or '—'} / {d.get('org') or '—'}")
        self.rows["as"].setText(str(d.get("as") or "—"))
        self.rows["tz"].setText(str(d.get("tz") or "—"))
        lat, lon = d.get("lat"), d.get("lon")
        self.rows["coords"].setText(f"{lat}, {lon}" if lat and lon else "—")
        try:
            self.map.set_point(float(lat), float(lon))
            self.map_hint.setText(
                f"{self.map.provider()} · {self.map.tiles_loaded()} tiles")
        except (TypeError, ValueError):
            pass
