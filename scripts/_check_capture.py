"""Capture tab regression check (offline-safe).

On a non-elevated Windows process (what CI/shells are), assert:
  * _is_elevated() correctly reports False
  * _bind_host() returns the primary LAN IP (not 0.0.0.0, not 127.*)
  * a started worker emits the ERR_ADMIN row and stops cleanly
    (this is exactly the path that used to crash with WinError 10013)
  * the tab shows the admin-required message and resets the button
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ok = True


def fail(msg):
    global ok
    ok = False
    print("FAIL:", msg)


from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4.main_window import MainWindow
from app4.tabs.tab_capture import CaptureWorker

# ── 0) parser: bare-IP datagram (Windows SIO_RCVALL) AND Ethernet frame ──
import socket as _sock
import struct as _struct


def _synth_tcp(bare=True, sport=51111, dport=443, flags=0x12):
    """Build a TCP packet: bare IPv4 (Windows) or Ethernet-framed (Linux)."""
    tcp = _struct.pack("!HHIIBBHHH", sport, dport, 1, 1, (5 << 4), flags,
                       8192, 0, 0)
    ihl_b = 0x45                      # version=4, IHL=5
    total = 20 + len(tcp)
    ip = _struct.pack("!BBHHHBBH4s4s", ihl_b, 0, total, 1, 0, 64, 6, 0,
                      _sock.inet_aton("10.10.10.172"),
                      _sock.inet_aton("93.184.216.34"))
    return ip + tcp if bare else b"\xaa\xbb\xcc\xdd\xee\xff" \
        + b"\x11\x22\x33\x44\x55\x66" + b"\x08\x00" + ip + tcp


r = CaptureWorker._parse(_synth_tcp(bare=True))
if not r or r[0] != "TCP" or r[1] != "10.10.10.172" or r[3] != "93.184.216.34" \
        or r[2] != 51111 or r[4] != 443:
    fail(f"bare-IP TCP parse wrong: {r!r}")
else:
    print("OK: bare-IP datagram (Windows) parses:", r[6])

r2 = CaptureWorker._parse(_synth_tcp(bare=False))
if not r2 or r2[0] != "TCP" or r2[1] != "10.10.10.172":
    fail(f"ethernet-framed TCP parse wrong: {r2!r}")
else:
    print("OK: Ethernet frame (Linux) parses")

# UDP/DNS (bare, Windows-style)
udp = _struct.pack("!HHHH", 5353, 53, 12, 0) + b"\x00\x01\x01\x00\x00\x01\x00\x00"
ipu = _struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(udp), 1, 0, 64, 17,
                   0, _sock.inet_aton("10.10.10.172"),
                   _sock.inet_aton("10.10.10.1")) + udp
ru = CaptureWorker._parse(ipu)
if not ru or ru[0] != "DNS" or ru[4] != 53:
    fail(f"bare-IP DNS parse wrong: {ru!r}")
else:
    print("OK: bare-IP UDP/DNS parses")

# ICMP echo request (bare)
icmp = bytes([8, 0, 0, 0]) + b"\x00\x01\x00\x01"
ici = _struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(icmp), 1, 0, 64, 1,
                   0, _sock.inet_aton("10.10.10.1"),
                   _sock.inet_aton("10.10.10.172")) + icmp
ri = CaptureWorker._parse(ici)
if not ri or ri[0] != "ICMP" or "Echo Request" not in ri[6]:
    fail(f"bare-IP ICMP parse wrong: {ri!r}")
else:
    print("OK: bare-IP ICMP parses:", ri[6])

# garbage / IPv6 bare must be dropped, not crash
if CaptureWorker._parse(bytes(20)) is not None:
    fail("zeroed payload should be dropped")
if CaptureWorker._parse(b"\x60\x00\x00\x00" + bytes(40)) is not None:
    fail("bare IPv6 should be dropped")
print("OK: garbage/IPv6 dropped cleanly")

app = QApplication(sys.argv)
st = sm.load_settings()
st["onboarding_done"] = True
st["_restricted"] = False         # full mode for admin-only tabs
win = MainWindow(st)
win.show()
win._nav(win.NAV_KEYS.index("nav_capture"))                      # Capture page
app.processEvents()
tab = win.pages.widget(win.NAV_KEYS.index("nav_capture"))

# 1) elevation detection
elev = CaptureWorker._is_elevated()
print(f"process elevated: {elev}")
if elev:
    print("NOTE: running elevated — ERR_ADMIN path can't be exercised here")

# 2) bind host sanity
host = CaptureWorker._bind_host()
print(f"bind host: {host}")
if host == "0.0.0.0" or host.startswith("127.") or host.startswith("169.254."):
    fail(f"bad bind host: {host}")

# 3) ERR_ADMIN path (only meaningful when not elevated)
if not elev:
    rows = []
    w = CaptureWorker()
    w.row.connect(lambda r: rows.append(r))
    w.start()
    deadline = time.time() + 10
    while time.time() < deadline and not rows:
        app.processEvents()
        time.sleep(0.05)
    if not rows:
        fail("worker emitted nothing (expected ERR_ADMIN row)")
    elif rows[0][2] != "ERR_ADMIN":
        fail(f"expected ERR_ADMIN row, got {rows[0][2]!r}")
    else:
        print("OK: non-elevated start now yields a clean ERR_ADMIN signal")
    deadline = time.time() + 5
    while time.time() < deadline and w.isRunning():
        app.processEvents()
        time.sleep(0.05)
    if w.isRunning():
        fail("worker thread still running after ERR_ADMIN")
    else:
        print("OK: worker thread exited cleanly (no 10013 crash)")

# 4) tab UI messaging
tab._on_row(["", "", "ERR_ADMIN", "", "", "", "", "", ""])
status = tab.status.text()
print("status shows error:", "\u274c" in status, "| len:", len(status))
if "❌" not in status:
    fail("status does not show the error")
if not tab.start_btn.text().startswith("▶"):
    fail("start button not reset after ERR_ADMIN")
else:
    print("OK: button reset to Start state")

win._really_quit = True
win.close()
print("CAPTURE", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
