"""app4.mapdata — online map asset server (v4.4, MapLibre + OpenMapTiles).

Serves the GeoIP map assets over a loopback-only HTTP server and
proxies *whitelisted* online tile sources, same-origin:

* ``maplibre/maplibre-gl.js`` + ``maplibre-gl.css`` — MapLibre GL 5.9
  (bundled; the same vector engine whatismyipaddress.com uses)
* everything else the map needs (vector tiles, glyphs, sprites,
  raster tiles) flows through the whitelisted ``/raw/<name>/...``
  proxy so the embedded webview never talks to a tile CDN directly.

Why an HTTP server: the earlier ``map://`` QWebEngineUrlSchemeHandler
was never called by Chromium on some setups (every tile 404'd), so the
map rendered black. A loopback HTTP server cannot fail that way —
Chromium either connects or the machine's TCP stack is broken. The
proxy additionally hides the webview from CDN bot-walls (403s) because
the fetch happens here, with browser-identical headers.

Design points:
* binds 127.0.0.1 on an ephemeral port — no admin, no conflicts
* ThreadingHTTPServer with daemon threads (tiles arrive concurrently)
* responses carry exact Content-Length (HTTP/1.1 keep-alive safe)
* small in-process caches (assets + proxy tiles) absorb repeats
* path traversal is impossible: only ``maplibre/`` is served locally
  and the proxy accepts only whitelisted upstream hosts

Public API:
    tile_base_url()  -> "http://127.0.0.1:PORT/"  (starts server once)
    shutdown()       -> stop the server (called at app exit)
    is_running()     -> True while the server thread is alive
"""
from __future__ import annotations

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_DIR = os.path.dirname(os.path.abspath(__file__))
_MAP_DIR = os.path.join(_DIR, "map")

_MIME = {
    ".js": "text/javascript", ".mjs": "text/javascript",
    ".css": "text/css", ".png": "image/png", ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif",
    ".html": "text/html", ".json": "application/json",
    ".pbf": "application/x-protobuf", ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

_cache: dict[str, tuple] = {}
_cache_lock = threading.Lock()


def _load(rel: str):
    """Return ``(data, mime)`` for a map-relative static path."""
    path = os.path.join(_MAP_DIR, rel)
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        with _cache_lock:
            _cache.pop(rel, None)
        return None
    with _cache_lock:
        entry = _cache.get(rel)
        if entry is not None and entry[0] == stamp:
            return entry[1], entry[2]
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return None
    mime = _MIME.get(os.path.splitext(path)[1].lower(),
                     "application/octet-stream")
    with _cache_lock:
        _cache[rel] = (stamp, data, mime)
    return data, mime


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "NMMap/4.4"

    # ── whitelisted online map sources (/raw/<name>/...) ────────────────
    # The map page loads vector tiles, fonts, sprites and any raster
    # basemap EXCLUSIVELY through this loopback proxy. Each entry maps a
    # short name to (url template, allowed path shape). Templates use
    # {z}/{x}/{y}, optional {s} subdomain and {quadkey} for Bing.
    _RAW = {
        # OpenFreeMap — free OpenMapTiles vector hosting (no key, no caps)
        "ofm":     "https://tiles.openfreemap.org/planet/{z}/{x}/{y}.pbf",
        "ofmF":    "https://tiles.openfreemap.org/fonts/{font}/{range}",
        "ofmS":    "https://tiles.openfreemap.org/sprites/{sprite}",
        # Esri raster basemaps (single proven host)
        "esriR":   "https://services.arcgisonline.com/arcgis/rest/services/"
                   "World_Shaded_Relief/MapServer/tile/{z}/{x}/{y}",
        "ehill":   "https://services.arcgisonline.com/arcgis/rest/services/"
                   "Elevation/World_Hillshade/MapServer/tile/{z}/{x}/{y}",
        "esri":    "https://services.arcgisonline.com/arcgis/rest/services/"
                   "Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{x}/{y}",
        "esriL":   "https://services.arcgisonline.com/arcgis/rest/services/"
                   "Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{x}/{y}",
        "esriSat": "https://server.arcgisonline.com/arcgis/rest/services/"
                   "World_Imagery/MapServer/tile/{z}/{x}/{y}",
        "esriTopo": "https://services.arcgisonline.com/arcgis/rest/services/"
                    "World_Topo_Map/MapServer/tile/{z}/{x}/{y}",
        "esriStreet": "https://services.arcgisonline.com/arcgis/rest/services/"
                      "World_Street_Map/MapServer/tile/{z}/{x}/{y}",
        # Google raster tiles
        "gmap":    "https://mt{s}.google.com/vt/lyrs=m&x={x}&y={y}&z={z}",
        "gsat":    "https://mt{s}.google.com/vt/lyrs=s&x={x}&y={y}&z={z}",
        "ghyb":    "https://mt{s}.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
        "gterr":   "https://mt{s}.google.com/vt/lyrs=p&x={x}&y={y}&z={z}",
        # OpenTopoMap (a/b/c only)
        "topo":    "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
    }
    _SUBS = "0123"
    _SUBS_BY = {"topo": "abc"}
    _UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
           " (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36")
    _pcache: dict[str, tuple] = {}
    _pcache_lock = threading.Lock()

    def do_GET(self):                 # noqa: N802 (http.server API)
        path = self.path.lstrip("/")
        if path.startswith("raw/"):
            self._do_raw(path[len("raw/"):])
            return
        rel = path.split("?", 1)[0].split("#", 1)[0]
        rel = rel.replace("/", os.sep)
        segs = rel.split(os.sep)
        if not rel or ".." in segs or not rel.startswith("maplibre" + os.sep):
            self._send_404()
            return
        got = _load(rel)
        if got is None:
            self._send_404()
            return
        data, mime = got
        try:
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "max-age=86400")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass                      # Chromium tore the connection down

    def _send_404(self):
        body = b"404 not found"
        try:
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except OSError:
            pass

    def _do_raw(self, spec: str) -> None:
        """GET /raw/<name>/<rest> — fetch a whitelisted online map asset."""
        import urllib.parse
        import urllib.request
        spec, _, qs = spec.partition("?")
        segs = [urllib.parse.unquote(s) for s in spec.split("/")]
        if not segs or segs[0] not in self._RAW:
            self._send_404()
            return
        name = segs[0]
        rest = segs[1:]
        tmpl = self._RAW[name]
        n_slot = tmpl.count("{z}") and True
        # Build the URL from the template + whatever placeholders it uses.
        subs = self._SUBS_BY.get(name, self._SUBS)
        s_val = ""
        if "{s}" in tmpl:
            try:
                si = int(qs.split("s=", 1)[1].split("&", 1)[0]) \
                    if "s=" in qs else 0
            except ValueError:
                si = 0
            s_val = subs[si % len(subs)]
        zxy = {}
        # Path segments may carry a file suffix (e.g. "1.pbf", "1.png"):
        # extract the leading digits so y is not silently dropped to 0.
        nums = []
        for p in rest:
            digits = ""
            for ch in p:
                if ch.isdigit():
                    digits += ch
                else:
                    break
            if digits:
                nums.append(digits)
        if "{quadkey}" in tmpl:
            z = int(nums[0]) if nums else 0
            x = int(nums[1]) if len(nums) > 1 else 0
            y = int(nums[2]) if len(nums) > 2 else 0
            qk = ""
            for i in range(z, 0, -1):
                digit, mask = 0, 1 << (i - 1)
                if x & mask:
                    digit += 1
                if y & mask:
                    digit += 2
                qk += str(digit)
            zxy["quadkey"] = qk
            zxy.update(z=z, x=x, y=y)
        else:
            # generic: fill numeric path segments in order z,x,y
            zxy["z"] = int(nums[0]) if nums else 0
            zxy["x"] = int(nums[1]) if len(nums) > 1 else 0
            zxy["y"] = int(nums[2]) if len(nums) > 2 else 0
        # names with free-form remainder (fonts, sprites)
        if "{" in tmpl.split("?", 1)[0].split("/{z}")[0] and rest:
            pass
        url = tmpl
        for key, val in (("{s}", s_val), ("{quadkey}", zxy.get("quadkey", "")),
                         ("{z}", str(zxy.get("z", 0))),
                         ("{x}", str(zxy.get("x", 0))),
                         ("{y}", str(zxy.get("y", 0)))):
            url = url.replace(key, val)
        # fonts/sprites: replace {font} and {range} / {sprite} with the
        # remaining path segments, percent-encoded for the upstream GET
        if "{font}" in url:
            font = "/".join(urllib.parse.quote(s, safe="") for s in rest)
            url = url.replace("{font}", font)
        if "{sprite}" in url:
            url = url.replace("{sprite}", "/".join(rest))
        if "{" in url.split("?", 1)[0]:
            self._send_404()          # unknown placeholder shape
            return
        key = url
        with self._pcache_lock:
            hit = self._pcache.get(key)
        if hit is not None:
            return self._raw_reply(200, hit[0], hit[1])
        headers = {
            "User-Agent": self._UA,
            "Accept": "*/*",
        }
        if name.startswith("g"):
            headers["Referer"] = "https://maps.google.com/"
        req = urllib.request.Request(url, headers=headers)
        last_err: bytes = b"fetch failed"
        for attempt in range(2):      # one retry (fresh conn / new DNS)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    data = r.read()
                    mime = (r.headers.get("Content-Type")
                            or "application/octet-stream").split(";")[0].strip()
                if len(data) > 60 or not data.startswith(b"<"):
                    with self._pcache_lock:
                        if len(self._pcache) > 4000:
                            self._pcache.clear()
                        self._pcache[key] = (data, mime)
                return self._raw_reply(200, data, mime)
            except Exception as exc:
                code = getattr(exc, "code", 0)
                last_err = str(code or exc).encode("utf-8", "replace")[:120]
                if 400 <= code < 500:
                    break             # provider 4xx will not improve
                if attempt == 0:
                    req = urllib.request.Request(url, headers=headers)
        return self._raw_reply(502, last_err, "text/plain; charset=utf-8")

    def _raw_reply(self, code: int, data: bytes, mime: str) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control",
                             "max-age=86400" if code == 200 else "no-store")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass


class _MapServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64


_server = None
_thread = None
_port = 0
_start_lock = threading.Lock()


def is_running() -> bool:
    """True while the loopback asset server is serving."""
    return _server is not None


def tile_base_url() -> str:
    """Start (once) the loopback asset server; return its base URL."""
    global _server, _thread, _port
    if _server is not None:
        return f"http://127.0.0.1:{_port}/"
    with _start_lock:
        if _server is not None:
            return f"http://127.0.0.1:{_port}/"
        try:
            srv = _MapServer(("127.0.0.1", 0), _Handler)
            port = srv.server_address[1]
            thr = threading.Thread(target=srv.serve_forever,
                                   kwargs={"poll_interval": 0.25},
                                   daemon=True, name="mapdata-http")
            thr.start()
            _server, _thread, _port = srv, thr, port
        except Exception:
            _server, _thread, _port = None, None, 0
        return f"http://127.0.0.1:{_port}/"


def shutdown() -> None:
    """Stop the loopback server (app exit). Safe to call twice."""
    global _server, _thread, _port
    with _start_lock:
        srv = _server
        _server, _thread, _port = None, None, 0
    if srv is None:
        return
    try:
        srv.shutdown()
    except Exception:
        pass
    try:
        srv.server_close()
    except Exception:
        pass
