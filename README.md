# Network Monitor v4.1.1

**[فارسی](#فارسی) · [English](#english)**

---

<a id="فارسی"></a>

## فارسی

**Network Monitor** یک برنامهٔ پایش شبکه و سیستم برای ویندوز است، با رابط دوزبانهٔ فارسی/انگلیسی (Qt). همه‌چیز محلی اجرا می‌شود: نه حساب کاربری، نه تلمتری و نه وابستگی به فضای ابری. تنها ارتباط خروجی همان چیزی است که خودت تنظیم می‌کنی (نوتیفیکیشن، تست سرعت، GeoIP، چک آپدیت).

### امکانات

- **داشبورد زنده** — پهنای باند، CPU، RAM و نمودارهای روند، با تاریخچهٔ پایدار (SQLite).
- **مصرف اینترنت هر برنامه** — نرخ هر پروسه؛ جایی که از نمونه‌گیری می‌آید، به‌عنوان «تخمینی» علامت می‌خورد.
- **پینگ** — ICMP بومی ویندوز (نه تجزیهٔ خروجی `ping.exe`).
- **پایش پایداری/قطعی** — باکت‌های دقیقه‌ای، نوار ۲۴ساعته و ۳۰روزه، لاگ واقعی قطعی.
- **VPN و نشت DNS** — تشخیص تونل، IP خروجی با کشور/شهر/ISP، هشدار تغییر IP و نشت.
- **اسکن IP و پورت**، **ابزارهای DNS**، **تنظیم DNS** با پریست‌های داخلی و بنچمارک تأخیر.
- **Wi-Fi**، **نقشهٔ GeoIP**، **تست سرعت**، **ضبط پکت (PCAP/CSV)**.
- **Game Boost** — اولویت‌دهی، طرح Ultimate Performance، پاک‌سازی RAM، محدودیت پهنای باند.
- **کنترل فایروال** و **Security Audit** با امتیازدهی دسته‌بندی‌شده.
- **اتوماسیون قانون‌محور** با پریست‌های آماده (گیمینگ، محدودسازی پهنای باند، قرنطینهٔ ترافیک مشکوک).
- **نوتیفیکیشن** — Bale، Eitaa، Telegram، webhook، ایمیل و اعلان دسکتاپ/ترِی.
- **پنل وب گوشی** با ورود PIN — به‌صورت پیش‌فرض فقط روی `127.0.0.1` (Loopback).

### نیازمندی‌ها

- **Windows 10/11**
- **Python 3.14 یا جدیدتر**
- **اختیاری: دسترسی ادمین** — برای فایروال، تنظیم DNS، ضبط پکت، Game Boost و بخش‌هایی از Security Audit. بدون ادمین، اپ در «حالت محدود» بالا می‌آید و همان صفحات/دکمه‌ها با توضیح غیرفعال می‌شوند.

### نصب و اجرا

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` تنها نقطهٔ ورود است. با `--no-admin-ask` پرسش UAC رد می‌شود و اپ با همان سطح دسترسی فعلی اجرا می‌شود.

### زبان

رابط در فارسی (راست‌به‌چپ) و انگلیسی (چپ‌به‌راست) عرضه می‌شود؛ از **Settings → Language** تغییر بده. همهٔ صفحات، تولتیپ‌ها، دیالوگ‌ها، متن نوتیفیکیشن‌ها و پنل گوشی از این انتخاب پیروی می‌کنند.

### داده‌ها و حریم خصوصی

- تنظیمات: `%APPDATA%\NetworkMonitor4\netmon_settings4.json`
- تاریخچهٔ پهنای باند: `netmon\netmon_history.db`
- لاگ: `netmon\netmon.log`

هیچ دادهٔ کاربری به سروری فرستاده نمی‌شود؛ فقط درخواست‌هایی که خودت فعال کرده‌ای (نوتیفیکیشن، تست سرعت، GeoIP، چک آپدیت).

### ساخت نسخهٔ قابل نصب

```bash
.venv\Scripts\pyinstaller.exe --noconfirm network_monitor4.spec
.venv\Scripts\python.exe scripts\make_installer.py
```

خروجی: `dist\NetworkMonitor4\NetworkMonitor4.exe` و `dist\NetworkMonitor-Setup-<version>.exe` (برای installer نیاز به [Inno Setup 6](https://jrsoftware.org/isinfo.php) داری).

### چک‌های headless

```bash
.venv\Scripts\python.exe scripts\_check_language_switch.py   # سوییچ زبان + تور
.venv\Scripts\python.exe scripts\_check_no_persian.py        # حالت انگلیسی بدون فارسی
.venv\Scripts\python.exe scripts\_check_layout.py 1280 860   # بدون overflow
.venv\Scripts\python.exe scripts\_smoke_live.py              # اسموک زندهٔ انجین
```

### لایسنس

MIT — فایل [LICENSE](LICENSE).

---

<a id="english"></a>

## English

**Network Monitor** is a Windows network and system monitor with a bilingual (Persian / English) Qt interface. Everything runs locally: no account, no telemetry and no cloud dependency. The only outbound traffic is what you configure (notifications, speed test, GeoIP lookups, update check).

### Features

- **Live dashboard** — bandwidth, CPU, RAM and trend sparklines backed by a persistent SQLite history.
- **Per-process internet usage** — rates per process; sampling-based values are explicitly marked as *estimated*.
- **Ping** — native Windows ICMP (not `ping.exe` text parsing).
- **Uptime / outage monitor** — per-minute buckets, a 24-hour strip, 24h/30d availability and a real outage log.
- **VPN & DNS leak** — tunnel detection, exit IP with country/city/ISP, alerts on IP change and leaks.
- **IP and port scanning**, **DNS tools**, **Set DNS** with built-in presets and latency benchmark.
- **Wi-Fi**, **GeoIP map**, **speed test**, **packet capture (PCAP/CSV)**.
- **Game Boost** — priority, Ultimate Performance plan, RAM trim, bandwidth limits.
- **Firewall control** and **Security Audit** with per-category scoring.
- **Rule-based automation** with ready-made presets (gaming, background throttle, suspicious-traffic quarantine).
- **Notifications** — Bale, Eitaa, Telegram, webhook, email and desktop/tray alerts.
- **PIN-protected phone web panel** — loopback-only (`127.0.0.1`) by default.

### Requirements

- **Windows 10/11**
- **Python 3.14 or newer**
- **Administrator rights are optional** — needed for firewall, DNS changes, packet capture, Game Boost and parts of Security Audit. Without elevation the app starts in restricted mode and those pages/actions are disabled with an explanation.

### Install and run

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` is the only entry point. Pass `--no-admin-ask` to skip the UAC prompt (the app then runs with whatever rights it already has).

### Language

The UI ships in Persian (right-to-left) and English (left-to-right); switch in **Settings → Language**. Every page, tooltip, dialog, notification text and the phone panel follow the choice.

### Settings and privacy

- Settings: `%APPDATA%\NetworkMonitor4\netmon_settings4.json`
- Bandwidth history: `netmon\netmon_history.db`
- Log: `netmon\netmon.log`

Nothing is uploaded; only the requests you enable (notifications, speed test, GeoIP, update check).

### Packaging

```bash
.venv\Scripts\pyinstaller.exe --noconfirm network_monitor4.spec
.venv\Scripts\python.exe scripts\make_installer.py
```

Produces `dist\NetworkMonitor4\NetworkMonitor4.exe` and `dist\NetworkMonitor-Setup-<version>.exe` (requires [Inno Setup 6](https://jrsoftware.org/isinfo.php)).

### Headless checks

```bash
.venv\Scripts\python.exe scripts\_check_language_switch.py   # language switch + tour
.venv\Scripts\python.exe scripts\_check_no_persian.py        # en mode has no Persian left
.venv\Scripts\python.exe scripts\_check_layout.py 1280 860   # no page overflows
.venv\Scripts\python.exe scripts\_smoke_live.py              # live engine end-to-end
```

### License

MIT — see [LICENSE](LICENSE).
