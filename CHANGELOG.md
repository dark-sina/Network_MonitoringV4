# Changelog

All notable changes to Network Monitor. Version 4 is a ground-up rewrite of
the user interface; the release notes below describe what that means in
practice.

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

## [Unreleased]

- Fix: the CPU-affinity prompt showed a Persian example in English mode.
- Fix: the settings unit test wrote the real `%APPDATA%` file; it now runs
  against a temporary path.
- Fix: Ping tab crashed on launch (`'PingTab' object has no attribute '_timer'`);
  the timer is now created before hosts are restored.
- Fix: Game Boost buttons did nothing (`'GameBoostTab' object has no attribute
  '_action'`); they now call the existing `_spawn` worker runner.
