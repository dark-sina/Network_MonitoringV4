# Network Monitor v4

A Windows network/system monitor with a Persian-first, right-to-left Qt interface:
live bandwidth/CPU/RAM dashboard, per-process internet usage, ping, scans, DNS,
Wi-Fi, GeoIP map, speedtest, packet capture, game boost, firewall, security audit,
rule-based automation, notifications (Bale/Eitaa/Telegram/webhook/email) and a
PIN-protected phone web panel.

## Requirements

* Windows 10/11
* Python 3.14 or newer (3.15 is what the current environment uses)
* Administrator rights are **optional**: the app asks at startup and either
  relaunches elevated (full feature set) or runs in restricted mode, where the
  admin-only pages (packet capture, firewall, DNS server change, security audit)
  are hidden.

## Install and run

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` is the only entry point. Pass `--no-admin-ask` to skip the
UAC prompt (the app then runs with whatever rights it already has).

## Layout

```
network_monitor4.py      entry point: single-instance lock, admin gate, window
app4/                    the actual application (PySide6)
  main_window.py         thin shell: sidebar + stacked pages + engine wiring
  engine.py              QThread sampler (CPU/RAM/net rates) → Qt signals
  tabs/                  one module per page (dashboard, ping, geoip, game…)
  webremote.py           PIN-protected HTTP panel for phones (LAN)
  settings.py            atomic JSON settings in %APPDATA%\NetworkMonitor4
  theme.py, strings.py   QSS/palette and fa/en translation tables
netmon/                  legacy v3 package
  icmp.py, history_db.py, win_boost.py, net_info.py, data_tables.py,
  updater.py, admin.py, firewall.py
                         still used by v4 as a library
  _legacy/               retired v3 Tk UI (app.py, ui_scaffold, lifecycle, tabs/)
  tabs/security_audit.py the security-audit core, still imported by v4
  ui_theme.py, globals.py, help_texts.py
                         shared plumbing for the modules above
scripts/                 dev probes and one-off checks (not part of the app)
tests/                   unit tests (no GUI required)
```

**Do not add features to `netmon/_legacy/`** — that UI is retired and is never
constructed. New work goes in `app4/tabs/`. The `netmon` helpers listed above
are still live and imported.

The phone panel listens on `127.0.0.1` (loopback) by default; tick “Allow
network access” in Settings to reach it from a phone on the same Wi-Fi.

## Settings and data

User state always lives in `%APPDATA%\NetworkMonitor4\netmon_settings4.json`
(window geometry, notification channels, remote-panel PIN hash) — both for a
source checkout and for the packaged exe, so the two see the same settings.
Older files next to the code or next to the exe are migrated automatically on
first load. Bandwidth history is the shared SQLite DB at
`netmon/netmon_history.db`; the log is `netmon/netmon.log` (beside the exe when
frozen).

## Tests

```bash
.venv\Scripts\python.exe tests\test_app4.py
.venv\Scripts\python.exe tests\test_security_audit.py
.venv\Scripts\python.exe tests\test_updater.py
.venv\Scripts\python.exe tests\test_helpers.py
.venv\Scripts\python.exe scripts\_check_language_switch.py   # headless UI check
```

They cover strings/theme/settings/notifier/engine helpers, the web panel's auth,
CSRF, DNS-rebinding and logout guards, security-audit scoring, port parsing and
byte/rate formatting. `_check_language_switch.py` builds the real window
offscreen and asserts the dashboard survives a language switch and that every
tour step resolves to its page. No test opens a visible window.

## Packaging

PyInstaller is installed for building an executable, but no `.spec` file is
committed yet, so there is no reproducible build. See the roadmap notes: the
data files that must be bundled are `app4/webpanel.html`, `app4/map/maplibre/*`
and `app_icon.ico`.
