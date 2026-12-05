"""Diagnostic: is THIS python process running elevated (admin)?

WinError 10013 on the capture socket = raw IP socket requires elevation.
This script prints the process token elevation state, so we can compare
a shell-launched python vs the GUI the user runs.
"""
import ctypes
import os
import sys

IS_ADMIN = False
try:
    IS_ADMIN = bool(ctypes.windll.shell32.IsUserAnAdmin())
except Exception:
    pass

print("python exe:", sys.executable)
print("elevated (admin):", IS_ADMIN)

try:
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_IP)
    s.bind(("10.10.10.172", 0))
    print("raw socket bind: OK (capture would work)")
    s.close()
except OSError as exc:
    print("raw socket bind: FAIL ->", exc)
    print("=> capture needs 'Run as administrator'")
