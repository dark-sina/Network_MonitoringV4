"""
netmon.win_boost
───────────────────
Windows-only system tuning helpers used by the Game Boost tab: power
plan switching, working-set (RAM) trimming, per-process I/O priority,
plus the cross-platform DNS cache flush.
"""
from netmon._base import *
from netmon.data_tables import *

# ─── Windows system boost helpers (Power Plan / RAM / I/O Priority) ───────
if IS_WINDOWS:
    from ctypes import wintypes

    _win_psapi = ctypes.WinDLL("psapi")
    _win_ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
    _PROCESS_SET_QUOTA = 0x0100
    _PROCESS_QUERY_INFORMATION = 0x0400
    _PROCESS_SET_INFORMATION = 0x0200
    _PROCESS_IO_PRIORITY = 33        # PROCESSINFOCLASS.ProcessIoPriority
    # Real IO_PRIORITY_HINT values. The old table mapped "Low" to 0 (VeryLow)
    # and had no entry for Critical.
    _IO_PRIORITY_HINT = {
        "VeryLow": 0,
        "Low": 1,
        "Normal": 2,
        "High": 3,
        "Critical": 4,
    }
    # Prototypes matter here: an un-prototyped WinDLL call passes the HANDLE as
    # a 32-bit int, and NtSetInformationProcess then quietly fails.
    _win_ntdll.NtSetInformationProcess.argtypes = [
        wintypes.HANDLE,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
    ]
    _win_ntdll.NtSetInformationProcess.restype = ctypes.c_long
    _win_ntdll.NtQueryInformationProcess.argtypes = [
        wintypes.HANDLE,
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.POINTER(ctypes.c_ulong),
    ]
    _win_ntdll.NtQueryInformationProcess.restype = ctypes.c_long
    _win_psapi.EmptyWorkingSet.argtypes = [wintypes.HANDLE]
    _win_psapi.EmptyWorkingSet.restype = wintypes.BOOL

    _ntstatus_text = {
        0xC0000061: "privilege not held (needs administrator)",
        0xC0000005: "access denied",
        0xC0000008: "invalid process handle",
        0xC000000D: "invalid parameter",
        0xC0000004: "information class not supported",
        0xC000007A: "process is protected by the system",
    }
    _last_io_error = ""
    _increase_priority_privilege = None   # cached: enabled? (None = not tried)

    def win_list_power_plans() -> dict[str, str]:
        """Return {plan_name: guid} from powercfg /list."""
        plans: dict[str, str] = {}
        try:
            out = subprocess.check_output(
                ["powercfg", "/list"],
                stderr=subprocess.DEVNULL,
                timeout=8,
                creationflags=CREATION_FLAGS,
                text=True,
            )
            for line in out.splitlines():
                m = re.search(
                    r"Power Scheme GUID:\s*([a-f0-9-]+)\s*(?:\((.+)\))?",
                    line,
                    re.I,
                )
                if m:
                    guid = m.group(1)
                    name = (m.group(2) or guid).strip()
                    plans[name] = guid
        except Exception as exc:
            log.debug("win_list_power_plans failed: %s", exc)
        return plans

    def win_get_active_power_plan() -> tuple[str | None, str | None]:
        """Return (guid, name) of the active power scheme."""
        try:
            out = subprocess.check_output(
                ["powercfg", "/getactivescheme"],
                stderr=subprocess.DEVNULL,
                timeout=8,
                creationflags=CREATION_FLAGS,
                text=True,
            )
            m = re.search(
                r"Power Scheme GUID:\s*([a-f0-9-]+)\s*(?:\((.+)\))?",
                out,
                re.I,
            )
            if m:
                return m.group(1), (m.group(2) or "").strip()
        except Exception as exc:
            log.debug("win_get_active_power_plan failed: %s", exc)
        return None, None

    def win_set_power_plan(plan_name_or_guid: str) -> bool:
        guid = POWER_PLAN_GUIDS.get(plan_name_or_guid, plan_name_or_guid)
        plans = win_list_power_plans()
        if guid not in plans.values():
            for name, pguid in plans.items():
                if plan_name_or_guid.lower() in name.lower():
                    guid = pguid
                    break
        try:
            res = subprocess.run(
                ["powercfg", "/setactive", guid],
                capture_output=True,
                text=True,
                timeout=8,
                creationflags=CREATION_FLAGS,
                check=False,
            )
            return res.returncode == 0
        except Exception as exc:
            log.debug("win_set_power_plan failed: %s", exc)
            return False

    def win_trim_working_sets() -> int:
        """Empty working sets for accessible processes. Returns count trimmed."""
        trimmed = 0
        for proc in psutil.process_iter(["pid"]):
            try:
                handle = _kernel32.OpenProcess(
                    _PROCESS_QUERY_INFORMATION | _PROCESS_SET_QUOTA,
                    False,
                    proc.info["pid"],
                )
                if handle:
                    if _win_psapi.EmptyWorkingSet(handle):
                        trimmed += 1
                    _kernel32.CloseHandle(handle)
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                continue
        return trimmed

    def win_enable_increase_priority_privilege() -> bool:
        """Enable SeIncreaseBasePriorityPrivilege in our own token.

        Windows refuses to raise a process ABOVE normal I/O or CPU priority
        without this privilege: NtSetInformationProcess answers
        STATUS_PRIVILEGE_NOT_HELD (0xC0000061) and the change silently does
        nothing — which is exactly why "High" never applied before.

        Subtle trap: AdjustTokenPrivileges returns success even when nothing
        was assigned; only GetLastError() tells the truth
        (ERROR_NOT_ALL_ASSIGNED = 1300 when the token does not hold it).
        """
        global _increase_priority_privilege
        if _increase_priority_privilege is not None:
            return _increase_priority_privilege
        result = False
        try:
            advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

            class _LUID(ctypes.Structure):
                _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

            class _LUID_AND_ATTRIBUTES(ctypes.Structure):
                _fields_ = [("Luid", _LUID), ("Attributes", wintypes.DWORD)]

            class _TOKEN_PRIVILEGES(ctypes.Structure):
                _fields_ = [
                    ("PrivilegeCount", wintypes.DWORD),
                    ("Privileges", _LUID_AND_ATTRIBUTES * 1),
                ]

            token_adjust, token_query, enabled = 0x0020, 0x0008, 0x00000002
            _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            advapi32.OpenProcessToken.argtypes = [
                wintypes.HANDLE,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.HANDLE),
            ]
            advapi32.OpenProcessToken.restype = wintypes.BOOL
            advapi32.LookupPrivilegeValueA.argtypes = [
                wintypes.LPCSTR,
                wintypes.LPCSTR,
                ctypes.POINTER(_LUID),
            ]
            advapi32.LookupPrivilegeValueA.restype = wintypes.BOOL
            advapi32.AdjustTokenPrivileges.argtypes = [
                wintypes.HANDLE,
                wintypes.BOOL,
                ctypes.POINTER(_TOKEN_PRIVILEGES),
                wintypes.DWORD,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            advapi32.AdjustTokenPrivileges.restype = wintypes.BOOL

            token = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(
                _kernel32.GetCurrentProcess(),
                token_adjust | token_query,
                ctypes.byref(token),
            ):
                log.debug("OpenProcessToken failed: %s", ctypes.get_last_error())
                _increase_priority_privilege = False
                return False
            try:
                luid = _LUID()
                if not advapi32.LookupPrivilegeValueA(
                    None,
                    b"SeIncreaseBasePriorityPrivilege",
                    ctypes.byref(luid),
                ):
                    _increase_priority_privilege = False
                    return False
                state = _TOKEN_PRIVILEGES()
                state.PrivilegeCount = 1
                state.Privileges[0].Luid = luid
                state.Privileges[0].Attributes = enabled
                ctypes.set_last_error(0)
                ok = advapi32.AdjustTokenPrivileges(
                    token, False, ctypes.byref(state), 0, None, None
                )
                # 1300 (ERROR_NOT_ALL_ASSIGNED) means the token never held it.
                result = bool(ok) and ctypes.get_last_error() == 0
                if not result:
                    log.debug(
                        "SeIncreaseBasePriorityPrivilege not available "
                        "(AdjustTokenPrivileges error %s)",
                        ctypes.get_last_error(),
                    )
            finally:
                _kernel32.CloseHandle(token)
        except Exception as exc:
            log.debug("could not enable SeIncreaseBasePriorityPrivilege: %s", exc)
            result = False
        _increase_priority_privilege = result
        return result

    def win_io_priority_error() -> str:
        """Why the last win_set_io_priority() failed ("" when it worked).
        Shown to the user instead of a bare "failed"."""
        return _last_io_error

    def _win_query_io_priority(handle) -> "int | None":
        """Read back the process's current I/O priority."""
        try:
            value = ctypes.c_ulong(0)
            returned = ctypes.c_ulong(0)
            status = _win_ntdll.NtQueryInformationProcess(
                handle,
                _PROCESS_IO_PRIORITY,
                ctypes.byref(value),
                ctypes.sizeof(value),
                ctypes.byref(returned),
            )
            return value.value if status == 0 else None
        except Exception:
            return None

    def win_set_io_priority(pid: int, level: str = "High") -> bool:
        """Set a process's I/O priority. True only when the value really
        changed (it is read back afterwards, because Windows happily reports
        success while clamping or ignoring the request)."""
        global _last_io_error
        _last_io_error = ""
        hint = _IO_PRIORITY_HINT.get(level, 2)
        # Raising above normal needs the privilege; lowering/equal does not.
        if hint > 2 and not win_enable_increase_priority_privilege():
            _last_io_error = (
                "administrator rights are required to raise I/O priority "
                "above normal"
            )
        handle = _kernel32.OpenProcess(
            _PROCESS_QUERY_INFORMATION | _PROCESS_SET_INFORMATION, False, pid
        )
        if not handle:
            _last_io_error = f"could not open process {pid} (error {ctypes.get_last_error()})"
            return False
        try:
            prio = ctypes.c_ulong(hint)
            status = _win_ntdll.NtSetInformationProcess(
                handle,
                _PROCESS_IO_PRIORITY,
                ctypes.byref(prio),
                ctypes.sizeof(prio),
            )
            if status != 0:
                code = status & 0xFFFFFFFF
                _last_io_error = _ntstatus_text.get(code, f"NTSTATUS 0x{code:08X}")
                log.debug(
                    "win_set_io_priority pid=%s level=%s refused: %s",
                    pid,
                    level,
                    _last_io_error,
                )
                return False
            current = _win_query_io_priority(handle)
            if current is not None and current != hint:
                _last_io_error = f"Windows kept priority {current} instead of {hint}"
                return False
            return True
        except Exception as exc:
            log.debug("win_set_io_priority pid=%s failed: %s", pid, exc)
            _last_io_error = str(exc)
            return False
        finally:
            _kernel32.CloseHandle(handle)

    def win_get_io_priority(pid: int) -> "int | None":
        """Read a process's current I/O priority (for the UI / verification)."""
        handle = _kernel32.OpenProcess(_PROCESS_QUERY_INFORMATION, False, pid)
        if not handle:
            return None
        try:
            return _win_query_io_priority(handle)
        finally:
            _kernel32.CloseHandle(handle)

    _kernel32.ProcessIdToSessionId.argtypes = [
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.ProcessIdToSessionId.restype = wintypes.BOOL

    def win_process_session_id(pid: int) -> "int | None":
        """Windows logon session a process belongs to (0 = services).

        This is the reliable way to tell a program the user is looking at
        apart from a background service: services and driver helpers run in
        session 0, every interactive application shares the user's session.
        Names/owners alone missed services whose owner cannot be read.
        """
        try:
            session = wintypes.DWORD(0)
            if _kernel32.ProcessIdToSessionId(
                wintypes.DWORD(pid), ctypes.byref(session)
            ):
                return int(session.value)
        except Exception as exc:
            log.debug("session id for pid %s: %s", pid, exc)
        return None

    def win_current_session_id() -> "int | None":
        return win_process_session_id(os.getpid())

    def win_io_priority_name(value: "int | None") -> str:
        """Readable name for an IO_PRIORITY_HINT value ("?" when unknown)."""
        if value is None:
            return "?"
        for name, hint in _IO_PRIORITY_HINT.items():
            if hint == value:
                return name
        return f"#{value}"

    # ─── Which processes are Windows services? (ask the SCM) ───────────────
    _SC_MANAGER_ENUMERATE_SERVICE = 0x0004
    _SERVICE_WIN32 = 0x00000030
    _SERVICE_STATE_ALL = 0x00000003
    _SC_ENUM_PROCESS_INFO = 0
    _ERROR_MORE_DATA = 234

    class _SERVICE_STATUS_PROCESS(ctypes.Structure):
        _fields_ = [
            ("dwServiceType", wintypes.DWORD),
            ("dwCurrentState", wintypes.DWORD),
            ("dwControlsAccepted", wintypes.DWORD),
            ("dwWin32ExitCode", wintypes.DWORD),
            ("dwServiceSpecificExitCode", wintypes.DWORD),
            ("dwCheckPoint", wintypes.DWORD),
            ("dwWaitHint", wintypes.DWORD),
            ("dwProcessId", wintypes.DWORD),
            ("dwServiceFlags", wintypes.DWORD),
        ]

    class _ENUM_SERVICE_STATUS_PROCESS(ctypes.Structure):
        _fields_ = [
            ("lpServiceName", wintypes.LPWSTR),
            ("lpDisplayName", wintypes.LPWSTR),
            ("ServiceStatusProcess", _SERVICE_STATUS_PROCESS),
        ]

    def win_service_pids() -> set[int]:
        """Process IDs that belong to a Windows service (empty if unknown).

        Name/owner heuristics are not enough to keep services out of a
        "running applications" list: plenty of them run inside the user's
        session and refuse to reveal their owner, and an unreadable owner used
        to read as "a user application" (ArmouryCrate.Service, MsMpEng,
        nvcontainer, lmgrd, the ASUS helper fleet… all ended up in the list).
        The Service Control Manager knows exactly which processes these are.
        """
        pids: set[int] = set()
        try:
            advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
            advapi32.OpenSCManagerW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.LPCWSTR,
                wintypes.DWORD,
            ]
            advapi32.OpenSCManagerW.restype = wintypes.HANDLE
            advapi32.EnumServicesStatusExW.argtypes = [
                wintypes.HANDLE,
                ctypes.c_int,
                wintypes.DWORD,
                wintypes.DWORD,
                ctypes.c_void_p,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
                ctypes.POINTER(wintypes.DWORD),
                wintypes.LPCWSTR,
            ]
            advapi32.EnumServicesStatusExW.restype = wintypes.BOOL
            advapi32.CloseServiceHandle.argtypes = [wintypes.HANDLE]

            scm = advapi32.OpenSCManagerW(
                None, None, _SC_MANAGER_ENUMERATE_SERVICE
            )
            if not scm:
                return pids
            try:
                size = 64 * 1024
                for _attempt in range(4):
                    buffer = ctypes.create_string_buffer(size)
                    needed = wintypes.DWORD(0)
                    returned = wintypes.DWORD(0)
                    resume = wintypes.DWORD(0)
                    ok = advapi32.EnumServicesStatusExW(
                        scm,
                        _SC_ENUM_PROCESS_INFO,
                        _SERVICE_WIN32,
                        _SERVICE_STATE_ALL,
                        buffer,
                        size,
                        ctypes.byref(needed),
                        ctypes.byref(returned),
                        ctypes.byref(resume),
                        None,
                    )
                    if not ok:
                        if ctypes.get_last_error() == _ERROR_MORE_DATA:
                            size = max(size, needed.value) + 4096
                            continue
                        break
                    array = ctypes.cast(
                        buffer, ctypes.POINTER(_ENUM_SERVICE_STATUS_PROCESS)
                    )
                    for entry in array[: returned.value]:
                        pid = int(entry.ServiceStatusProcess.dwProcessId)
                        if pid > 0:
                            pids.add(pid)
                    break
            finally:
                advapi32.CloseServiceHandle(scm)
        except Exception as exc:
            log.debug("service pid enumeration failed: %s", exc)
        return pids

else:

    def win_list_power_plans() -> dict[str, str]:
        return {}

    def win_get_active_power_plan() -> tuple[str | None, str | None]:
        return None, None

    def win_set_power_plan(plan_name_or_guid: str) -> bool:
        return False

    def win_trim_working_sets() -> int:
        return 0

    def win_set_io_priority(pid: int, level: str = "High") -> bool:
        return False

    def win_get_io_priority(pid: int) -> "int | None":
        return None

    def win_process_session_id(pid: int) -> "int | None":
        return None

    def win_current_session_id() -> "int | None":
        return None

    def win_service_pids() -> set[int]:
        return set()

    def win_io_priority_name(value: "int | None") -> str:
        return "?"

    def win_enable_increase_priority_privilege() -> bool:
        return False

    def win_io_priority_error() -> str:
        return "only available on Windows"


def flush_dns_cache() -> bool:
    """Flush the OS DNS resolver cache."""
    try:
        if IS_WINDOWS:
            cmd = ["ipconfig", "/flushdns"]
        elif IS_LINUX:
            cmd = ["resolvectl", "flush-caches"]
        else:
            cmd = ["dscacheutil", "-flushcache"]
        res = subprocess.run(
            cmd, capture_output=True, timeout=8,
            creationflags=CREATION_FLAGS, check=False,
        )
        return res.returncode == 0
    except Exception as exc:
        log.debug("flush_dns_cache failed: %s", exc)
        return False


__all__ = [n for n in list(globals()) if not n.startswith("__")]
