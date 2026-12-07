"""
netmon.icmp
─────────────
Fast, locale-independent ping engine. Prefers raw ICMP sockets
(``_ICMPEngine``) and falls back to the OS ``ping`` subprocess when raw
sockets aren't available (no admin rights, platform restrictions...).
"""
from netmon._base import *

# ─── Raw ICMP Ping Engine (fast, accurate, locale-independent) ────────────
# The previous implementation spawned the OS `ping` command for every single
# probe and parsed its text output with an English-only regex (r"time[=<]").
# That has two real problems:
#   1. Speed/accuracy: spawning a process (~10-50ms overhead) biases every
#      latency reading, and that overhead is added ON TOP of the real RTT.
#   2. Correctness: on any non-English OS locale (e.g. Persian Windows shows
#      "زمان=" / "میلی‌ثانیه" instead of "time=" / "ms"), the regex silently
#      never matches — so no latency is ever extracted, breaking the whole
#      Ping Monitor tab's chart and stats on such systems.
#
# Since this app already elevates to admin/root on startup, we can build and
# send raw ICMP Echo Request packets directly and time the reply ourselves —
# no subprocess, no text parsing, no locale dependency. If raw sockets are
# unavailable for any reason (platform restriction, sandboxing, blocked by a
# security product, ...) this transparently falls back to the old
# subprocess-based approach (with a locale-aware regex list) so the app never
# breaks outright — it just loses some precision.
class _ICMPEngine:
    _ID = os.getpid() & 0xFFFF
    _seq_lock = threading.Lock()
    _seq = 0
    _raw_available: bool | None = None  # cached capability check (checked once)

    @staticmethod
    def _checksum(data: bytes) -> int:
        if len(data) % 2:
            data += b"\x00"
        total = 0
        for i in range(0, len(data), 2):
            total += (data[i] << 8) + data[i + 1]
        total = (total >> 16) + (total & 0xFFFF)
        total += total >> 16
        return ~total & 0xFFFF

    @classmethod
    def _next_seq(cls) -> int:
        with cls._seq_lock:
            cls._seq = (cls._seq + 1) & 0xFFFF
            return cls._seq

    @classmethod
    def _build_packet(cls, seq: int) -> bytes:
        header = struct.pack("!BBHHH", 8, 0, 0, cls._ID, seq)  # type=8 (Echo Request)
        payload = struct.pack("!d", time.perf_counter()) + b"NetMonV3Ping" * 2
        payload = payload[:40]
        chksum = cls._checksum(header + payload)
        header = struct.pack("!BBHHH", 8, 0, chksum, cls._ID, seq)
        return header + payload

    @classmethod
    def available(cls) -> bool:
        """Checks ONCE per process (result is cached) whether a raw ICMP
        socket can even be created here. Callers should not retry this check
        on every ping — if it's unavailable, every call would fail anyway."""
        if cls._raw_available is not None:
            return cls._raw_available
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
            s.close()
            cls._raw_available = True
        except Exception as exc:
            log.debug(
                "Raw ICMP sockets unavailable — falling back to subprocess ping: %s",
                exc,
            )
            cls._raw_available = False
        return cls._raw_available

    @classmethod
    def ping(cls, host: str, timeout: float = 1.0) -> float | None:
        """Sends one raw ICMP Echo Request and returns round-trip time in
        milliseconds, or None on DNS failure / timeout / unreachable."""
        try:
            dest = socket.gethostbyname(host)
        except socket.gaierror:
            return None

        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
            seq = cls._next_seq()
            packet = cls._build_packet(seq)
            t_send = time.perf_counter()
            sock.sendto(packet, (dest, 0))

            deadline = t_send + timeout
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    return None
                sock.settimeout(remaining)
                try:
                    reply, _addr = sock.recvfrom(1024)
                except (socket.timeout, OSError):
                    return None
                t_recv = time.perf_counter()

                if len(reply) < 20:
                    continue
                ip_header_len = (reply[0] & 0x0F) * 4
                icmp_seg = reply[ip_header_len : ip_header_len + 8]
                if len(icmp_seg) < 8:
                    continue
                icmp_type, _code, _chk, r_id, r_seq = struct.unpack("!BBHHH", icmp_seg)
                # Ignore anything that isn't OUR reply (other ICMP traffic on
                # the host, delayed replies to an earlier/expired request,
                # error types like destination-unreachable, etc.) and keep
                # listening until our own reply arrives or time runs out.
                if icmp_type == 0 and r_id == cls._ID and r_seq == seq:
                    return (t_recv - t_send) * 1000.0
        except Exception as exc:
            log.debug("Raw ICMP ping to %s failed: %s", host, exc)
            return None
        finally:
            if sock is not None:
                sock.close()


def _subprocess_ping_ms(host: str, timeout: float = 1.5) -> float | None:
    """Fallback path used only when raw ICMP sockets are unavailable in this
    environment. Spawns the OS `ping` command. The regex list covers several
    common locales; if the command succeeds but no known pattern matches
    (an untranslated locale we don't recognize), the subprocess's own
    wall-clock time is returned as a rough estimate rather than reporting a
    false timeout — imprecise, but still better than silently showing
    nothing on the chart."""
    try:
        if IS_WINDOWS:
            cmd = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), host]
        else:
            cmd = ["ping", "-c", "1", "-W", str(max(1, int(timeout))), host]

        t0 = time.perf_counter()
        out = subprocess.check_output(
            cmd,
            stderr=subprocess.STDOUT,
            timeout=timeout + 1.0,
            creationflags=CREATION_FLAGS,
        ).decode("utf-8", errors="ignore")
        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        for pattern in (
            r"time[=<]\s*(\d+(?:\.\d+)?)",  # English
            r"temps[=<]\s*(\d+(?:\.\d+)?)",  # French
            r"zeit[=<]\s*(\d+(?:\.\d+)?)",  # German
            r"tiempo[=<]\s*(\d+(?:\.\d+)?)",  # Spanish
            r"=\s*(\d+(?:\.\d+)?)\s*ms",  # generic "=NN ms" (many locales keep the "ms" unit)
        ):
            m = re.search(pattern, out, re.IGNORECASE)
            if m:
                return float(m.group(1))

        lowered = out.lower()
        if ("unreachable" not in lowered and "timed out" not in lowered
                and "failure" not in lowered and "error" not in lowered):
            # Command exited 0 and doesn't look like a failure message, but we
            # couldn't parse a number — use elapsed subprocess time as a
            # rough, imprecise fallback instead of reporting a false timeout.
            return elapsed_ms
        return None
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return None
    except Exception as exc:
        log.debug("subprocess ping %s failed: %s", host, exc)
        return None


def precise_ping(host: str, timeout: float = 1.0) -> float | None:
    """
    Best available ping implementation. Prefers the Windows kernel ICMP
    API (IcmpSendEcho — the same engine `ping.exe` uses; the OS itself
    measures the RTT, so Python/GIL scheduling stalls can't inflate the
    reading). Falls back to the raw-ICMP socket engine next, and to
    spawning the OS ping command when neither is available. Returns
    latency in milliseconds, or None on timeout/failure.
    """
    log.debug("precise_ping(%s, %s) enter", host, timeout)
    if IS_WINDOWS:
        ms = _IcmpApi.ping(host, timeout)          # GIL-immune, no admin
        if ms is not None:
            return ms
    if _ICMPEngine.available():
        return _ICMPEngine.ping(host, timeout)
    return _subprocess_ping_ms(host, timeout)


# ─── Windows kernel ICMP (iphlpapi.IcmpSendEcho) ─────────────────────────────
# The raw-socket engine times the reply from Python, so any GIL contention
# (e.g. a 64-thread subnet scan while the UI thread runs) delays the recv
# timestamp and inflates readings — a 0.3 ms LAN hop was reported as 25-90 ms
# inside the app while OS ping showed 0 ms. IcmpSendEcho blocks in the kernel
# until the reply arrives (or the timeout elapses) and reports the RTT itself,
# which makes the measurement immune to Python scheduling and locale — and it
# needs no elevation (unlike raw sockets, which do on Windows).
class _IcmpApi:
    """Thin ctypes wrapper around iphlpapi's synchronous IcmpSendEcho."""
    _lib = None
    _lib_tried = False
    _lock = threading.Lock()

    @classmethod
    def _load(cls):
        if cls._lib is None and not cls._lib_tried:
            with cls._lock:
                if not cls._lib_tried:
                    cls._lib_tried = True
                    try:
                        import ctypes
                        cls._lib = ctypes.WinDLL("iphlpapi",
                                                 use_last_error=True)
                        # 64-bit-safe prototypes (default int restype would
                        # truncate the IcmpCreateFile HANDLE).
                        cls._lib.IcmpCreateFile.restype = ctypes.c_void_p
                        cls._lib.IcmpCreateFile.argtypes = []
                        cls._lib.IcmpSendEcho.restype = ctypes.c_uint32
                        cls._lib.IcmpSendEcho.argtypes = [
                            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
                            ctypes.c_uint16, ctypes.c_void_p, ctypes.c_void_p,
                            ctypes.c_uint32, ctypes.c_uint32]
                        cls._lib.IcmpCloseHandle.restype = ctypes.c_int
                        cls._lib.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
                    except Exception:
                        cls._lib = False
        return cls._lib or None

    @classmethod
    def ping(cls, host: str, timeout: float = 1.0) -> float | None:
        lib = cls._load()
        if lib is None:
            log.debug("IcmpApi(%s): iphlpapi unavailable", host)
            return None
        import ctypes

        # IcmpSendEcho takes the destination as an IP4Addr in NETWORK byte
        # order — the value must re-read as a.b.c.d from little-endian
        # memory, hence the "<I" unpack (int(IPv4Address(...)) is host
        # order and would silently ping the octet-reversed address!).
        # Numeric literals skip the resolver entirely — the subnet scanner
        # only ever passes IPs, and gethostbyname is the one call here that
        # could hiccup under GIL pressure and drop the call to a fallback.
        try:
            ip = host
            try:
                packed = socket.inet_aton(host)
            except OSError:
                packed = socket.inet_aton(socket.gethostbyname(host))
            addr = struct.unpack("<I", packed)[0]
        except Exception as exc:
            log.debug("IcmpSendEcho resolve(%r) failed: %s", host, exc)
            return None

        class _IP_OPTION_INFORMATION(ctypes.Structure):
            _fields_ = [("Ttl", ctypes.c_ubyte), ("Tos", ctypes.c_ubyte),
                        ("Flags", ctypes.c_ubyte), ("OptionsSize", ctypes.c_ubyte),
                        ("OptionsData", ctypes.c_void_p)]

        class _ICMP_ECHO_REPLY(ctypes.Structure):
            class _u(ctypes.Union):
                _fields_ = [("ToS", ctypes.c_ubyte),
                            ("Flags", ctypes.c_ubyte),
                            ("Options", _IP_OPTION_INFORMATION)]
            _fields_ = [("Address", ctypes.c_uint32),
                        ("Status", ctypes.c_uint32),
                        ("RoundTripTime", ctypes.c_uint32),
                        ("DataSize", ctypes.c_uint32),
                        ("Reserved", ctypes.c_uint32),
                        ("u", _u),
                        ("Data", ctypes.c_void_p)]

        payload = b"NetMonV4Ping" * 2
        reply_size = ctypes.sizeof(_ICMP_ECHO_REPLY) + len(payload) + 8
        timeout_ms = int(max(500, timeout * 1000))

        # Occasionally IcmpSendEcho raises a transient access violation
        # (os error 998) inside the kernel call — retrying with a fresh
        # handle succeeds. IP_REQ_TIMED_OUT (11010) is a genuine timeout,
        # not a crash, and is NOT retried.
        for attempt in range(3):
            handle = None
            try:
                buf = ctypes.create_string_buffer(reply_size)
                reply = _ICMP_ECHO_REPLY.from_buffer(buf)
                handle = lib.IcmpCreateFile()
                n = lib.IcmpSendEcho(handle, addr, payload, len(payload),
                                     None, buf, reply_size, timeout_ms)
                if n == 0:
                    err = ctypes.get_last_error()
                    if err == 11010:         # IP_REQ_TIMED_OUT: real timeout
                        log.debug("IcmpSendEcho(%s): timeout", host)
                        return None
                    log.debug("IcmpSendEcho(%s): attempt %d err=%s",
                              host, attempt + 1, err)
                    continue                 # transient -> retry fresh handle
                if reply.Status != 0:        # != IP_SUCCESS
                    log.debug("IcmpSendEcho(%s): status=%s", host,
                              reply.Status)
                    return None
                return float(reply.RoundTripTime) or 0.01
            except Exception as exc:
                log.debug("IcmpSendEcho(%s): attempt %d failed: %s",
                          host, attempt + 1, exc)
                if "access violation" not in str(exc).lower() \
                        and "998" not in str(exc):
                    return None
            finally:
                if handle is not None:
                    try:
                        lib.IcmpCloseHandle(handle)
                    except Exception:
                        pass
        log.debug("IcmpApi(%s): giving up after retries", host)
        return None
        return None


def signal_quality(pct: int) -> str:
    """Return WiFi signal quality label."""
    if pct >= 80:
        return "Excellent"
    if pct >= 60:
        return "Good"
    if pct >= 40:
        return "Fair"
    if pct >= 20:
        return "Weak"
    return "Poor"


__all__ = [n for n in list(globals()) if not n.startswith("__")]
