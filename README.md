# Network Monitor v4.1.0

A Windows network and system monitor with a bilingual (فارسی / English) Qt
interface: live bandwidth/CPU/RAM dashboard, per-process internet usage, ping,
uptime/outage monitoring, VPN and DNS-leak checks, IP/port scans, DNS tools,
Wi-Fi, GeoIP map, speed test, packet capture, game boost, firewall control,
security audit, rule-based automation, notifications
(Bale/Eitaa/Telegram/webhook/email) and a PIN-protected phone web panel.

Everything runs locally. There is no account, no telemetry and no cloud
dependency; the only outbound traffic is what you configure (notifications,
speed test, GeoIP lookups, update check).

## Requirements

* Windows 10/11
* Python 3.14 or newer (the current environment uses 3.15)
* Administrator rights are **optional**: the app asks at startup and either
  relaunches elevated (full feature set) or runs in restricted mode, where the
  admin-only pages are hidden and the admin-only actions on other pages are
  disabled with an explanation.

## Install and run

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` is the only entry point. Pass `--no-admin-ask` to skip the
UAC prompt (the app then runs with whatever rights it already has).

## Language

The UI ships in Persian (right-to-left) and English (left-to-right); switch in
Settings → Language. Every page, tooltip, dialog, notification text, e-mail
subject and the phone panel follow the choice. The Help tab's content is
Persian-only by design.

## Layout

```
network_monitor4.py      entry point: single-instance lock, admin gate, window
app4/                    the application (PySide6)
  main_window.py         thin shell: sidebar + stacked pages + engine wiring
  engine.py              QThread sampler (CPU/RAM/net rates) → Qt signals
  tabs/                  one module per page (dashboard, ping, uptime, vpn,
                         geoip, game…)
  uptime.py              per-minute uptime buckets + 5s sampler thread
  vpn_check.py           tunnel/exit-IP detection and the DNS leak test
  webremote.py           PIN-protected HTTP panel for phones
  webpanel.html          the panel itself (fa/en, language injected by webremote)
  settings.py            atomic JSON settings in %APPDATA%\NetworkMonitor4
  theme.py, strings.py   QSS/palette and the fa/en translation tables
  netusage.py, procmon.py, game_boost.py, firewall_helper.py…
                         shared backends used by several tabs
netmon/                  engine/library package carried over from v3
  icmp.py, history_db.py, win_boost.py, net_info.py, updater.py, firewall.py
  tabs/security_audit.py the security-audit core
scripts/                 headless checks and dev tools (not part of the app)
tests/                   unit tests (no GUI required)
```

The phone panel listens on `127.0.0.1` (loopback) by default; tick “Allow
network access” in Settings to reach it from a phone on the same Wi-Fi.

## Settings and data

User state always lives in `%APPDATA%\NetworkMonitor4\netmon_settings4.json`
(window geometry, language, notification channels, remote-panel PIN hash) — both
for a source checkout and for the packaged exe, so the two see the same settings.
Older files next to the code or next to the exe are migrated automatically on
first load. Bandwidth history is the shared SQLite DB at
`netmon/netmon_history.db` (written at most once every 5 seconds); the log is
`netmon/netmon.log`.

## Tests and checks

```bash
.venv\Scripts\python.exe tests\test_app4.py            # 24 tests
.venv\Scripts\python.exe tests\test_netusage.py        #  6
.venv\Scripts\python.exe tests\test_helpers.py         # 21
.venv\Scripts\python.exe tests\test_updater.py         # 10
.venv\Scripts\python.exe tests\test_security_audit.py  #  9
```

Headless checks (offscreen; they never touch your settings or history):

```bash
.venv\Scripts\python.exe scripts\_check_language_switch.py   # language switch + tour
.venv\Scripts\python.exe scripts\_check_no_persian.py        # en mode has no Persian left
.venv\Scripts\python.exe scripts\_check_layout.py 1280 860   # no page overflows
.venv\Scripts\python.exe scripts\_smoke_live.py              # live engine end-to-end
.venv\Scripts\python.exe scripts\_measure_interval.py        # real sampling interval
```

All of them run in CI (`.github/workflows/tests.yml`) on `windows-latest`.
`scripts\_shot_pages.py <dir> [restricted] [en] [web]` renders every page to PNG
for visual review.

## Packaging

```bash
.venv\Scripts\pyinstaller.exe --noconfirm network_monitor4.spec
```

Produces `dist\NetworkMonitor4\NetworkMonitor4.exe` (one-folder on purpose:
startup is much faster than one-file). The spec bundles `app_icon.ico` and
`app4/webpanel.html`.

Note on size: the folder is ~197 MB and the installer ~61 MB. Qt WebEngine is
excluded in `network_monitor4.spec` — the GeoIP map is a QPainter widget fed by
raster tiles, so the ~195 MB Chromium runtime is no longer shipped (4.0.6
dropped the installer from 178 MB to 61 MB).

### Single-file installer

```bash
.venv\Scripts\python.exe scripts\make_installer.py            # build exe + setup
.venv\Scripts\python.exe scripts\make_installer.py --skip-build  # reuse dist\NetworkMonitor4
```

Runs PyInstaller and then [Inno Setup](https://jrsoftware.org/isinfo.php)
(`winget install --id JRSoftware.InnoSetup -e --source winget`) on
`installer/NetworkMonitor.iss`, producing `dist\NetworkMonitor-Setup-<version>.exe`
(~180 MB, LZMA2). That name is what the built-in updater downloads, so release
assets must use it.

The installer is per-user by default (no UAC prompt to install; an
administrator can choose "all users"), adds Start-menu/uninstall entries, an
optional desktop shortcut and an optional run-at-sign-in entry. Uninstalling
leaves `%APPDATA%\NetworkMonitor4` and `netmon_history.db` alone — they are the
user's settings, PIN and history.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) — v4.0.0 is a rewrite of the v3 interface,
with a bilingual UI, a bilingual phone panel and a single-file installer.

## License

MIT — see [LICENSE](LICENSE). Change that file if you want different terms.
