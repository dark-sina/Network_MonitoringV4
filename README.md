<div align="center">

<h1>Network Monitor</h1>

<p><strong>A bilingual Windows network &amp; system monitor</strong><br>
Live bandwidth, per-process traffic, uptime, VPN/DNS-leak checks, scans, GeoIP,<br>
speed test, packet capture, Game Boost, firewall, security audit and automation — all local.</p>

<p>
<a href="https://github.com/dark-sina/Network_MonitoringV4/releases"><img alt="version" src="https://img.shields.io/badge/version-4.8.1-2563eb?style=flat-square"></a>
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
| **مصرف هر برنامه** | نرخ اینترنت به‌ازای هر پروسه و سقف دانلود روزانهٔ هر برنامه؛ مقادیر نمونه‌گیری‌شده به‌عنوان «تخمینی» علامت می‌خورند |
| **مقصدهای هر برنامه** | تاریخچهٔ (برنامه، IP) با نام میزبان و هشدار مقصد جدید |
| **پینگ و پایداری** | ICMP بومی ویندوز، تریس‌روت، باکت‌های دقیقه‌ای، نوار ۲۴ساعته/۳۰روزه و لاگ واقعی قطعی |
| **VPN و نشت DNS** | تشخیص تونل، IP خروجی با اجماع چند منبع، هشدار تغییر IP و نشت، و کیل‌سوییچ هنگام قطع VPN |
| **اسکن و DNS** | اسکن IP و پورت، ابزارهای DNS، مانیتور کوئری‌های DNS، تنظیم DNS با پریست و بنچمارک تأخیر |
| **شبکه و ابزار** | جزئیات Wi-Fi، نقشهٔ GeoIP، تست سرعت، ضبط پکت (PCAP/CSV) |
| **بهینه‌سازی** | Game Boost، اولویت‌دهی، طرح Ultimate Performance، پاک‌سازی RAM، محدودیت پهنای باند |
| **امنیت** | کنترل فایروال، قطع اینترنت هر برنامه با یک کلیک و Security Audit با امتیازدهی دسته‌بندی‌شده |
| **اتوماسیون** | قوانین تریگر‑اکشن با پریست‌های آماده (گیمینگ، محدودسازی، قرنطینهٔ ترافیک مشکوک) |
| **اعلان‌ها** | Bale، Eitaa، Telegram، webhook، ایمیل و اعلان دسکتاپ/ترِی |
| **پنل راه دور** | پنل وب گوشی با ورود PIN — پیش‌فرض فقط روی `127.0.0.1` |
| **بات تلگرام** | کنترل دکمه‌ای برنامه از تلگرام با جفت‌سازی امن و حالت فقط‌خواندنی |

### بخش‌ها

نوار کنار ۹ بخش دارد و هر بخش صفحه‌هایش را با تب نشان می‌دهد:

| بخش | صفحه‌ها |
| :--- | :--- |
| **داشبورد** | نمای کلی خلوت با چیدمان قابل تنظیم، حالت مینیمال و کارت وضعیت سرورهای VPN |
| **شبکه** | کارت‌های شبکه، Wi-Fi، تنظیم DNS، پایداری |
| **پینگ و کیفیت** | پینگ، عیب‌یاب، تریس‌روت، تست سرعت، مصرف برنامه‌ها، مقصدها |
| **سیستم** | پروسه‌ها، تاریخچه، بهینه‌سازی |
| **ابزارها** | ابزار DNS، مانیتور DNS، اسکن IP، اسکن پورت، GeoIP، کپچر بسته‌ها |
| **امنیت** | VPN و نشت DNS، فایروال، اسکن امنیتی ویندوز با امتیاز ۰ تا ۱۰۰ |
| **بازی و اتوماسیون** | حالت بازی، اتوماسیون |
| **اعلان‌ها** | کانال‌های اعلان و لاگ اعلان‌ها |
| **تنظیمات** | تنظیمات، راهنما، درباره |

### دسترس‌پذیری

- بخش‌ها به‌ترتیب با `Ctrl+1` تا `Ctrl+9` باز می‌شوند؛ `Ctrl+K` پالت فرمان را باز می‌کند. در حالت محدود، بخش‌هایی که همهٔ صفحه‌هایشان ادمین می‌خواهند پنهان می‌شوند.
- تب‌ها و دکمه‌های نوار بالا نام دسترس‌پذیری دارند و با `Tab` و کلیدهای جهت کار می‌کنند.
- حالت تمرکز صفحه‌کلید با رنگ فیروزه‌ای (accent) نشان داده می‌شود.
- چرخ ماوس مقدار کادرها را عوض نمی‌کند. اول روی کادر کلیک کن؛ تا آن موقع چرخ همان صفحه را اسکرول می‌کند.

### بهبود کارایی (۴٫۷٫۰)

صفحه‌های پنهان دیگر در پس‌زمینه تازه‌سازی نمی‌کنند: تایمر هر صفحه با ترک آن متوقف می‌شود و با برگشت، دوباره روشن می‌شود و یک بار تازه‌سازی می‌کند. نمونه‌گیر مصرف اینترنت فقط وقتی صفحه‌اش باز است هر ۱ ثانیه کار می‌کند (در بقیهٔ مواقع هر ۳ ثانیه) و وضعیت فرایندها فقط در نمای کامل و حداکثر هر ۳۰ ثانیه خوانده می‌شود. در اندازه‌گیری روی یک سیستم با همهٔ صفحه‌های یک‌بار بازشده، مصرف CPU همهٔ رشته‌ها در حالت بی‌کار حدود ۸ برابر کم شد.

### رفع ایرادهای Game Boost (۴٫۷٫۰)

انتخاب پاور پلن در حالت بازی درست انجام می‌شود (قبلاً همیشه «طرح پیدا نشد» برمی‌گشت، پلن عوض نمی‌شد و طرح Ultimate Performance هر بار تکراری ساخته می‌شد). محدودیت QoS هم برای هر برنامه نام یکتای خودش را می‌گیرد، پس محدود کردن چند برنامه هم‌زمان کار می‌کند و پاک‌سازی همهٔ سیاست‌های محدودیت را برمی‌دارد. توجه: QoS ویندوز فقط آپلود را محدود می‌کند.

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
| `%APPDATA%\NetworkMonitor4\uptime4.db` | تاریخچهٔ پایداری/قطعی (SQLite) |
| `%APPDATA%\NetworkMonitor4\telegram_audit.log` | لاگ دستورهای بات تلگرام (بدون توکن) |
| `netmon_history.db` و `netmon.log` کنار فایل اجرایی (در اجرای از سورس: داخل پوشهٔ `netmon`) | تاریخچهٔ پهنای باند/مقصدها/DNS (SQLite) و لاگ برنامه |

هیچ دادهٔ کاربری به سروری ارسال نمی‌شود؛ فقط درخواست‌هایی که خودت فعال کرده‌ای. حذف برنامه (آن‌اینستال) این داده‌ها را پاک نمی‌کند.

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
| **Per-process usage** | Per-process internet rates and a per-app daily download cap; sampling-based values are marked as *estimated* |
| **App destinations** | (app, IP) history with host names and a new-destination alert |
| **Ping & uptime** | Native Windows ICMP, traceroute, per-minute buckets, a 24h/30d strip and a real outage log |
| **VPN & DNS leak** | Tunnel detection, exit IP with a multi-source consensus, alerts on IP change and leaks, and a kill switch when the VPN drops |
| **Scanning & DNS** | IP and port scans, DNS tools, a DNS query monitor, Set DNS with presets and a latency benchmark |
| **Network tools** | Wi-Fi details, GeoIP map, speed test, packet capture (PCAP/CSV) |
| **Optimization** | Game Boost, process priority, Ultimate Performance plan, RAM trim, bandwidth limits |
| **Security** | Firewall control, one-click per-app internet block and Security Audit with per-category scoring |
| **Automation** | Trigger-action rules with ready-made presets (gaming, throttling, suspicious-traffic quarantine) |
| **Notifications** | Bale, Eitaa, Telegram, webhook, email and desktop/tray alerts |
| **Remote access** | PIN-protected phone web panel — loopback-only (`127.0.0.1`) by default |
| **Telegram bot** | Button-driven control from Telegram with secure pairing and a read-only mode |

### Sections

The sidebar holds 9 sections. Each section shows its pages as tabs:

| Section | Pages |
| :--- | :--- |
| **Dashboard** | overview |
| **Network** | adapters, Wi-Fi, Set DNS, uptime |
| **Latency & quality** | ping, diagnostics, traceroute, speed test, per-app usage, destinations |
| **System** | processes, history, optimization |
| **Tools** | DNS tools, DNS monitor, IP scan, port scan, GeoIP, packet capture |
| **Security** | VPN & DNS leak, firewall, Windows security audit with a 0-100 score |
| **Game & automation** | game mode, automation |
| **Notifications** | channels and the notification log |
| **Settings** | settings, help, about |

### Accessibility

- `Ctrl+1` to `Ctrl+9` open the sections in sidebar order; `Ctrl+K` opens the command palette. In restricted mode, a section whose pages all need admin is hidden.
- Tabs and top-bar buttons have accessible names and work with `Tab` and the arrow keys.
- Keyboard focus uses the accent color (cyan).
- The mouse wheel does not change a field. Click the field first; until then the wheel scrolls the page.

### Performance (4.7.0)

Hidden pages no longer refresh in the background: a page's timers pause when you leave it and resume with one refresh when you come back. The network-usage sampler runs every second only while its page is on screen (every 3 seconds otherwise), and process states are read only in the full view and at most every 30 seconds. Measured on one machine with every page opened once, idle CPU time of all threads dropped about 8 times.

### Game Boost fixes (4.7.0)

Game Mode now switches the power plan correctly (before, it always reported "plan not found", left the plan unchanged and created a duplicate Ultimate Performance scheme on every attempt). The QoS throttle also gets a unique policy name per program, so several apps can be capped at once, and cleanup removes every throttle policy. Note: Windows QoS limits upload only.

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
| `%APPDATA%\NetworkMonitor4\uptime4.db` | Uptime/outage history (SQLite) |
| `%APPDATA%\NetworkMonitor4\telegram_audit.log` | Telegram bot command log (never the token) |
| `netmon_history.db` and `netmon.log` next to the executable (from source: inside the `netmon` folder) | Bandwidth/destination/DNS history (SQLite) and the application log |

Nothing is uploaded; only the requests you enable are made. Uninstalling does not delete this data.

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
.venv\Scripts\python.exe scripts\_check_game_picker.py       # Game Mode picker catalog
.venv\Scripts\python.exe scripts\_smoke_live.py              # live engine end-to-end
```

### Download

The latest version and the source archive live on the [Releases](https://github.com/dark-sina/Network_MonitoringV4/releases) page.

### License

Released under the **MIT** license — see [LICENSE](LICENSE).
