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
  app.py, ui_scaffold.py, ui_theme.py, lifecycle.py, tabs/
                         the old Tk UI — no entry point, not reachable
scripts/                 dev probes and one-off checks (not part of the app)
tests/                   unit tests (no GUI required)
```

**Do not add features to `netmon/tabs/`** — that UI is retired. New work goes in
`app4/tabs/`. The `netmon` helpers listed above are still live and imported.

## Settings and data

Running from source, user state lives in
`%APPDATA%\NetworkMonitor4\netmon_settings4.json` (window geometry, notification
channels, remote-panel PIN hash). An older `app4/netmon_settings4.json` is
migrated automatically on first load. Bandwidth history is the shared SQLite DB
at `netmon/netmon_history.db`; the log is `netmon/netmon.log`.

## Tests

```bash
.venv\Scripts\python.exe tests\test_app4.py
.venv\Scripts\python.exe tests\test_security_audit.py
.venv\Scripts\python.exe tests\test_updater.py
```

They cover strings/theme/settings/notifier/engine helpers and the web panel's
auth, CSRF and DNS-rebinding guards. No test opens a window.

## Packaging

PyInstaller is installed for building an executable, but no `.spec` file is
committed yet, so there is no reproducible build. See the roadmap notes: the
data files that must be bundled are `app4/webpanel.html`, `app4/map/maplibre/*`
and `app_icon.ico`.
