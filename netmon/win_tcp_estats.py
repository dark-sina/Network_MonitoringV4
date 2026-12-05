"""
netmon.win_tcp_estats
──────────────────────
Low-level ctypes bindings to iphlpapi.dll used to read *real* per-TCP-
connection byte counters straight from the Windows kernel (used by
NetworkUsageMonitor instead of estimating usage from disk I/O).
Only meaningful on Windows; on other platforms IS_WINDOWS guards keep
this a no-op.
"""
from netmon._base import *

# ─── Windows TCP ESTATS bindings (real per-connection byte counters) ──────
# Used by NetworkUsageMonitor to read ACTUAL bytes sent/received per TCP
# connection straight from the kernel (iphlpapi.dll), instead of estimating
# network usage from disk read/write activity.
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes as _wt

    _iphlpapi = ctypes.WinDLL("iphlpapi.dll")
    _TCP_ESTATS_DATA = 1  # TcpConnectionEstatsData (TCP_ESTATS_TYPE enum)

    class _MIB_TCPROW(ctypes.Structure):
        _fields_ = [
            ("dwState", _wt.DWORD),
            ("dwLocalAddr", _wt.DWORD),
            ("dwLocalPort", _wt.DWORD),
            ("dwRemoteAddr", _wt.DWORD),
            ("dwRemotePort", _wt.DWORD),
        ]

    class _TCP_ESTATS_DATA_RW_v0(ctypes.Structure):
        _fields_ = [("EnableCollection", ctypes.c_ubyte)]

    class _TCP_ESTATS_DATA_ROD_v0(ctypes.Structure):
        _fields_ = [
            ("DataBytesOut", ctypes.c_ulonglong),
            ("DataSegsOut", ctypes.c_ulonglong),
            ("DataBytesIn", ctypes.c_ulonglong),
            ("DataSegsIn", ctypes.c_ulonglong),
            ("SegsOut", ctypes.c_ulonglong),
            ("SegsIn", ctypes.c_ulonglong),
            ("SoftErrors", _wt.ULONG),
            ("SoftErrorReason", _wt.ULONG),
            ("SndUna", _wt.ULONG),
            ("SndNxt", _wt.ULONG),
            ("SndMax", _wt.ULONG),
            ("ThruBytesAcked", ctypes.c_ulonglong),
            ("RcvNxt", _wt.ULONG),
            ("ThruBytesReceived", ctypes.c_ulonglong),
        ]

    try:
        _iphlpapi.SetPerTcpConnectionEStats.argtypes = [
            ctypes.POINTER(_MIB_TCPROW),
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_ubyte),
            _wt.ULONG,
            _wt.ULONG,
            _wt.ULONG,
        ]
        _iphlpapi.SetPerTcpConnectionEStats.restype = _wt.DWORD

        _iphlpapi.GetPerTcpConnectionEStats.argtypes = [
            ctypes.POINTER(_MIB_TCPROW),
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_ubyte),
            _wt.ULONG,
            _wt.ULONG,  # Rw (unused)
            ctypes.POINTER(ctypes.c_ubyte),
            _wt.ULONG,
            _wt.ULONG,  # Ros (unused)
            ctypes.POINTER(ctypes.c_ubyte),
            _wt.ULONG,
            _wt.ULONG,  # Rod (what we want)
        ]
        _iphlpapi.GetPerTcpConnectionEStats.restype = _wt.DWORD
    except Exception:
        log.debug(
            "Could not bind TCP ESTATS functions; per-process network usage will be unavailable."
        )

    def _win_make_tcprow(
        laddr: str, lport: int, raddr: str, rport: int
    ) -> "_MIB_TCPROW":
        row = _MIB_TCPROW()
        row.dwState = 0
        row.dwLocalAddr = struct.unpack("=I", socket.inet_aton(laddr))[0]
        row.dwLocalPort = socket.htons(lport)
        row.dwRemoteAddr = struct.unpack("=I", socket.inet_aton(raddr))[0]
        row.dwRemotePort = socket.htons(rport)
        return row

    def _win_enable_tcp_estats(row: "_MIB_TCPROW") -> None:
        """Ask the kernel to start collecting byte counters for this connection."""
        rw = _TCP_ESTATS_DATA_RW_v0(EnableCollection=1)
        try:
            _iphlpapi.SetPerTcpConnectionEStats(
                ctypes.byref(row),
                _TCP_ESTATS_DATA,
                ctypes.cast(ctypes.byref(rw), ctypes.POINTER(ctypes.c_ubyte)),
                0,
                ctypes.sizeof(rw),
                0,
            )
        except Exception as exc:
            log.debug("SetPerTcpConnectionEStats failed: %s", exc)

    def _win_read_tcp_estats(row: "_MIB_TCPROW"):
        """Returns (bytes_in, bytes_out) for a TCP connection, or None if unavailable."""
        rod = _TCP_ESTATS_DATA_ROD_v0()
        try:
            ret = _iphlpapi.GetPerTcpConnectionEStats(
                ctypes.byref(row),
                _TCP_ESTATS_DATA,
                None,
                0,
                0,
                None,
                0,
                0,
                ctypes.cast(ctypes.byref(rod), ctypes.POINTER(ctypes.c_ubyte)),
                0,
                ctypes.sizeof(rod),
            )
        except Exception as exc:
            log.debug("GetPerTcpConnectionEStats failed: %s", exc)
            return None
        if ret != 0:  # not NO_ERROR (usually ERROR_NOT_FOUND if not yet enabled)
            return None
        return rod.DataBytesIn, rod.DataBytesOut


__all__ = [n for n in list(globals()) if not n.startswith("__")]
