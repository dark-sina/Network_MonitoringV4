"""Full-UI regression check for the IP Scanner (after ping fix).

Drives the real IP Scanner tab in the real app window on the /29 that
contains the local system IP 10.10.10.172 and asserts:
  * the local IP appears exactly once, online, with the hostname
  * its RTT stays under 5 ms (any ~70ms+ reading on this LAN = bug)
  * no other host in the range shows a LAN-scale RTT (>3 ms)
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4.main_window import MainWindow

LOCAL_IP = "10.10.10.172"
CIDR = "10.10.10.168/29"

app = QApplication(sys.argv)
st = sm.load_settings()
st["onboarding_done"] = True
st["_restricted"] = False         # full mode for admin-only tabs
win = MainWindow(st)
win.show()
win._nav(win.NAV_KEYS.index("nav_ipscan"))                       # IP Scanner page
app.processEvents()

tab = win.pages.widget(win.NAV_KEYS.index("nav_ipscan"))
tab.range_input.setText(CIDR)
tab._start()
for _ in range(400):
    app.processEvents()
    time.sleep(0.05)
    if tab._worker and not tab._worker.isRunning():
        break
app.processEvents()

rows = []
for r in range(tab.table.rowCount()):
    rows.append([tab.table.item(r, c).text() for c in range(3)])
print("TABLE ROWS:", rows)

ok = True
local = [x for x in rows if x[0] == LOCAL_IP]
if len(local) != 1:
    print(f"FAIL: expected exactly 1 row for {LOCAL_IP}, got {len(local)}")
    ok = False
else:
    ip, host, rtt = local[0]
    if not host or host == "—":
        print(f"FAIL: local row has no reverse-DNS hostname: {local[0]}")
        ok = False
    try:
        ms = float(rtt)
    except ValueError:
        print(f"FAIL: local row RTT not a number: {local[0]}")
        ok = False
    else:
        if ms >= 5.0:
            print(f"FAIL: local RTT {ms} ms — LAN reading should be < 5 ms")
            ok = False
        else:
            print(f"OK: local RTT {ms} ms (< 5 ms)")
others = [x for x in rows if x[0] != LOCAL_IP and x[2] not in ("", "—")]
for ip, host, rtt in others:
    if float(rtt) > 3.0:
        print(f"FAIL: non-local host {ip} shows LAN-scale RTT {rtt} ms")
        ok = False
print("IPSCAN_PING", "PASS" if ok else "FAIL")
win._really_quit = True
win.close()
sys.exit(0 if ok else 1)
