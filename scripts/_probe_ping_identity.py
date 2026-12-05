"""Probe-identity test for the IP Scanner ping bug.

User report: system IP is 10.10.10.172, but IP Scanner showed ~74 ms for
it — impossible for the machine's own host. This script pings the local
system IP plus a few other LAN targets with BOTH engines (raw socket +
subprocess) to see who really has the elevated latency.
"""
import os
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import psutil

from netmon.icmp import _ICMPEngine, _subprocess_ping_ms, precise_ping

print("== local IPv4 addresses ==")
local_ips = []
for name, addrs in psutil.net_if_addrs().items():
    for a in addrs:
        if a.family == socket.AF_INET:
            local_ips.append(a.address)
            print(f"  {name}: {a.address}")

targets = sorted(set(local_ips)) + ["10.10.10.1", "10.10.10.2",
                                    "10.10.10.254", "8.8.8.8"]
print("\n== ping identity probe (2 samples each) ==")
for tgt in dict.fromkeys(targets):
    raw = [precise_ping(tgt, timeout=1.0) for _ in range(2)]
    sub = [_subprocess_ping_ms(tgt, timeout=1.0) for _ in range(1)]
    raw_s = "/".join("x" if r is None else f"{r:.1f}" for r in raw)
    sub_s = "x" if sub[0] is None else f"{sub[0]:.1f}"
    mark = " <== LOCAL" if tgt in local_ips else ""
    print(f"  {tgt:15s} raw={raw_s:12s} sub={sub_s:8s}{mark}")

print("\n== raw engine availability ==")
print("  raw ICMP available:", _ICMPEngine.available())
