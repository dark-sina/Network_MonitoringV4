"""
netmon.tabs.geoipx
─────────────────
GeoIPX tab: IP/domain geolocation lookup, traceroute and the map view.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class GeoIPXMixin:
    def _build_geoipx(self):
        t = self.t_geo
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            t,
            text="⬡ GEOIPX INTELLIGENCE ENGINE",
            font=ctk.CTkFont(family=ui_family(), size=18, weight="bold"),
            text_color=NEON_PURPLE,
        ).grid(row=0, column=0, sticky="w", padx=10, pady=(10, 8))

        sb = ctk.CTkFrame(
            t, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        sb.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 10))
        sb.grid_columnconfigure(0, weight=1)
        self.geo_input = ctk.CTkEntry(
            sb,
            placeholder_text="Enter any Remote IP or Domain...",
            font=ctk.CTkFont(size=15),
            fg_color=BG_ROOT,
            border_color=BORDER,
            height=42,
            text_color=TEXT_PRIMARY,
        )
        self.geo_input.grid(row=0, column=0, padx=(14, 8), pady=12, sticky="ew")
        ctk.CTkButton(
            sb,
            text="🚀 TRACE IP",
            width=130,
            height=42,
            font=ctk.CTkFont(size=15, weight="bold"),
            fg_color=NEON_PURPLE,
            hover_color="#9A30F0",
            text_color="#FFF",
            command=self._geo_manual_lookup,
        ).grid(row=0, column=1, padx=(0, 14), pady=12)

        body = ctk.CTkFrame(t, fg_color="transparent")
        body.grid(row=2, column=0, sticky="nsew", padx=10, pady=4)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(1, weight=1)

        hero = ctk.CTkFrame(
            body,
            fg_color=BG_CARD,
            corner_radius=12,
            border_width=1,
            border_color=BORDER,
        )
        hero.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(
            hero,
            text="CURRENT TARGET",
            font=ctk.CTkFont(size=13, weight="bold"),
            text_color=NEON_PURPLE,
        ).pack(pady=(12, 2))
        self.lbl_geo_hero = ctk.CTkLabel(
            hero,
            text="Resolving...",
            font=ctk.CTkFont(family=mono_family(), size=24, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        self.lbl_geo_hero.pack(pady=(0, 14))

        grid = ctk.CTkFrame(body, fg_color="transparent")
        grid.grid(row=1, column=0, sticky="nsew")
        grid.grid_columnconfigure((0, 1, 2), weight=1, uniform="gc")
        grid.grid_rowconfigure(0, weight=1)

        c1 = self._card(grid, row=0, col=0, padx=(0, 4))
        self._card_heading(c1, "🌍 GEOLOCATION")
        self.gf = self._geo_fields(
            c1, ["Country", "Region/State", "City", "Postal ZIP"]
        )

        c2 = self._card(grid, row=0, col=1, padx=(2, 2))
        self._card_heading(c2, "🏢 ISP / CARRIER")
        self.iff = self._geo_fields(
            c2, ["Provider ISP", "AS Number", "Organisation", "Domain"]
        )

        c3 = self._card(grid, row=0, col=2, padx=(4, 0))
        self._card_heading(c3, "🛰 COORDINATES")
        self.tf2 = self._geo_fields(
            c3, ["Latitude", "Longitude", "Timezone", "Reverse DNS"]
        )

        ft = ctk.CTkFrame(
            body,
            fg_color=BG_CARD,
            height=50,
            corner_radius=10,
            border_width=1,
            border_color=BORDER,
        )
        ft.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        self.lbl_gw = ctk.CTkLabel(
            ft,
            text="Gateway: detecting...",
            font=ctk.CTkFont(size=14),
            text_color=TEXT_MUTED,
        )
        self.lbl_gw.pack(side="left", padx=16, pady=10)
        btn_f = ctk.CTkFrame(ft, fg_color="transparent")
        btn_f.pack(side="right", padx=16, pady=8)
        ctk.CTkButton(
            btn_f,
            text="📍 Google Map",
            height=32,
            width=140,
            fg_color=NEON_BLUE,
            hover_color="#1A5F9F",
            text_color="#FFF",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._open_geo_map,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_f,
            text="📍 My Public IP",
            height=32,
            width=140,
            fg_color=NEON_PURPLE,
            hover_color="#9A30F0",
            text_color="#FFF",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._geo_my_ip,
        ).pack(side="left")

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 5 — PING MONITOR
    # ════════════════════════════════════════════════════════════════════════
    def geo_from_dashboard(self):
        sel = self.tv_conn.selection()
        if not sel:
            messagebox.showwarning("Selection", "Please select a connection first.")
            return
        remote = self.tv_conn.item(sel[0], "values")[1]
        raw_ip = remote.rsplit(":", 1)[0].strip("[] ")
        if raw_ip in ("127.0.0.1", "0.0.0.0", "::1") or raw_ip.startswith(
            ("192.168.", "10.", "172.")
        ):
            messagebox.showwarning("IP Error", "Private IP — not geolocatable.")
            return
        self.tabs.set("🗺  Geo-IP")
        self._geo_trace(raw_ip)

    def _init_geo_autodetect(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            lip = s.getsockname()[0]
            s.close()
            self.after(
                0,
                lambda: self.lbl_gw.configure(
                    text=f"Local: {lip} | Host: {socket.gethostname()}"
                ),
            )
        except Exception:
            pass

        # Concurrent IP detection with shorter timeout
        def fetch_ip(url):
            try:
                req = urllib.request.Request(
                    url, headers={"User-Agent": "NetMonV2/2.0"}
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    raw = r.read().decode().strip()
                    ip = json.loads(raw).get("ip") if "{" in raw else raw
                    return ip if ip and len(ip) > 4 else None
            except Exception as exc:
                log.debug("IP fetch failed for %s: %s", url, exc)
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = {
                executor.submit(fetch_ip, url): url
                for url in (
                    "https://api64.ipify.org?format=json",
                    "https://icanhazip.com",
                )
            }
            try:
                for future in as_completed(futures, timeout=4):
                    try:
                        ip = future.result(timeout=1)
                        if ip:
                            self.my_public_ip = ip
                            self.after(0, lambda i=ip: self._geo_trace(i))
                            break
                    except Exception:
                        pass
            except (socket.timeout, concurrent.futures.TimeoutError):
                log.debug("Public IP fetch timed out")

    def _geo_manual_lookup(self):
        q = self.geo_input.get().strip()
        if not q:
            messagebox.showwarning("Input", "Enter IP or domain.")
            return
        if any(c.isalpha() for c in q):
            threading.Thread(
                target=self._geo_resolve_domain, args=(q,), daemon=True
            ).start()
        else:
            self._geo_trace(q)

    def _geo_resolve_domain(self, domain: str):
        try:
            ip = socket.gethostbyname(domain)
            self.after(0, lambda: self._geo_trace(ip))
        except socket.gaierror as exc:
            self.after(0, lambda e=exc: messagebox.showerror("DNS", str(e)))

    def _geo_my_ip(self):
        if self.my_public_ip not in ("Fetching...", "Unknown"):
            self._geo_trace(self.my_public_ip)

    def _geo_trace(self, ip: str):
        self.current_geo_ip = ip
        self.lbl_geo_hero.configure(text=ip)
        for g in (self.gf, self.iff, self.tf2):
            for lbl in g.values():
                lbl.configure(text="Querying...", text_color=TEXT_MUTED)
        threading.Thread(target=self._geo_worker, args=(ip,), daemon=True).start()

    def _geo_worker(self, ip: str):
        endpoints = [
            {
                "url": f"http://ip-api.com/json/{ip}?fields=status,country,countryCode,regionName,city,zip,lat,lon,isp,org,as,reverse",
                "t": "ip-api",
            },
            {"url": f"https://freeipapi.com/api/json/{ip}", "t": "freeipapi"},
            {
                "url": f"https://api.ip.sb/geoip/{ip}",
                "t": "ip.sb",
            },  # Iran-friendly fallback
        ]
        data = None

        def fetch_geo(ep):
            try:
                req = urllib.request.Request(
                    ep["url"], headers={"User-Agent": "NetMonV3/3.1"}
                )
                with urllib.request.urlopen(req, timeout=3) as r:
                    raw = json.loads(r.read().decode())

                if ep["t"] == "ip-api" and raw.get("status") == "success":
                    return {
                        "country": f"{raw.get('country')} ({raw.get('countryCode')})",
                        "region": raw.get("regionName"),
                        "city": raw.get("city"),
                        "zip": raw.get("zip"),
                        "isp": raw.get("isp"),
                        "as": raw.get("as"),
                        "org": raw.get("org"),
                        "domain": "—",
                        "lat": raw.get("lat"),
                        "lon": raw.get("lon"),
                        "tz": "—",
                        "rdns": raw.get("reverse") or "—",
                    }
                elif ep["t"] == "freeipapi" and "countryName" in raw:
                    return {
                        "country": f"{raw.get('countryName')} ({raw.get('countryCode')})",
                        "region": raw.get("regionName"),
                        "city": raw.get("cityName"),
                        "zip": raw.get("zipCode"),
                        "isp": raw.get("isp", "—"),
                        "as": "—",
                        "org": "—",
                        "domain": "—",
                        "lat": raw.get("latitude"),
                        "lon": raw.get("longitude"),
                        "tz": f"GMT{raw.get('timeZone','')}",
                        "rdns": "—",
                    }
                elif ep["t"] == "ip.sb" and "country" in raw:
                    return {
                        "country": f"{raw.get('country')} ({raw.get('country_code')})",
                        "region": raw.get("region"),
                        "city": raw.get("city"),
                        "zip": "—",
                        "isp": raw.get("isp", "—"),
                        "as": raw.get("asn", "—"),
                        "org": raw.get("organization", "—"),
                        "domain": "—",
                        "lat": raw.get("latitude"),
                        "lon": raw.get("longitude"),
                        "tz": "—",
                        "rdns": "—",
                    }
            except Exception as exc:
                log.debug("geo worker %s failed: %s", ep["t"], exc)
            return None

        # Concurrent API calls - don't crash on timeout
        data = None
        try:
            with ThreadPoolExecutor(max_workers=3) as executor:
                futures = {executor.submit(fetch_geo, ep): ep for ep in endpoints}
                try:
                    for future in as_completed(futures, timeout=5):
                        try:
                            result = future.result(timeout=0.5)
                            if result:
                                data = result
                                break
                        except Exception:
                            pass
                except (socket.timeout, concurrent.futures.TimeoutError):
                    # Timeout is OK - we try to get results from any that completed
                    log.debug("geo queries timed out, checking completed futures")
                    for future in futures:
                        if future.done():
                            try:
                                result = future.result(timeout=0.1)
                                if result:
                                    data = result
                                    break
                            except Exception:
                                pass
        except Exception as exc:
            log.warning("geo worker exception: %s", exc)

        self.after(0, lambda d=data: self._geo_push(d) if d else self._geo_fault())

    def _geo_push(self, d: dict):
        # Store coordinates for Google Map (with safety checks)
        self.current_geo_lat = d.get("lat")
        self.current_geo_lon = d.get("lon")

        self.gf["Country"].configure(text=d.get("country", "—"), text_color=NEON_PURPLE)
        self.gf["Region/State"].configure(
            text=d.get("region") or "—", text_color=TEXT_PRIMARY
        )
        self.gf["City"].configure(text=d.get("city") or "—", text_color=TEXT_PRIMARY)
        self.gf["Postal ZIP"].configure(
            text=d.get("zip") or "—", text_color=TEXT_PRIMARY
        )
        self.iff["Provider ISP"].configure(
            text=d.get("isp") or "—", text_color=NEON_CYAN
        )
        self.iff["AS Number"].configure(
            text=d.get("as") or "—", text_color=TEXT_PRIMARY
        )
        self.iff["Organisation"].configure(
            text=d.get("org") or "—", text_color=TEXT_PRIMARY
        )
        self.iff["Domain"].configure(text=d.get("domain", "—"), text_color=TEXT_PRIMARY)
        self.tf2["Latitude"].configure(
            text=str(d.get("lat") or "—"), text_color=NEON_AMBER
        )
        self.tf2["Longitude"].configure(
            text=str(d.get("lon") or "—"), text_color=NEON_AMBER
        )
        self.tf2["Timezone"].configure(text=d.get("tz", "—"), text_color=TEXT_PRIMARY)
        rdns = d.get("rdns", "—")
        rdns = (rdns[:30] + "…") if len(rdns) > 30 else rdns
        self.tf2["Reverse DNS"].configure(text=rdns, text_color=TEXT_PRIMARY)

    def _geo_fault(self):
        for g in (self.gf, self.iff, self.tf2):
            for lbl in g.values():
                lbl.configure(text="Timeout / Blocked ❌", text_color=NEON_PINK)

    def _open_geo_map(self):
        """Open Google Map with the current geoIP location."""
        if self.current_geo_lat is None or self.current_geo_lon is None:
            messagebox.showwarning(
                "No Location", "Please search for an IP first to get coordinates."
            )
            return

        # Create Google Maps URL
        map_url = f"https://www.google.com/maps?q={self.current_geo_lat},{self.current_geo_lon}&z=12"

        try:
            # Open URL in default browser
            import webbrowser

            webbrowser.open(map_url)
            self._log_write(
                self.ping_log, f"✓ Opened Google Map for IP {self.current_geo_ip}\n"
            )
        except Exception as exc:
            log.error("Failed to open browser: %s", exc)
            messagebox.showerror("Error", f"Could not open browser: {exc}")

