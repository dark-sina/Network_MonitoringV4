## Network Monitor v4.1.1

### فارسی

نسخهٔ **4.1.1** یک انتشار اصلاحی/پرداختی است:

- **بازطراحی صفحهٔ پروسه‌ها** — چیدمان، فیلتر کردن و رفتار انتخاب/اسکرول بهتر؛ جدول پروسه‌ها روان‌تر و مرتب‌تر شد.
- **تشخیص IP خروجی با اجماع** — حالا چند منبع با هم مقایسه می‌شوند، بنابراین یک پاسخ اشتباهِ تک‌منبع نمی‌تواند کشور/ISP گزارش‌شده را خراب کند.
- **به‌روزرسانی VPN و نشت DNS** — منطق بررسی و اتصال پنل راه دور اصلاح شد.
- **اصلاحات GeoIP** و به‌روزرسانی رشته‌های ترجمه (fa/en).
- **بهبود نمونه‌گیر پروسه و سوکت‌ها** برای هماهنگی با صفحهٔ جدید.
- **تست‌های رگرسیون بیشتر**، از جمله حالت «اجماع IP در برابر یک منبع اشتباه».


---

### English

Version **4.1.1** is a fix/polish release:

- **Process page reworked** — cleaner layout, filtering and selection/scroll behaviour.
- **Exit-IP consensus** — the external IP is now cross-checked across sources, so a single misrouted response can no longer corrupt the reported country/ISP.
- **VPN & DNS-leak checks updated**, along with the remote-panel wiring.
- **GeoIP fixes** and refreshed Persian/English strings.
- **Process sampler and socket attribution** updated to match the new page.
- **More regression tests**, including the IP-consensus-vs-one-bad-source case.
