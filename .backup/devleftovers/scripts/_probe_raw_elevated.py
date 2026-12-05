"""Elevated probe: does a raw IP socket bind+RCVALL actually succeed?

Run as administrator (via request_elevation). Answers:
  1. IsUserAnAdmin() inside an elevated python
  2. bind on the primary outbound IP + SIO_RCVALL -> works?
  3. bind on 0.0.0.0 + SIO_RCVALL   -> which error? (expected 10013)
Prints ASCII-only so cp1252 consoles are happy.
"""
import ctypes
import socket
import sys


def _out(msg):
    """Print AND append to a file so the non-elevated caller can read it."""
    print(msg)
    try:
        with open(r"E:\py\NetworkMonitor-4\scripts\_probe_raw_result.txt",
                  "a", encoding="utf-8") as fh:
            fh.write(str(msg) + "\n")
    except Exception:
        pass


def main():
    try:
        open(r"E:\py\NetworkMonitor-4\scripts\_probe_raw_result.txt",
             "w").close()
    except Exception:
        pass
    elevated = bool(ctypes.windll.shell32.IsUserAnAdmin())
    _out("IsUserAnAdmin: %s" % elevated)
    if not elevated:
        _out("RESULT: NOT ELEVATED - probe invalid")
        return

    ip = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("1.1.1.1", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception as exc:
        _out("outbound ip probe failed: %s" % exc)
    _out("primary outbound IP: %s" % ip)

    # Case 1: bind specific IP (the v4/v3 way)
    if ip:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_RAW,
                                 socket.IPPROTO_IP)
            sock.bind((ip, 0))
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_HDRINCL, 1)
            sock.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
            sock.settimeout(1.0)
            try:
                data, _ = sock.recvfrom(65535)
                _out("SPECIFIC-IP bind OK, got %d bytes" % len(data))
            except socket.timeout:
                _out("SPECIFIC-IP bind OK, no packet in 1s (fine)")
            sock.close()
        except OSError as exc:
            _out("SPECIFIC-IP bind FAILED: %s" % exc)

    # Case 2: bind 0.0.0.0 (should fail even elevated)
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_RAW,
                             socket.IPPROTO_IP)
        sock.bind(("0.0.0.0", 0))
        sock.ioctl(socket.SIO_RCVALL, socket.RCVALL_ON)
        _out("WILDCARD bind OK (unexpected)")
        sock.close()
    except OSError as exc:
        _out("WILDCARD bind FAILED (expected): %s" % exc)

    _out("RESULT: PROBE DONE")


if __name__ == "__main__":
    sys.exit(main())
