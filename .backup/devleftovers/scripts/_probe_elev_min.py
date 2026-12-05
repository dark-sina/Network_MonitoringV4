"""Minimal elevated probe: write markers at every stage + full traceback."""

import traceback

RES = r"E:\py\NetworkMonitor-4\scripts\_probe_elev_min_out.txt"


def log(msg):
    with open(RES, "a", encoding="utf-8") as fh:
        fh.write(str(msg) + "\n")


try:
    log("STAGE1 imported traceback")
    import ctypes
    log("STAGE2 imported ctypes")
    log("IsUserAnAdmin: %s" % bool(ctypes.windll.shell32.IsUserAnAdmin()))
    import socket
    log("STAGE3 imported socket")
    log("STAGE4 DONE")
except Exception:
    log("CRASH:\n" + traceback.format_exc())
