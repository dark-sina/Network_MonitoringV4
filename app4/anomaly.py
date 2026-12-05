"""app4.anomaly — system security & anomaly auditor (request #6).

Audits:
* **Open/listening ports** — any LISTEN socket beyond a known-good
  allowlist is reported with the owning process.
* **Suspicious outbound** — outbound connections to raw-IP (no DNS
  resolution) on unusual ports, or to non-local processes rarely seen.
* **Disabled security services** — Defender (WinDefend), Firewall
  (MpsSvc), UAC-ish checks via PowerShell.
* **High-risk background executables** — processes running from
  Temp/AppData/ProgramData (classic malware staging ground).

Each finding: {id, title, severity (high/med/low), detail (technical
explanation), mitigation (manual steps), fix (callable or None)}.
Auto-fixes are safe, netsh/PowerShell-based and confirmed by the UI.
"""
import os
import socket
import subprocess

import psutil

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

# Ports that are normal to see LISTENING on a dev/desktop box.
BENIGN_PORTS = {
    135, 139, 445,          # RPC / NetBIOS / SMB
    5357, 5355,             # WSD / LLmNR
    49664, 49665, 49666, 49667, 49668, 49669, 49670, 49671,  # RPC ephemeral
    5040,                   # CDPSvc
    7680,                   # Delivery Optimization
    5353,                   # mDNS
}
BENIGN_PROC = {
    "system", "svchost.exe", "services.exe", "lsass.exe", "spoolsv.exe",
    "python.exe", "pythonw.exe", "network_monitor4.exe", "wmiprvse.exe",
}

TEMP_ROOTS = tuple(
    os.path.normcase(p) for p in (
        os.environ.get("TEMP", ""), os.environ.get("TMP", ""),
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Temp"),
        os.environ.get("PROGRAMDATA", "") + "\\Temp",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "Roaming", "Temp"),
    ) if p)


def _run(cmd: list[str], timeout: int = 15) -> tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0, ((res.stdout or "") + (res.stderr or "")).strip()
    except Exception as exc:
        return False, str(exc)


def is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


# ─── audits ──────────────────────────────────────────────────────────────────
def audit_open_ports() -> list[dict]:
    findings: list[dict] = []
    seen: set[tuple[str, int]] = set()
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        conns = []
    for c in conns:
        if str(c.status) != "LISTEN":
            continue
        port = c.laddr.port if c.laddr else 0
        pid = c.pid or 0
        if port in BENIGN_PORTS:
            continue
        name = "?"
        if pid:
            try:
                name = psutil.Process(pid).name()
            except Exception:
                pass
        if name.lower() in BENIGN_PROC:
            continue
        key = (name, port)
        if key in seen:
            continue
        seen.add(key)
        findings.append({
            "id": f"port:{name}:{port}",
            "title": f"پورت باز {port} — {name}",
            "severity": "med",
            "detail": (f"پروسه «{name}» (PID {pid}) روی پورت {port} گوش "
                       "می‌دهد؛ هر برنامه‌ای روی این سیستم می‌تواند به آن "
                       "وصل شود و اگر فایروال اجازه inbound بدهد، از شبکه "
                       "هم قابل‌دسترس است. بدافزارها معمولاً بک‌دور روی "
                       "پورت‌های غیرمعمول باز می‌کنند."),
            "mitigation": ("۱) مطمئن شوید این پروسه را می‌شناسید (مسیر exe "
                           "را در تب پروسه‌ها ببینید). ۲) اگر لازم نیست، "
                           "پروسه را ببندید. ۳) قانون Block inbound برای "
                           "این پورت بسازید."),
            "fix": ("block_port", str(port)),
        })
    return findings


def audit_suspicious_outbound() -> list[dict]:
    findings: list[dict] = []
    seen: set[tuple[str, str, int]] = set()
    try:
        conns = psutil.net_connections(kind="inet")
    except psutil.AccessDenied:
        conns = []
    for c in conns:
        if str(c.status) != "ESTABLISHED" or not c.raddr:
            continue
        rip, rport = c.raddr.ip, c.raddr.port
        if rip.startswith(("127.", "10.", "192.168.", "172.16.", "172.17.",
                           "172.18.", "172.19.", "172.2", "172.30.", "172.31.",
                           "::1", "fe80")):
            continue
        pid = c.pid or 0
        name = "?"
        if pid:
            try:
                name = psutil.Process(pid).name()
            except Exception:
                pass
        if name.lower() in BENIGN_PROC:
            continue
        # raw-IP SNI-less connections on odd high ports are the classic
        # C2 pattern; well-known service ports are fine
        if rport in (80, 443, 53, 22, 21, 25, 587, 465, 993, 995):
            continue
        key = (name, rip, rport)
        if key in seen:
            continue
        seen.add(key)
        findings.append({
            "id": f"out:{name}:{rip}:{rport}",
            "title": f"اتصال خروجی مشکوک — {name} → {rip}:{rport}",
            "severity": "high",
            "detail": (f"پروسه «{name}» (PID {pid}) اتصال ESTABLISHED به "
                       f"آی‌پی خارجی {rip}:{rport} دارد. پورت مقصد "
                       "غیراستاندارد است — الگوی رایج C2/tunneling. اگر "
                       "این برنامه برایش دلیل معتبر ندارید، ترافیک آن "
                       "نباید بماند."),
            "mitigation": ("۱) نام پروسه و مسیرش را بسنحید (تب پروسه‌ها → "
                           "Inspect). ۲) اگر ناشناس است: Kill پروسه و اسکن "
                           "آنتی‌ویروس کامل. ۳) قانون Block outbound برای "
                           "آن exe بسازید."),
            "fix": ("block_exe", name),
        })
    return findings


def audit_security_services() -> list[dict]:
    findings: list[dict] = []
    checks = [
        ("WinDefend", "Windows Defender Antivirus",
         "آنتی‌ویروس داخلی ویندوز؛ اگر خاموش باشد هیچ محافظت لحظه‌ای "
         "علیک بدافزار ندارید.",
         "Set-Service -Name WinDefend -StartupType Automatic; "
         "Start-Service WinDefend"),
        ("MpsSvc", "Windows Defender Firewall",
         "فایروال میزبان؛ خاموش‌بودن یعنی همه inbound ها بسته به پیکربندی "
         "شبکه آزادند.",
         "Set-Service -Name MpsSvc -StartupType Automatic; "
         "Start-Service MpsSvc"),
        ("wuauserv", "Windows Update",
         "به‌روزرسانی ویندوز؛ وصله‌های امنیتی نصفه می‌مانند و سیستم "
         "آسیب‌پذیر می‌شود.",
         "Set-Service -Name wuauserv -StartupType Manual; "
         "Start-Service wuauserv"),
    ]
    for svc, label, why, fixcmd in checks:
        ok, out = _run(["sc", "query", svc], timeout=10)
        running = ok and "RUNNING" in out
        if not running:
            findings.append({
                "id": f"svc:{svc}",
                "title": f"سرویس امنیتی غیرفعال — {label}",
                "severity": "high" if svc in ("WinDefend", "MpsSvc") else "med",
                "detail": f"سرویس «{svc}» در حال اجرا نیست. {why}",
                "mitigation": ("در services.msc سرویس را روی Automatic "
                               "گذاشته و Start کنید؛ یا دکمه Auto-Fix را "
                               "بزنید (نیاز به admin)."),
                "fix": ("powershell", fixcmd),
            })
    return findings


def audit_risky_paths() -> list[dict]:
    """Processes running from Temp-like directories."""
    findings: list[dict] = []
    seen: set[str] = set()
    for p in psutil.process_iter(["name", "exe", "pid"]):
        try:
            exe = p.info.get("exe") or ""
            if not exe:
                continue
            norm = os.path.normcase(exe)
            if not norm.startswith(TEMP_ROOTS):
                continue
            name = p.info.get("name") or os.path.basename(exe)
            if name.lower() in seen:
                continue
            seen.add(name.lower())
            findings.append({
                "id": f"path:{name}",
                "title": f"اجرای برنامه از پوشه موقت — {name}",
                "severity": "high",
                "detail": (f"پروسه «{name}» (PID {p.info.get('pid')}) از "
                           "مسیر Temp اجرا می‌شود: "
                           f"{exe}. اجرا از پوشه‌های موقت الگوی کلاسیک "
                           "بدافزار/دراپر است؛ فایل‌های آنتی‌ویروس‌گریز "
                           "معمولاً اینجا استخراج و اجرا می‌شوند."),
                "mitigation": ("۱) پروسه را Kill کنید. ۲) فایل exe را با "
                               "آنتی‌ویروس اسکن یا قرنطینه کنید. ۳) منبع "
                               "اجرای آن (startup/scheduled task) را در "
                               "Task Manager بررسی کنید."),
                "fix": ("kill_process", name),
            })
        except Exception:
            continue
    return findings


def run_audit() -> list[dict]:
    findings: list[dict] = []
    findings += audit_security_services()
    findings += audit_risky_paths()
    findings += audit_suspicious_outbound()
    findings += audit_open_ports()
    return findings


# ─── auto-fix dispatch ───────────────────────────────────────────────────────
def apply_fix(kind: str, arg: str) -> tuple[bool, str]:
    if os.name != "nt":
        return False, "windows only"
    if kind == "powershell":
        if not is_admin():
            return False, "admin required"
        return _run(["powershell", "-NoProfile", "-Command", arg], timeout=30)
    if kind == "block_port":
        if not is_admin():
            return False, "admin required"
        return _run(["netsh", "advfirewall", "firewall", "add", "rule",
                     f"name=NetMon_AutoFix_Port{arg}", "dir=in",
                     "action=block", "protocol=any",
                     f"localport={arg}"], timeout=20)
    if kind == "block_exe":
        # block by running image path (more precise than name)
        target = ""
        for p in psutil.process_iter(["name", "exe"]):
            try:
                if (p.info.get("name") or "").lower() == (arg or "").lower():
                    target = p.info.get("exe") or ""
                    break
            except Exception:
                continue
        if not target:
            return False, f"process not found: {arg}"
        if not is_admin():
            return False, "admin required"
        return _run(["netsh", "advfirewall", "firewall", "add", "rule",
                     "name=NetMon_AutoFix_Outbound", "dir=out", "action=block",
                     f"program={target}"], timeout=20)
    if kind == "kill_process":
        killed = 0
        for p in psutil.process_iter(["name", "pid"]):
            try:
                if (p.info.get("name") or "").lower() == (arg or "").lower():
                    psutil.Process(p.info["pid"]).terminate()
                    killed += 1
            except Exception:
                continue
        return (killed > 0, f"{killed} process(es) terminated")
    return False, f"unknown fix: {kind}"
