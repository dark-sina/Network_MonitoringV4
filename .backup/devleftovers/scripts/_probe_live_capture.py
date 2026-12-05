"""Elevated live-capture probe: start CaptureWorker for ~7s, count rows.

Run as administrator. Writes ASCII results to a file the caller reads.
"""
import sys
import time
import threading

RES = r"E:\py\NetworkMonitor-4\scripts\_probe_live_out.txt"


def log(msg):
    with open(RES, "a", encoding="utf-8") as fh:
        fh.write(str(msg) + "\n")


def main():
    open(RES, "w").close()
    sys.path.insert(0, r"E:\py\NetworkMonitor-4")
    from app4.privilege import is_admin
    log("IsUserAnAdmin: %s" % is_admin())
    if not is_admin():
        log("RESULT: FAIL not elevated")
        return

    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QTimer
    from app4.tabs.tab_capture import CaptureWorker

    app = QCoreApplication(sys.argv)
    rows = []
    w = CaptureWorker()
    w.row.connect(lambda r: rows.append(r))
    w.start()

    # generate traffic so the NIC actually has packets to sniff
    import socket
    stop = threading.Event()

    def chatter():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        while not stop.is_set():
            try:
                s.sendto(b"capture-probe-traffic", ("10.10.10.1", 53535))
                s.sendto(b"capture-probe-traffic", ("1.1.1.1", 53535))
            except Exception:
                pass
            time.sleep(0.15)

    threading.Thread(target=chatter, daemon=True).start()

    def finish():
        stop.set()
        w.stop()
        QTimer.singleShot(1500, app.quit)

    QTimer.singleShot(7000, finish)
    app.exec()

    log("rows captured: %d" % len(rows))
    protos = {}
    for r in rows[:400]:
        protos[r[2]] = protos.get(r[2], 0) + 1
    log("proto mix: %s" % protos)
    if rows:
        log("sample row: %s" % (rows[0],))
    log("RESULT: %s" % ("PASS" if len(rows) >= 10 else "FAIL"))


if __name__ == "__main__":
    main()
