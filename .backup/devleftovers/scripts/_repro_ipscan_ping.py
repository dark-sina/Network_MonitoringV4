"""Reproduce the IP Scanner ping bug against the machine's own IP.

Runs the REAL app4 scanner engine (subnet_scan) on a /29 that contains
the local IP 10.10.10.172, then repeats the scan while a synthetic
background load (concurrent precise_ping workers, like the Ping Monitor
tab running in parallel) hammers the network — the user's exact
scenario. Any RTT > 5 ms for the local IP is the bug.
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app4.scanners import subnet_scan
from netmon.icmp import precise_ping

LOCAL = "10.10.10.172"
CIDR = "10.10.10.168/29"          # .169 - .174, includes .172


def report(tag: str):
    print(f"== subnet_scan({CIDR}) {tag} ==")
    for ev in subnet_scan(CIDR):
        row = ev["row"]
        flag = "  <== LOCAL SYSTEM IP" if row["ip"] == LOCAL else ""
        rtt = "None" if row["rtt"] is None else f"{row['rtt']:.1f} ms"
        print(f"  {row['ip']:16s} online={row['online']!s:5s} rtt={rtt}{flag}")


def background_load(stop: threading.Event, n: int = 32):
    """Mimic other app pings running at the same time (raw sockets)."""
    def worker():
        while not stop.is_set():
            precise_ping("10.10.10.1", timeout=1.0)
            precise_ping(LOCAL, timeout=1.0)
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(n)]
    for th in threads:
        th.start()


report("(idle)")
stop = threading.Event()
background_load(stop)
time.sleep(0.3)
try:
    report("(under 32-worker background ping load)")
finally:
    stop.set()
    time.sleep(0.2)
print("DONE")
