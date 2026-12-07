"""
netmon.helpers
────────────────
Small stateless formatting helpers (byte/speed formatting, local IP
lookup) used all over the UI layer.
"""
from netmon._base import *

# ─── Helpers ──────────────────────────────────────────────────────────────
def fmt_bytes(b: float) -> str:
    """Convert bytes to human-readable string."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} PB"


def fmt_speed(b_per_sec: float) -> str:
    """Convert bytes/sec to human-readable speed string."""
    if b_per_sec < 1024:
        return f"{b_per_sec:.1f} B/s"
    kb_per_sec = b_per_sec / 1024
    if kb_per_sec < 1024:
        return f"{kb_per_sec:.1f} KB/s"
    mb_per_sec = kb_per_sec / 1024
    return f"{mb_per_sec:.2f} MB/s"


def local_ip() -> str:
    """Return the machine's outbound local IP address."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("1.1.1.1", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "Disconnected"


__all__ = [n for n in list(globals()) if not n.startswith("__")]
