# Network Monitor v4

**نظارتگر شبکه — نسخهٔ ۴** یک برنامهٔ دسکتاپ ویندوزی برای پایش زندهٔ شبکه و سیستم است که با **PySide6** نوشته شده و رابط کاربری **دو زبانه (فارسی / انگلیسی)** دارد. همهٔ پردازش‌ها روی خود کامپیوتر انجام می‌شود؛ هیچ حساب کاربری، تله‌متری یا وابستگی به ابر وجود ندارد. تنها ترافیک خروجی، چیزهایی است که خودتان پیکربندی می‌کنید (اطلاع‌رسانی، تست سرعت، GeoIP، بررسی به‌روزرسانی).

---

## 🎯 کاربرد

- پایش زندهٔ **پهنای باند (آپلود/دانلود)**، CPU، RAM و دما با نمودارهای sparkline
- مشاهدهٔ **مصرف اینترنت به تفکیک پروسه** (کدام برنامه چقدر دانلود/آپلود می‌کند)
- **Ping Monitor** با ICMP بومی ویندوز (نه تجزیهٔ متن `ping.exe`)
- **اسکنر IP** و **اسکنر پورت** برای شبکهٔ محلی
- ابزارهای **DNS** (پیش‌تنظیم‌ها و lookup)
- تنظیم **DNS سیستم**
- اطلاعات **Wi-Fi** (SSID، سیگنال، کانال، امنیت)
- **GeoIP** با نقشهٔ آفلاین (MapLibre + دادهٔ باندل‌شده، بدون ارسال آدرس به ثالث)
- **تست سرعت** (دانلود/آپلود/ping)
- **کپچر بسته‌ها** (Packet Capture)
- تشخیص مشکلات شبکه (**Diagnostics**)
- **Game Boost**: بهینه‌سازی برای بازی (افینیتی CPU، اولویت پروسه، بستن سرویس‌های سنگین)
- کنترل **فایروال** ویندوز
- **Security Audit**: بررسی امنیتی سیستم به تفکیک دسته
- **اتوماسیون**: قوانین شرطی با پروفایل و عمل بازگشت (revert)
- **اعلان‌ها**: Bale، Eitaa، Telegram، وب‌هوک، ایمیل، دسکتاپ
- **پنل وب گوشی**: دسترسی از گوشی روی Wi-Fi با PIN، دو زبانه
- **تاریخچهٔ پهنای باند** در SQLite
- به‌روزرسانی خودکار از GitHub Releases

---

## 📋 صفحات (۲۲ تب)

| گروه | صفحه | کار |
|---|---|---|
| 📊 پایش | داشبورد | نمای زندهٔ آپ/دان/CPU/RAM + sparkline |
| 📊 پایش | پینگ مانیتور | پایش تأخیر به یک یا چند هاست |
| 📊 پایش | پروسه‌ها | CPU/RAM/اینترنت به تفکیک پروسه + افینیتی |
| 📊 پایش | تاریخچه | نمودار مصرف گذشته از DB |
| 🛠 ابزارها | Wi-Fi | شبکه‌های اطراف و جزئیات اتصال |
| 🛠 ابزارها | DNS | lookup و پیش‌تنظیم‌ها |
| 🛠 ابزارها | تنظیم DNS | تغییر DNS سیستم |
| 🛠 ابزارها | اسکنر IP | کشف دستگاه‌های شبکه |
| 🛠 ابزارها | اسکنر پورت | بررسی پورت‌های باز |
| 🛠 ابزارها | GeoIP | نقشهٔ آفلاین موقعیت IP |
| 🛠 ابزارها | تست سرعت | سرعت دانلود/آپلود |
| 🛠 ابزارها | کپچر | ضبط بسته‌های شبکه |
| 🛠 ابزارها | تشخیص | عیب‌یابی شبکه |
| 🛠 ابزارها | NetMon (نودل‌ها) | تست گره‌های شبکه |
| 🎮 بهینه‌سازی | Game Boost | حالت بازی |
| 🎮 بهینه‌سازی | فایروال | کنترل فایروال ویندوز |
| 🎮 بهینه‌سازی | امنیت | Security Audit |
| 🎮 بهینه‌سازی | اتوماسیون | قوانین شرطی |
| ⚙ تنظیمات | اعلان‌ها | پیکربندی کانال‌های اطلاع‌رسانی |
| ⚙ تنظیمات | تنظیمات | زبان، ریموت، به‌روزرسانی |
| ⚙ تنظیمات | راهنما | راهنما و بررسی به‌روزرسانی |
| ⚙ تنظیمات | پنل گوشی | دسترسی وب از گوشی |

---

## 💻 پیش‌نیازها

- ویندوز ۱۰/۱۱
- پایتون ۳.۱۴ یا جدیدتر
- دسترسی Administrator **اختیاری**: برنامه هنگام شروع می‌پرسد و یا با دسترسی کامل (UAC) اجرا می‌شود یا در حالت محدود (restricted) که صفحات نیازمند ادمین مخفی می‌شوند.

---

## 🚀 نصب و اجرا

```bash
py -3.15 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe network_monitor4.py
```

`network_monitor4.py` تنها نقطهٔ ورود است. با `--no-admin-ask` از پرسش UAC صرف‌نظر کنید.

---

## 🌐 زبان

رابط کاربری فارسی (راست‌به‌چپ) و انگلیسی (چپ‌به‌راست)؛ تغییر در تنظیمات → زبان. همهٔ صفحات، tooltip، dialog، متن اعلان‌ها، موضوع ایمیل و پنل گوشی از انتخاب پیروی می‌کنند.

---

## 📱 پنل گوشی

پنل وب روی `127.0.0.1` (loopback) گوش می‌دهد؛ با تیک «اجازهٔ دسترسی شبکه» در تنظیمات، از گوشی روی همان Wi-Fi قابل دسترسی است. ورود با PIN (PBKDF2 با salt)، مقایسهٔ constant-time، cookie با `HttpOnly`/`SameSite`.

---

## 💾 تنظیمات و داده

- وضعیت کاربر در `%APPDATA%\NetworkMonitor4\netmon_settings4.json` (هندسهٔ پنجره، زبان، کانال‌های اعلان، PIN پنل گوشی).
- تاریخچهٔ پهنای باند در `netmon/netmon_history.db` (SQLite).
- لاگ در `netmon/netmon.log`.

---

## 📦 بسته‌بندی

### ساخت exe

```bash
.venv\Scripts\pyinstaller.exe --noconfirm network_monitor4.spec
```

خروجی: `dist\NetworkMonitor4\NetworkMonitor4.exe` (one-folder برای سرعت راه‌اندازی بیشتر).

### نصبساز تک‌فایل

```bash
.venv\Scripts\python.exe scripts\make_installer.py
```

خروجی: `dist\NetworkMonitor-Setup-<version>.exe` (~۱۸۰MB، LZMA2). نصب per-user به‌صورت پیش‌فرض (بدون UAC)، با Start-menu و uninstall. حذف برنامه، `%APPDATA%\NetworkMonitor4` و DB تاریخچه را حفظ می‌کند.

---

## 🔔 به‌روزرسانی

برنامه از GitHub Releases آخرین نسخه را می‌خواند و در صورت وجود نسخهٔ جدید، `NetworkMonitor-Setup-<version>.exe` را با `/SILENT` اجرا می‌کند.

ریپوی پیش‌فرض: `dark-sina/Network_MonitoringV4`

---

## 🧪 تست‌ها

```bash
.venv\Scripts\python.exe tests\test_app4.py
.venv\Scripts\python.exe tests\test_netusage.py
.venv\Scripts\python.exe tests\test_helpers.py
.venv\Scripts\python.exe tests\test_updater.py
.venv\Scripts\python.exe tests\test_security_audit.py
```

بررسی‌های headless:

```bash
.venv\Scripts\python.exe scripts\_check_language_switch.py
.venv\Scripts\python.exe scripts\_check_no_persian.py
.venv\Scripts\python.exe scripts\_check_layout.py 1280 860
.venv\Scripts\python.exe scripts\_smoke_live.py
```

---

## 📄 مجوز

MIT — فایل [LICENSE](LICENSE).