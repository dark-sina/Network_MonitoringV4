"""app4.sockets — deep process & socket inspection (request #2).

* ``by_process()`` — one pass over psutil.net_connections joined with
  process names → rows {pid, name, proto, laddr, raddr, status}.
* ``counts_by_pid()`` — {pid: n_sockets} for the process table column.
* ``terminate / suspend / resume / set_affinity`` — guarded actions
  returning (ok, message). All defensive, never raise to the UI.
"""
import psutil

STATE_FA = {
    "ESTABLISHED": "برقرار",
    "LISTEN": "شنونده",
    "LISTENING": "شنونده",
    "TIME_WAIT": "در انتظار",
    "SYN_SENT": "در حال اتصال",
    "SYN_RECV": "در حال دریافت",
    "CLOSE_WAIT": "بسته‌شدن",
    "CLOSED": "بسته",
    "FIN_WAIT1": "قطع ۱",
    "FIN_WAIT2": "قطع ۲",
    "NONE": "—",
}


def _fmt(addr) -> str:
    if not addr:
        return "—"
    return f"{addr.ip}:{addr.port}"


def by_process(pid_filter: int | None = None) -> list[dict]:
    """All inet sockets (optionally one pid) → display rows."""
    rows: list[dict] = []
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        return rows
    name_cache: dict[int, str] = {}
    for c in conns:
        pid = c.pid or 0
        if pid_filter is not None and pid != pid_filter:
            continue
        if pid not in name_cache:
            try:
                name_cache[pid] = psutil.Process(pid).name()
            except Exception:
                name_cache[pid] = f"PID {pid}"
        rows.append({
            "pid": pid,
            "name": name_cache[pid],
            "proto": "TCP" if c.type == psutil.SOCK_STREAM else
                     ("UDP" if c.type == psutil.SOCK_DGRAM else str(c.type)),
            "laddr": _fmt(c.laddr),
            "raddr": _fmt(c.raddr),
            "status": c.status or "NONE",
            "status_fa": STATE_FA.get((c.status or "NONE").upper(),
                                      c.status or "—"),
        })
    rows.sort(key=lambda r: (r["pid"], r["proto"], r["status"]))
    return rows


def counts_by_pid(strict: bool = False) -> dict[int, int]:
    """{pid: number of inet sockets} — cheap, one pass.

    With ``strict=True`` an access-denied error is raised instead of being
    swallowed, so the UI can say connections need administrator rights
    rather than showing a column of confident zeros.
    """
    counts: dict[int, int] = {}
    try:
        for c in psutil.net_connections(kind="inet"):
            pid = c.pid or 0
            counts[pid] = counts.get(pid, 0) + 1
    except psutil.AccessDenied:
        if strict:
            raise
    except Exception:
        if strict:
            raise
    return counts


# ─── process actions ────────────────────────────────────────────────────────
def terminate(pid: int) -> tuple[bool, str]:
    try:
        p = psutil.Process(pid)
        p.terminate()
        try:
            p.wait(timeout=5)
        except psutil.TimeoutExpired:
            p.kill()
        return True, f"PID {pid} terminated"
    except psutil.AccessDenied:
        return False, "دسترسی رد شد — برنامه را با دسترسی مدیر اجرا کنید"
    except psutil.NoSuchProcess:
        return False, "پروسه دیگر وجود ندارد"
    except Exception as exc:
        return False, str(exc)


def suspend(pid: int) -> tuple[bool, str]:
    try:
        psutil.Process(pid).suspend()
        return True, f"PID {pid} suspended"
    except psutil.AccessDenied:
        return False, "دسترسی رد شد"
    except psutil.NoSuchProcess:
        return False, "پروسه دیگر وجود ندارد"
    except Exception as exc:
        return False, str(exc)


def resume(pid: int) -> tuple[bool, str]:
    try:
        psutil.Process(pid).resume()
        return True, f"PID {pid} resumed"
    except psutil.AccessDenied:
        return False, "دسترسی رد شد"
    except psutil.NoSuchProcess:
        return False, "پروسه دیگر وجود ندارد"
    except Exception as exc:
        return False, str(exc)


def set_affinity(pid: int, cores: list[int]) -> tuple[bool, str]:
    try:
        psutil.Process(pid).cpu_affinity(cores)
        return True, f"affinity → cores {cores}"
    except psutil.AccessDenied:
        return False, "دسترسی رد شد — admin لازم است"
    except Exception as exc:
        return False, str(exc)


def cpu_count() -> int:
    return psutil.cpu_count(logical=True) or 1
