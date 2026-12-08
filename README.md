<div align="center">

<h1>Network Monitor</h1>

<p><strong>A bilingual Windows network &amp; system monitor</strong><br>
Live bandwidth, per-process traffic, uptime, VPN/DNS-leak checks, scans, GeoIP,<br>
speed test, packet capture, Game Boost, firewall, security audit and automation — all local.</p>

<p>
<a href="https://github.com/dark-sina/Network_MonitoringV4/releases"><img alt="version" src="https://img.shields.io/badge/version-4.2.0-2563eb?style=flat-square"></a>
<a href="#"><img alt="platform" src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?style=flat-square"></a>
<a href="#"><img alt="python" src="https://img.shields.io/badge/python-3.14%2B-3776AB?style=flat-square"></a>
<a href="LICENSE"><img alt="license" src="https://img.shields.io/badge/license-MIT-16a34a?style=flat-square"></a>
</p>

<p><a href="#فارسی"><strong>فارسی</strong></a> · <a href="#english"><strong>English</strong></a></p>

</div>

---

<a id="فارسی"></a>

## فارسی

**Network Monitor** یک برنامهٔ پایش شبکه و سیستم برای ویندوز است، با رابط دوزبانهٔ فارسی/انگلیسی (Qt). همه‌چیز روی همان دستگاه اجرا می‌شود: بدون حساب کاربری، بدون تلمتری و بدون وابستگی ابری. تنها ارتباط خروجی همان چیزی است که خودت فعال می‌کنی — اعلان‌ها، تست سرعت، GeoIP و بررسی به‌روزرسانی.

### امکانات

| دسته | قابلیت‌ها |
| :--- | :--- |
| **پایش زنده** | پهنای باند، CPU، RAM و نمودارهای روند، با تاریخچهٔ پایدار در SQLite |
| **مصرف هر برنامه** | نرخ اینترنت به‌ازای هر پروسه؛ مقادیر نمونه‌گیری‌شده به‌عنوان «تخمینی» علامت می‌خورند |
| **پینگ و پایداری** | ICMP بومی ویندوز، باکت‌های دقیقه‌ای، نوار ۲۴ساعته/۳۰روزه و لاگ واقعی قطعی |
| **VPN و نشت DNS** | تشخیص تونل، IP خروجی با اجماع چند منبع، هشدار تغییر IP و نشت |
| **اسکن و DNS** | اسکن IP و پورت، ابزارهای DNS، تنظیم DNS با پریست و بنچمارک تأخیر |
| **شبکه و ابزار** | جزئیات Wi-Fi، نقشهٔ GeoIP، تست سرعت، ضبط پکت (PCAP/CSV) |
| **بهینه‌سازی** | Game Boost، اولویت‌دهی، طرح Ultimate Performance، پاک‌سازی RAM، محدودیت پهنای باند |
| **امنیت** | کنترل فایروال و Security Audit با امتیازدهی دسته‌بندی‌شده |
| **اتوماسیون** | قوانین تریگر‑اکشن با پریست‌های آماده (گیمینگ، محدودسازی، قرنطینهٔ ترافیک مشکوک) |
| **اعلان‌ها** | Bale، Eitaa، Telegram، webhook، ایمیل و اعلان دسکتاپ/ترِی |
| **پنل راه دور** | پنل وب گوشی با ورود PIN — پیش‌فرض فقط روی `127.0.0.1` |

### نیازمندی‌ها

| مورد | توضیح |
| :--- | :--- |
| **سیستم‌عامل** | Windows 10 یا 11 |
| **پایتون** | 3.14 یا جدیدتر |
| **دسترسی ادمین** | اختیاری — برای فایروال، تنظیم DNS، ضبط پکت، Game Boost و بخش‌هایی از Security Audit. بدون آن، اپ در «حالت محدود» با صفحات و دکمه‌های غیرفعال اجرا می‌شود |
| **شبکه** | فقط برای قابلیت‌هایی که خودت فعال می‌کنی (اعلان، تست سرعت، GeoIP، به‌روزرسانی) |

### نصب و اجرا

۱. آرشیو سورس را از [Releases](https://github.com/dark-sina/Network_MonitoringV4/releases/latest) دانلود و استخراج کن.
۲. محیط را بساز و وابستگی‌ها را نصب کن:

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` تنها نقطهٔ ورود است. با `--no-admin-ask` پرسش UAC رد می‌شود و اپ با سطح دسترسی فعلی اجرا می‌شود.

### زبان

رابط در فارسی (راست‌به‌چپ) و انگلیسی (چپ‌به‌راست) عرضه می‌شود؛ از **Settings → Language** تغییر بده. همهٔ صفحات، تولتیپ‌ها، دیالوگ‌ها، متن اعلان‌ها و پنل گوشی از این انتخاب پیروی می‌کنند.

### داده‌ها و حریم خصوصی

| مسیر | محتوا |
| :--- | :--- |
| `%APPDATA%\NetworkMonitor4\netmon_settings4.json` | تنظیمات، زبان، کانال‌های اعلان و هش PIN |
| `netmon\netmon_history.db` | تاریخچهٔ پهنای باند (SQLite) |
| `netmon\netmon.log` | لاگ برنامه |

هیچ دادهٔ کاربری به سروری ارسال نمی‌شود؛ فقط درخواست‌هایی که خودت فعال کرده‌ای.

### ساخت نسخهٔ قابل‌نصب

```bash
.venv\Scripts\pyinstaller.exe --noconfirm network_monitor4.spec
.venv\Scripts\python.exe scripts\make_installer.py
```

خروجی: `dist\NetworkMonitor4\NetworkMonitor4.exe` و `dist\NetworkMonitor-Setup-<version>.exe` (نیازمند [Inno Setup 6](https://jrsoftware.org/isinfo.php)).

### بررسی‌های headless

```bash
.venv\Scripts\python.exe scripts\_check_language_switch.py   # سوییچ زبان + تور
.venv\Scripts\python.exe scripts\_check_no_persian.py        # حالت انگلیسی بدون فارسی
.venv\Scripts\python.exe scripts\_check_layout.py 1280 860   # بدون سرریز افقی
.venv\Scripts\python.exe scripts\_smoke_live.py              # اسموک زندهٔ انجین
```

### دانلود

آخرین نسخه و آرشیو سورس در صفحهٔ [Releases](https://github.com/dark-sina/Network_MonitoringV4/releases) قرار دارد.

### لایسنس

این پروژه تحت لایسنس **MIT** منتشر شده است — فایل [LICENSE](LICENSE).

---

<a id="english"></a>

## English

**Network Monitor** is a Windows network and system monitor with a bilingual (Persian / English) Qt interface. Everything runs on the machine itself: no account, no telemetry and no cloud dependency. The only outbound traffic is what you enable — notifications, speed test, GeoIP lookups and the update check.

### Features

| Category | Capabilities |
| :--- | :--- |
| **Live monitoring** | Bandwidth, CPU, RAM and trend sparklines, backed by persistent SQLite history |
| **Per-process usage** | Per-process internet rates; sampling-based values are marked as *estimated* |
| **Ping & uptime** | Native Windows ICMP, per-minute buckets, a 24h/30d strip and a real outage log |
| **VPN & DNS leak** | Tunnel detection, exit IP with a multi-source consensus, alerts on IP change and leaks |
| **Scanning & DNS** | IP and port scans, DNS tools, Set DNS with presets and a latency benchmark |
| **Network tools** | Wi-Fi details, GeoIP map, speed test, packet capture (PCAP/CSV) |
| **Optimization** | Game Boost, process priority, Ultimate Performance plan, RAM trim, bandwidth limits |
| **Security** | Firewall control and Security Audit with per-category scoring |
| **Automation** | Trigger-action rules with ready-made presets (gaming, throttling, suspicious-traffic quarantine) |
| **Notifications** | Bale, Eitaa, Telegram, webhook, email and desktop/tray alerts |
| **Remote access** | PIN-protected phone web panel — loopback-only (`127.0.0.1`) by default |

### Requirements

| Component | Requirement |
| :--- | :--- |
| **OS** | Windows 10 or 11 |
| **Python** | 3.14 or newer |
| **Privileges** | Administrator is optional — needed for firewall, DNS changes, packet capture, Game Boost and parts of Security Audit. Without it the app runs in restricted mode with those pages and actions disabled |
| **Network** | Only for the features you enable (notifications, speed test, GeoIP, update check) |

### Install and run

1. Download the source archive from the [latest release](https://github.com/dark-sina/Network_MonitoringV4/releases/latest) and extract it.
2. Create an environment and install the dependencies:

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` is the only entry point. Pass `--no-admin-ask` to skip the UAC prompt and run with the current privileges.

### Language

The UI ships in Persian (right-to-left) and English (left-to-right); switch in **Settings → Language**. Every page, tooltip, dialog, notification text and the phone panel follow the choice.

### Settings and privacy

| Path | Contents |
| :--- | :--- |
| `%APPDATA%\NetworkMonitor4\netmon_settings4.json` | Settings, language, notification channels and the PIN hash |
| `netmon\netmon_history.db` | Bandwidth history (SQLite) |
| `netmon\netmon.log` | Application log |

Nothing is uploaded; only the requests you enable are made.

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

### Download

The latest version and the source archive live on the [Releases](https://github.com/dark-sina/Network_MonitoringV4/releases) page.

### License

Released under the **MIT** license — see [LICENSE](LICENSE).
