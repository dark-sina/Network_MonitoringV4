# Changelog

All notable changes to Network Monitor. Version 4 is a ground-up rewrite of
the user interface; the release notes below describe what that means in
practice.

## [4.1.1] — 2026-12-07

A fix/polish release. The version constant in `app4/__init__.py` stays the
single source of truth.

### Process page

- Reworked the live process view (layout, filtering and selection/scroll
  behaviour) and the table refresh path.
- Process sampler (`procmon`) and socket attribution updated to match.

### VPN & DNS leak

- Exit-IP detection now uses a **consensus across sources**, so one misrouted
  response can no longer corrupt the reported country/ISP.
- VPN check internals and the remote-panel wiring updated.

### Also

- GeoIP page polish.
- New/updated Persian and English strings.
- More regression tests, including the IP-consensus case.

## [4.0.0] — 2026-12-05

The first release of the new application. The v3 Tk interface is gone; every
page was rebuilt on PySide6 and the whole app — including the phone panel — now
speaks Persian and English.

### Interface

- **New shell**: sidebar navigation, a stable "page slot" that swaps one page at
  a time instead of rebuilding widgets, and consistent cards/typography on all
  22 pages.
- **Bilingual by design**: every string lives in one table with `fa`/`en`
  variants; switching the language at runtime flips the layout direction
  (RTL/LTR) and is remembered in settings. A CI check fails the build if an
  English run can show Persian text.
- **Phone web panel**: one static page, served by the desktop app, with both
  language tables and the desktop's current language injected on load — the
  panel, its `<title>` and its direction follow the app.
- **Game Boost** fits inside the window (no clipped buttons, no duplicated
  entries when games are re-detected).
- **Processes**: per-process CPU/RAM/internet view with an affinity dialog; the
  hint text is localized instead of leaking Persian into English mode.

### Monitoring and data

- Live up/down/CPU/RAM dashboard with sparklines and a persistent history
  database (`netmon/netmon_history.db`).
- History is filled when the page opens instead of waiting for the next tick,
  and writes are throttled so a long session cannot bloat the database.
- Per-process rates are **marked as estimated** when they come from sampling,
  instead of being shown as exact numbers.
- Rule-based automation with profiles and revert actions, plus notifications
  (Bale, Eitaa, Telegram, webhook, desktop).

### Network tools

- Ping monitor (ICMP through the Windows API, not `ping.exe` text parsing),
  IP scanner, port scanner, DNS presets and lookups, Wi-Fi details, speed test,
  packet capture, firewall control, and an offline GeoIP map (MapLibre + bundled
  data, no upload of addresses to a third party).
- Security audit with per-category findings, and admin-only actions that are
  disabled — not just warned about — when the app runs without elevation;
  a headless check covers that path.

### Remote access

- Web panel bound to loopback by default, with an optional LAN mode, PIN login
  (salted PBKDF2), constant-time comparison, and a fixed set of JSON endpoints.
- Session cookie is `HttpOnly`/`SameSite`, and unauthenticated API calls get
  `401` instead of partial data.

### Updates, packaging and research

- Built-in updater reads GitHub Releases, compares versions component-wise and
  runs `NetworkMonitor-Setup-<version>.exe` with `/SILENT`.
- **New single-file installer** (Inno Setup 6): `dist/NetworkMonitor-Setup-4.0.0.exe`,
  178 MB from a 652 MB build thanks to LZMA2. Per-user install by default (no
  UAC to install; "all users" available to administrators), Start-menu and
  uninstall entries, optional desktop shortcut and run-at-sign-in. Uninstalling
  keeps `%APPDATA%\NetworkMonitor4` and the history database — settings, PIN and
  usage data belong to the user.
- PyInstaller one-folder build with a pinned `requirements-lock.txt`.

### Quality

- 70 unit tests (settings migration, PIN hashing, updater version parsing,
  notifier validation, rate estimation, security audit helpers).
- Headless regression checks: language switch for all pages, "no Persian in
  English mode", layout overflow at 1280×860 (normal and restricted modes), and
  a live smoke test of the real engine (39 assertions).
- Windows CI runs the whole battery on every push.

### Changed

- Settings moved to a single location: `%APPDATA%\NetworkMonitor4\netmon_settings4.json`
  (older copies are migrated once, with a backup).
- Version is a single constant (`app4/__init__.py`); window title, sidebar and
  About read it.
- License: MIT.

### Removed

- The entire v3 Tk UI tree (`netmon/_legacy`) and the development leftovers in
  `.backup` — both remain in git history.

## [4.1.0] — 2026-12-06

Two new monitoring pages. Both run entirely on this machine: no account, no
telemetry, and the only outbound calls are the exit-IP lookup and the DNS
leak service described below.

### Uptime monitor (پایداری شبکه / Uptime)

- New **Uptime** page: one ping every 5 seconds to the default gateway, the
  system DNS server and any host you add, so a dropped line is visible even
  when nobody is looking at the dashboard.
- Samples are folded into per-minute buckets in `uptime4.db`, so 30 days of
  history costs a few hundred KB instead of millions of rows. Old buckets are
  purged hourly.
- Each target gets a 24-hour strip (green up / amber partial / red down), a
  24h and 30d availability figure, average RTT, and a real outage log built
  from consecutive failed minutes.
- Two failed samples in a row count as an outage: one desktop/tray alert when
  a target goes down and one when it comes back. Targets can be paused and the
  history cleared from the page.
- The sampler lives in the window, not the page, so it keeps running while
  other pages are open and survives a language switch.

### VPN & DNS leak (VPN و نشت DNS)

- New **VPN & DNS Leak** page: detects tunnel adapters (WireGuard/Wintun,
  OpenVPN TAP, Tailscale, Hiddify/Clash/Sing-box, Proton, …) and, importantly,
  checks whether the *default route* actually goes through one of them.
- Shows the external IP with country, city and ISP, refreshed every 90 seconds,
  and remembers the last IP so a silent exit-node change is obvious.
- Alerts (desktop + tray) when the external IP changes and when a DNS leak
  appears.
- DNS leak test: resolves unique `dnsleaktest.com` names through the system
  resolver and asks `bash.ws` which DNS servers answered and where they are;
  a server in a different country than the exit IP is reported as a leak.
  The resolver addresses are also judged offline: with a tunnel up, a
  private/LAN resolver means queries leave the tunnel. When the web service is
  unreachable the offline verdict is still shown instead of a fake result.

### Also

- `UptimeStore` now closes each SQLite connection; leaving them open kept WAL
  files locked and broke cleanup on Windows.
- Fixed the uptime strip's paint bug when no 24h data had accumulated yet
  (`dictionary indices must be integers`).
- 8 new regression tests (uptime buckets/outages/purge, tunnel names, exit-IP
  parsing, leak verdict, IP-change alert); 89 tests total.
- New `release` workflow: pushing a `v*` tag builds the installer and uploads
  it to the GitHub release automatically.

## [4.0.6] — 2026-12-06

A reliability pass over the six sections that still misbehaved.

### GeoIP map

- **Real map again, without a browser.** The Leaflet/MapLibre WebEngine map is
  replaced by a QPainter raster-tile widget: no Chromium, no GPU, no blank
  page. Google tiles are primary (the reliable host from Iran), with
  OpenStreetMap and Esri as automatic fallbacks and a manual source selector.
- Pan (drag), zoom (wheel / double-click), tile cache, daemon-thread loading
  and an offline equirectangular fallback with the pin when nothing loads.
- "My IP" no longer freezes the window: the public-IP lookup runs in a thread.

### Game Boost

- Priority now propagates to the game's **child processes** (Steam/launchers
  spawn the real game exe, which the exact-exe match missed).
- Pause/resume of background services uses one PowerShell call instead of one
  per service (≈5× faster) and reports exactly what was stopped.
- Background deprioritization compares process *names* correctly (the old
  check compared a full path with a name list and never matched).
- `full_boost` returns one uniform report (`ok` + per-step results); the web
  panel no longer shows an empty step list.
- Added `clear_qos_policies()` and correct live CPU-priority display.

### Remote web panel

- The settings button is authoritative: “Start” starts (and enables) the
  panel even when the checkbox was off — the old code silently stopped it.
- Bind/verification errors are caught and shown (port in use, listener not
  answering) instead of being swallowed by a Qt slot; the status line always
  reflects the real state.
- The panel is re-ensured at startup, on settings save and whenever
  monitoring starts, so it cannot stay off after a failed start.
- Copy-address button, LAN warning and firewall hint added.
- Fixed `GET /api/ipscan` (it filtered scan *events* instead of rows and always
  returned zero hosts) and `POST /api/boost` full-boost reporting.

### Speedtest

- New UI: compact gauges with a log scale and tick labels, phase line, and four
  result cards (ping, jitter, loaded latency, peak).
- Correct measurement: 6 parallel download streams / 4 upload streams, NIC
  counters sampled at 200 ms, 1.2 s slow-start discarded, sustained = bytes
  over the measured window, peak = best 1 s window.
- URL failover (Cloudflare → OVH → Hetzner); stop is immediate and no longer
  leaves the worker in a stopped state.

### Scanners

- Host discovery connects all probe ports **simultaneously** with one `select`
  window, uses 256 workers, and only falls back to ICMP when the fast raw
  engine is available — a /24 now finishes in ~1–2 s instead of 6 s.
- Reverse DNS moved to a daemon pool: hostnames stream in as updates instead of
  blocking the scan (this was the main slowdown).
- Port scan yields open ports immediately and grabs banners **in parallel after**
  the connect phase; 1–1024 ports on localhost now takes ~2 s.
- Both scanners honour a stop callback, so the Stop button reacts at once.

### About / guide

- The About page is now a real guide: hero card with version/section count/run
  mode, live search, and one card per section (icon, name, what it does, and an
  “Open” button that navigates straight there).

### Bug fixes (full-app audit)

- **Firewall rules were never created.** The action worker dropped the keyword
  arguments, so `add_rule` always ran with only a name and answered
  “name + (exe or port) required”. Port / program / direction / action now
  reach `netsh` exactly as chosen.
- **Firewall live connections always showed 0 B/s.** Every 2.5 s poll created a
  fresh monitor, so the two-sample byte-rate delta had no previous sample; the
  monitor now lives for the tab's lifetime.
- **The Wi-Fi adapter table was empty.** `interfaces()` looked for
  `Name:` while netsh pads the label (`Name        : Wi-Fi`), so no interface
  ever matched and profile export had nothing to write.
- **Ping froze the window on a dead host.** ICMP ran on the GUI thread inside a
  1 s timer; an unreachable host blocks for ~1.7 s. Sampling now runs in its own
  thread (measured worst UI delay: 1.7 s → 0.08 s).
- **IP scan ranges.** `192.168.1.1-50` (and `…-192.168.1.50`) raised
  `ValueError: invalid CIDR`; both forms now scan, with a 4096-host cap.
- **Packet capture PCAP export is real.** The button used to open a “next build”
  dialog; it now writes a libpcap file from the frames the sniffer kept
  (LINKTYPE_RAW on Windows, LINKTYPE_ETHERNET on Linux).
- **Re-running the security audit stacked duplicate finding cards**; the
  previous findings are now replaced.
- Port-scan timeout tooltip said milliseconds while the field is seconds.
- Web panel `/api/geoip` rejects non-IP values instead of interpolating them
  into provider URLs.
- **Build:** QtWebEngine is gone from the bundle (a dead UA-import plus two
  hidden imports were pulling ~195 MB of Chromium DLLs into every installer).

## [Unreleased]

### Reliability and clean-up

- **Notification test-send runs in a thread.** It used network I/O on the GUI
  thread (SMTP/webhook timeouts), which could freeze the window for seconds.
- Wi-Fi profile export reuses the adapter from the last background scan instead
  of shelling out to `netsh` twice on the GUI thread.
- **Dead code removed:** `app4/mapdata.py` and the bundled MapLibre assets
  (`app4/map/`, ~1 MB) went away with the WebEngine map; the spec no longer
  ships them.
- **Regression tests for the 4.0.6 fixes** (`tests/test_regressions.py`): Wi-Fi
  netsh parsing, IP host ranges, firewall action kwargs, PCAP header/records,
  audit-card replacement and web-panel host validation now fail the build if
  they break again.
- Fix: the CPU-affinity prompt showed a Persian example in English mode.
- Fix: the settings unit test wrote the real `%APPDATA%` file; it now runs
  against a temporary path.
- Fix: Ping tab crashed on launch (`'PingTab' object has no attribute '_timer'`);
  the timer is now created before hosts are restored.
- Fix: Game Boost buttons did nothing (`'GameBoostTab' object has no attribute
  '_action'`); they now call the existing `_spawn` worker runner.
