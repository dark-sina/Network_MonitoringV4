"""netmon.tabs.security_audit
────────────────────────────
Windows Security Auditor: scans the local machine for common security
weaknesses, converts them into a weighted 0-100 score, and shows a
remediation for every finding.

Architecture
────────────
1. ``_PS_SCRIPT`` — one batched PowerShell probe that collects every
   raw signal (Defender, firewall profiles, UAC, Windows Update,
   password policy via the WinNT provider, BitLocker/SecureBoot/TPM
   when elevated, RDP/SMB1/SmartScreen/AutoLogon ...) and writes a
   JSON blob to a temp file.  One process instead of ~20 spawns.
2. ``evaluate_checks`` — pure function turning the raw JSON into a
   list of per-check verdicts (ok / warn / bad / unknown) with details
   and a Persian remediation for every problem.  Unit-testable.
3. ``compute_score`` — weighted 0-100 score; ``unknown`` checks are
   excluded from the denominator instead of silently punished.
4. ``SecurityAuditMixin`` — the tab UI: score header, category cards,
   live scan thread, one-click elevated fixes and report export.
"""
import base64

from netmon.globals import *

__all__ = [
    "SecurityAuditMixin",
    "evaluate_checks",
    "compute_score",
    "collect_raw",
    "CHECKS",
    "SEC_CATEGORIES",
]

# ─────────────────────────────────────────────────────────────────────────────
#  PowerShell probe — collects every raw signal in one process
# ─────────────────────────────────────────────────────────────────────────────
_PS_SCRIPT = r"""
$ErrorActionPreference = 'SilentlyContinue'
$OutPath = '__OUTPATH__'
$out = [ordered]@{}

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$out.isAdmin = [bool]$isAdmin

# ── Defender status ─────────────────────────────────────────────────────
$def = $null
try {
    $mp = Get-MpComputerStatus -ErrorAction Stop
    $def = [ordered]@{
        avEnabled   = [bool]$mp.AntivirusEnabled
        rtEnabled   = [bool]$mp.RealTimeProtectionEnabled
        behavior    = [bool]$mp.BehaviorMonitorEnabled
        ioav        = [bool]$mp.IoavProtectionEnabled
        nis         = [bool]$mp.NISEnabled
        tamper      = $null
        sigAgeDays  = -1
        quickAge    = -1
        engine      = [string]$mp.AMEngineVersion
    }
    if ($null -ne $mp.IsTamperProtected)      { $def.tamper = [bool]$mp.IsTamperProtected }
    if ($mp.AntivirusSignatureAge -ge 0)      { $def.sigAgeDays = [int]$mp.AntivirusSignatureAge }
    if ($mp.QuickScanAge -ge 0)               { $def.quickAge = [int]$mp.QuickScanAge }
} catch {}
$out.defender = $def

$prefInfo = $null
try {
    $pref = Get-MpPreference -ErrorAction Stop
    $nPaths = if ($pref.ExclusionPath) { @($pref.ExclusionPath).Count } else { 0 }
    $nProc  = if ($pref.ExclusionProcess) { @($pref.ExclusionProcess).Count } else { 0 }
    $nExt   = if ($pref.ExclusionExtension) { @($pref.ExclusionExtension).Count } else { 0 }
    $prefInfo = [ordered]@{
        cfa        = $pref.EnableControlledFolderAccess
        exclusions = ($nPaths + $nProc + $nExt)
    }
} catch {}
$out.defenderPrefs = $prefInfo

# ── Registered AV products (incl. third-party) ──────────────────────────
$avProducts = @()
try {
    $avProducts = @(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName AntivirusProduct |
        ForEach-Object { [ordered]@{ name = [string]$_.displayName; state = [int]$_.productState } })
} catch {}
$out.avProducts = $avProducts

# ── Firewall profiles ───────────────────────────────────────────────────
$fw = @()
try {
    $fw = @(Get-NetFirewallProfile | Sort-Object Name | ForEach-Object {
        [ordered]@{ name = [string]$_.Name; enabled = [bool]$_.Enabled;
                    inbound = [string]$_.DefaultInboundAction } })
} catch {}
$out.firewall = $fw

# ── Windows Update ──────────────────────────────────────────────────────
$wu = $null
try {
    $s = Get-Service -Name wuauserv -ErrorAction Stop
    $wu = [ordered]@{ status = [string]$s.Status; startType = [string]$s.StartType }
} catch {}
$out.wuService = $wu

$wuLast = $null
try {
    $lst = (Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\Results\Install' -ErrorAction Stop).LastSuccessTime
    if ($lst) { $wuLast = (Get-Date $lst).ToString('yyyy-MM-dd') }
} catch {}
$out.wuLastInstall = $wuLast

# Win11 often lacks the registry key above — latest installed hotfix as fallback.
$hf = $null
try {
    $h = Get-HotFix | Sort-Object InstalledOn -Descending | Select-Object -First 1
    if ($h -and $h.InstalledOn) { $hf = (Get-Date $h.InstalledOn).ToString('yyyy-MM-dd') }
} catch {}
$out.wuLastHotfix = $hf

$reboot = $false
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') { $reboot = $true }
if (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') { $reboot = $true }
$out.rebootPending = [bool]$reboot

# ── UAC ─────────────────────────────────────────────────────────────────
$uac = $null
try {
    $u = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System' -ErrorAction Stop
    $uac = [ordered]@{
        enableLUA     = [int]$u.EnableLUA
        consentAdmin  = $u.ConsentPromptBehaviorAdmin
        secureDesktop = [int]$u.PromptOnSecureDesktop
    }
} catch {}
$out.uac = $uac

# ── Accounts / password policy (WinNT provider — language neutral) ──────
$acct = $null
try {
    $ads = [ADSI]"WinNT://$env:COMPUTERNAME"
    $acct = [ordered]@{
        minLen        = [int]$ads.InvokeGet('MinPasswordLength')
        lockout       = [int]$ads.InvokeGet('MaxBadPasswordsAllowed')
        unlockMinutes = [int]($ads.InvokeGet('AutoUnlockInterval') / 60)
    }
} catch {}
$out.passwordPolicy = $acct

$guest = $null
try { $guest = [bool](Get-CimInstance Win32_UserAccount -Filter "LocalAccount=True AND Name='Guest'" | Select-Object -First 1).Disabled } catch {}
$out.guestDisabled = $guest

$adminAcct = $null
try { $adminAcct = [bool](Get-CimInstance Win32_UserAccount -Filter "LocalAccount=True AND Name='Administrator'" | Select-Object -First 1).Disabled } catch {}
$out.builtinAdminDisabled = $adminAcct

$alogon = $null
try {
    $w = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon' -ErrorAction Stop
    $alogon = [ordered]@{ auto = [string]$w.AutoAdminLogon; hasPassword = [bool]$w.DefaultPassword }
} catch {}
$out.autoLogon = $alogon

# ── Encryption / secure boot ────────────────────────────────────────────
$bl = $null
if ($isAdmin) {
    try {
        $v = Get-BitLockerVolume -MountPoint $env:SystemDrive -ErrorAction Stop
        $bl = [ordered]@{ status = [string]$v.VolumeStatus; protection = [int]$v.ProtectionStatus }
    } catch {}
}
$out.bitlocker = $bl

$sb = $null
try { $sb = [bool](Confirm-SecureBootUEFI) } catch {}
$out.secureBoot = $sb

$tpm = $null
if ($isAdmin) {
    try {
        $t = Get-Tpm -ErrorAction Stop
        $tpm = [ordered]@{ present = [bool]$t.TpmPresent; ready = [bool]$t.TpmReady }
    } catch {}
}
$out.tpm = $tpm

$hvci = $null
try {
    $hvci = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\DeviceGuard\Scenarios\HypervisorEnforcedCodeIntegrity' -ErrorAction SilentlyContinue).Enabled
} catch {}
if ($null -ne $hvci) { $hvci = [int]$hvci }
$out.hvci = $hvci

# ── Risky services / network exposure ───────────────────────────────────
$rdp = $null; $nla = $null; $ra = $null
try { $rdp = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server' -ErrorAction Stop).fDenyTSConnections } catch {}
try { $nla = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server\WinStations\RDP-Tcp' -ErrorAction Stop).UserAuthentication } catch {}
try { $ra  = [int](Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Remote Assistance' -ErrorAction Stop).fAllowToGetHelp } catch {}
$out.rdp = $rdp
$out.rdpNLA = $nla
$out.remoteAssist = $ra

$smb1 = $null
try { $smb1 = [bool](Get-SmbServerConfiguration -ErrorAction Stop).EnableSMB1Protocol } catch {}
$out.smb1 = $smb1

$ss = $null
try { $ss = [string](Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Explorer' -ErrorAction Stop).SmartScreenEnabled } catch {}
if (-not $ss) { $ss = 'On (default)' }
$out.smartScreen = $ss

$ncp = @()
try { $ncp = @(Get-NetConnectionProfile | ForEach-Object { [string]$_.NetworkCategory }) } catch {}
$out.networkProfiles = $ncp

$json = $out | ConvertTo-Json -Depth 6
[System.IO.File]::WriteAllText($OutPath, $json, (New-Object System.Text.UTF8Encoding($false)))
"""

# ─────────────────────────────────────────────────────────────────────────────
#  Categories + status helpers
# ─────────────────────────────────────────────────────────────────────────────
SEC_CATEGORIES = {
    "AV":  ("🦠", "آنتی‌ویروس و Defender"),
    "FW":  ("🔥", "فایروال"),
    "UPD": ("🪟", "به‌روزرسانی ویندوز"),
    "ACC": ("👤", "حساب‌ها و رمز عبور"),
    "ENC": ("🔐", "رمزنگاری و بوت امن"),
    "NET": ("🌐", "سرویس‌ها و شبکه"),
}

STATUS_ICON = {"ok": "✔", "warn": "⚠", "bad": "✖", "unknown": "؟"}
STATUS_COLOR = {
    "ok": NEON_GREEN,
    "warn": NEON_AMBER,
    "bad": "#E74C3C",
    "unknown": TEXT_MUTED,
}
STATUS_POINTS = {"ok": 1.0, "warn": 0.5, "bad": 0.0, "unknown": 0.0}


def _state_int(value) -> "int | None":
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _av_products(raw: dict) -> "list[dict]":
    return [p for p in (raw.get("avProducts") or []) if isinstance(p, dict)]


def _third_party_av_enabled(raw: dict) -> "str | None":
    """Name of an enabled non-Defender AV, or None."""
    for p in _av_products(raw):
        name = str(p.get("name", ""))
        state = _state_int(p.get("state")) or 0
        if "defender" in name.lower():
            continue
        if state & 0x1000:  # productState bit: real-time protection on
            return name
    return None


# ─────────────────────────────────────────────────────────────────────────────
#  Individual check evaluators: (raw, is_admin) -> (status, detail, fix, cmd)
# ─────────────────────────────────────────────────────────────────────────────
def _ev_av_active(raw, is_admin):
    d = raw.get("defender") or {}
    third = _third_party_av_enabled(raw)
    if third:
        return "ok", f"آنتی‌ویروس فعال: {third}", None, None
    if d.get("rtEnabled"):
        return "ok", "محافظت بلادرنگ Windows Defender فعال است", None, None
    if d or _av_products(raw):
        return (
            "bad",
            "محافظت بلادرنگ آنتی‌ویروس غیرفعال است!",
            "Windows Security → Virus & threat protection settings → Real-time protection را روشن کنید.",
            "Set-Service WinDefend -StartupType Automatic; Start-Service WinDefend",
        )
    return "unknown", "وضعیت آنتی‌ویروس قابل خواندن نبود", None, None


def _ev_av_defs(raw, is_admin):
    d = raw.get("defender") or {}
    third = _third_party_av_enabled(raw)
    age = d.get("sigAgeDays")
    if not d:
        if third:
            return "warn", f"به‌روزبودن تعاریف {third} را داخل خود آنتی‌ویروس بررسی کنید", None, None
        return "unknown", "اطلاعات تعاریف در دسترس نیست", None, None
    if age is None or age < 0:
        return "warn", "تاریخ آخرین بروزرسانی تعاریف نامشخص است", None, None
    if age <= 3:
        return "ok", f"تعاریف آنتی‌ویروس به‌روز است ({age} روز پیش)", None, None
    if age <= 7:
        return (
            "warn",
            f"تعاریف {age} روز قدیمی است",
            "همین حالا تعاریف را بروزرسانی کنید.",
            "Update-MpSignature",
        )
    return (
        "bad",
        f"تعاریف {age} روز قدیمی است — سیستم در برابر تهدیدهای جدید بی‌دفاع است",
        "تعاریف را بروزرسانی کنید.",
        "Update-MpSignature",
    )


def _ev_av_tamper(raw, is_admin):
    d = raw.get("defender") or {}
    t = d.get("tamper")
    if t is True:
        return "ok", "Tamper Protection فعال است", None, None
    if t is False:
        return (
            "warn",
            "Tamper Protection خاموش است — بدافزار می‌تواند Defender را غیرفعال کند",
            "Windows Security → Virus & threat protection settings → Tamper Protection را روشن کنید.",
            None,
        )
    return "warn", "وضعیت Tamper Protection نامشخص است", None, None


def _ev_av_cfa(raw, is_admin):
    p = raw.get("defenderPrefs") or {}
    cfa = _state_int(p.get("cfa"))
    if cfa == 1 or cfa == 3 or cfa >= 4:
        return "ok", "محافظت در برابر باج‌افزار (Controlled Folder Access) فعال است", None, None
    if cfa == 2:
        return (
            "warn",
            "Controlled Folder Access فقط در حالت Audit است",
            "Windows Security → Ransomware protection → Controlled folder access را روی On بگذارید.",
            "Set-MpPreference -EnableControlledFolderAccess Enabled",
        )
    return (
        "warn",
        "محافظت در برابر باج‌افزار خاموش است",
        "Windows Security → Ransomware protection → Controlled folder access را روی On بگذارید.",
        "Set-MpPreference -EnableControlledFolderAccess Enabled",
    )


def _ev_av_excl(raw, is_admin):
    p = raw.get("defenderPrefs") or {}
    n = p.get("exclusions")
    if n is None:
        return "unknown", "فهرست استثناها قابل خواندن نبود", None, None
    if n == 0:
        return "ok", "هیچ استثنایی برای اسکنر تعریف نشده", None, None
    if n <= 5:
        return "warn", f"{n} استثنا برای آنتی‌ویروس تعریف شده — بررسی کنید که معتبر باشند", \
            "Windows Security → Exclusions را بازبینی کنید و موارد ناشناس را حذف کنید.", None
    return "bad", f"{n} استثنا تعریف شده — مسیرهای زیادی از اسکن خارج شده‌اند", \
        "Windows Security → Exclusions را بازبینی کنید و موارد ناشناس را حذف کنید.", None


def _ev_fw_profiles(raw, is_admin):
    fw = raw.get("firewall") or []
    if not fw:
        return "unknown", "وضعیت پروفایل‌های فایروال قابل خواندن نبود", None, None
    off = [str(p.get("name")) for p in fw if not p.get("enabled")]
    if not off:
        return "ok", "فایروال در هر سه پروفایل (Domain/Private/Public) فعال است", None, None
    if "Public" in off:
        return (
            "bad",
            f"فایروال در پروفایل‌های {', '.join(off)} خاموش است — شبکه عمومی بدون فایروال بسیار خطرناک است",
            "فایروال را در همه پروفایل‌ها روشن کنید.",
            "Set-NetFirewallProfile -All -Enabled True",
        )
    return (
        "warn",
        f"فایروال در پروفایل‌های {', '.join(off)} خاموش است",
        "فایروال را در همه پروفایل‌ها روشن کنید.",
        "Set-NetFirewallProfile -All -Enabled True",
    )


def _ev_fw_inbound(raw, is_admin):
    fw = raw.get("firewall") or []
    if not fw:
        return "unknown", "تنظیمات پیش‌فرض فایروال قابل خواندن نبود", None, None
    pub = next((p for p in fw if str(p.get("name")).lower() == "public"), None)
    if pub is None:
        return "unknown", "پروفایل Public پیدا نشد", None, None
    if str(pub.get("inbound", "")).lower() == "block":
        return "ok", "اتصال‌های ورودی در شبکه عمومی به‌صورت پیش‌فرض مسدود است", None, None
    return (
        "bad",
        f"اتصال‌های ورودی در پروفایل Public روی {pub.get('inbound')} است",
        "اتصال‌های ورودی ناشناس را مسدود کنید.",
        "Set-NetFirewallProfile -All -DefaultInboundAction Block",
    )


def _ev_wu_service(raw, is_admin):
    wu = raw.get("wuService") or {}
    st = str(wu.get("status", ""))
    stt = str(wu.get("startType", ""))
    if not wu:
        return "unknown", "وضعیت سرویس Windows Update قابل خواندن نبود", None, None
    if st.lower() == "running":
        return "ok", "سرویس Windows Update فعال است", None, None
    if stt.lower() == "disabled":
        return (
            "bad",
            "سرویس Windows Update غیرفعال (Disabled) شده است",
            "سرویس را دوباره فعال کنید تا ویندوز بتواند وصله‌های امنیتی بگیرد.",
            "Set-Service wuauserv -StartupType Manual; Start-Service wuauserv",
        )
    return (
        "warn",
        f"سرویس Windows Update در حالت {st or stt or 'نامشخص'} است",
        "سرویس را فعال کنید.",
        "Set-Service wuauserv -StartupType Manual; Start-Service wuauserv",
    )


def _parse_yyyymmdd(text: str):
    try:
        return datetime.datetime.strptime(str(text).strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _ev_wu_age(raw, is_admin):
    def _date(s):
        d = _parse_yyyymmdd(s)
        return d

    candidates = [d for d in (_date(raw.get("wuLastInstall")), _date(raw.get("wuLastHotfix"))) if d]
    lst = max(candidates).isoformat() if candidates else None
    if not lst:
        return (
            "warn",
            "سابقه نصب موفق آپدیت پیدا نشد — وضعیت را در Settings → Windows Update بررسی کنید",
            "در تنظیمات ویندوز، Windows Update را باز کنید و Check for updates بزنید.",
            None,
        )
    d = _parse_yyyymmdd(lst)
    if d is None:
        return "warn", f"آخرین نصب آپدیت: {lst} (تاریخ قابل تفسیر نبود)", None, None
    age = (datetime.date.today() - d).days
    if age <= 30:
        return "ok", f"آخرین نصب موفق آپدیت: {age} روز پیش", None, None
    if age <= 60:
        return (
            "warn",
            f"آخرین نصب آپدیت {age} روز پیش بوده است",
            "در Settings → Windows Update گزینه Check for updates را بزنید.",
            "UsoClient StartInteractiveScan",
        )
    return (
        "bad",
        f"آخرین نصب آپدیت {age} روز پیش بوده — سیستم وصله‌های امنیتی نگرفته است",
        "هرچه سریع‌تر ویندوز را آپدیت کنید.",
        "UsoClient StartInteractiveScan",
    )


def _ev_wu_reboot(raw, is_admin):
    if raw.get("rebootPending"):
        return (
            "warn",
            "برای تکمیل نصب آپدیت‌ها ری‌استارت در انتظار است",
            "سیستم را ری‌استارت کنید.",
            None,
        )
    return "ok", "ری‌استارت معوقه‌ای برای آپدیت‌ها وجود ندارد", None, None


def _ev_acc_minlen(raw, is_admin):
    p = raw.get("passwordPolicy") or {}
    n = p.get("minLen")
    if n is None:
        return "unknown", "سیاست طول رمز عبور قابل خواندن نبود", None, None
    if n >= 8:
        return "ok", f"حداقل طول رمز عبور: {n} کاراکتر", None, None
    if n >= 6:
        return (
            "warn",
            f"حداقل طول رمز عبور فقط {n} کاراکتر است",
            "حداقل طول رمز را به ۸ کاراکتر یا بیشتر برسانید.",
            "net accounts /minpwlen:8",
        )
    return (
        "bad",
        "محدودیت طول رمز عبور عملاً وجود ندارد",
        "حداقل طول رمز را به ۸ کاراکتر یا بیشتر برسانید.",
        "net accounts /minpwlen:8",
    )


def _ev_acc_lockout(raw, is_admin):
    p = raw.get("passwordPolicy") or {}
    n = p.get("lockout")
    if n is None:
        return "unknown", "سیاست قفل حساب قابل خواندن نبود", None, None
    if n == 0:
        return (
            "bad",
            "قفل حساب پس از تلاش‌های ناموفق خاموش است — حمله Brute Force بدون محدودیت است",
            "قفل حساب را روی ۱۰ تلاش ناموفق تنظیم کنید.",
            "net accounts /lockoutthreshold:10 /lockoutduration:30 /lockoutwindow:10",
        )
    if n <= 10:
        return "ok", f"حساب پس از {n} تلاش ناموفق قفل می‌شود", None, None
    return (
        "warn",
        f"آستانه قفل حساب {n} تلاش است — کمی سخت‌گیرانه‌تر شود بهتر است",
        "آستانه قفل را به ۱۰ یا کمتر برسانید.",
        "net accounts /lockoutthreshold:10 /lockoutduration:30 /lockoutwindow:10",
    )


def _ev_acc_guest(raw, is_admin):
    g = raw.get("guestDisabled")
    if g is None:
        return "unknown", "وضعیت حساب Guest قابل خواندن نبود", None, None
    if g:
        return "ok", "حساب مهمان (Guest) غیرفعال است", None, None
    return (
        "bad",
        "حساب مهمان (Guest) فعال است!",
        "حساب Guest را غیرفعال کنید.",
        "net user guest /active:no",
    )


def _ev_acc_admin(raw, is_admin):
    a = raw.get("builtinAdminDisabled")
    if a is None:
        return "unknown", "وضعیت حساب Administrator داخلی قابل خواندن نبود", None, None
    if a:
        return "ok", "حساب Administrator داخلی غیرفعال است", None, None
    return (
        "warn",
        "حساب Administrator داخلی فعال است — هدف محبوب حملات رمز عبور",
        "این حساب را غیرفعال کنید (حساب مدیر اصلی شما جدا است).",
        "net user administrator /active:no",
    )


def _ev_acc_autologon(raw, is_admin):
    al = raw.get("autoLogon") or {}
    auto = str(al.get("auto", "0")) == "1"
    if not al:
        return "unknown", "تنظیم ورود خودکار قابل خواندن نبود", None, None
    if not auto:
        return "ok", "ورود خودکار به ویندوز غیرفعال است", None, None
    return (
        "bad",
        "ورود خودکار فعال است" + (" و رمز در رجیستری ذخیره شده!" if al.get("hasPassword") else " —"),
        "ورود خودکار را خاموش کنید (netplwiz → تیک Users must enter a user name and password را بزنید).",
        "Remove-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon' -Name AutoAdminLogon -ErrorAction SilentlyContinue; "
        "Remove-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Winlogon' -Name DefaultPassword -ErrorAction SilentlyContinue",
    )


def _ev_enc_bitlocker(raw, is_admin):
    bl = raw.get("bitlocker")
    if not is_admin:
        return "unknown", "بررسی BitLocker نیاز به اجرای برنامه با دسترسی مدیر دارد", None, None
    if not bl:
        return "unknown", "وضعیت BitLocker قابل خواندن نبود", None, None
    status = str(bl.get("status", ""))
    protection = _state_int(bl.get("protection"))
    if protection == 1 or status == "Encrypted":
        return "ok", "درایو سیستم با BitLocker رمزنگاری شده است", None, None
    if "Encrypting" in status or "Encryption" in status:
        return "warn", "رمزنگاری BitLocker در حال انجام است", None, None
    return (
        "bad",
        "درایو سیستم رمزنگاری نشده است — با گم‌شدن لپ‌تاپ، داده‌ها بدون رمز خواندنی‌اند",
        "Settings → Privacy & security → Device encryption یا Control Panel → BitLocker Drive Encryption را روشن کنید. "
        "(کلید بازیابی را جایی امن ذخیره کنید)",
        None,
    )


def _ev_enc_secureboot(raw, is_admin):
    sb = raw.get("secureBoot")
    if sb is True:
        return "ok", "Secure Boot فعال است", None, None
    if sb is False:
        return (
            "bad",
            "Secure Boot غیرفعال است — Bootkit ها می‌توانند پیش از ویندوز اجرا شوند",
            "در تنظیمات UEFI/BIOS مادربرد، Secure Boot را فعال کنید.",
            None,
        )
    return "unknown", "وضعیت Secure Boot قابل بررسی نبود (نیاز به اجرای مدیر یا سیستم BIOS قدیمی)", None, None


def _ev_enc_tpm(raw, is_admin):
    t = raw.get("tpm")
    if not is_admin or not t:
        return "unknown", "وضعیت TPM قابل بررسی نبود (نیاز به دسترسی مدیر)", None, None
    if t.get("ready"):
        return "ok", "TPM آماده است", None, None
    return (
        "warn",
        "TPM موجود است اما آماده نیست",
        "TPM را از تنظیمات UEFI/BIOS یا با tpm.msc فعال/آماده کنید.",
        None,
    )


def _ev_enc_hvci(raw, is_admin):
    hv = raw.get("hvci")
    if hv is None:
        return "warn", "وضعیت Memory Integrity (HVCI) نامشخص است", \
            "Windows Security → Device security → Core isolation → Memory integrity را روشن کنید.", None
    if hv == 1:
        return "ok", "Memory Integrity (HVCI) فعال است", None, None
    return (
        "warn",
        "Memory Integrity (HVCI) خاموش است",
        "Windows Security → Device security → Core isolation → Memory integrity را روشن کنید (نیاز به ری‌استارت دارد).",
        "Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\DeviceGuard\\Scenarios\\HypervisorEnforcedCodeIntegrity' -Name Enabled -Value 1 -Force",
    )


def _ev_net_rdp(raw, is_admin):
    rdp = _state_int(raw.get("rdp"))
    nla = _state_int(raw.get("rdpNLA"))
    if rdp is None:
        return "unknown", "وضعیت Remote Desktop قابل خواندن نبود", None, None
    if rdp == 1:
        return "ok", "Remote Desktop غیرفعال است", None, None
    if nla == 1:
        return (
            "warn",
            "Remote Desktop فعال است (Network Level Authentication روشن)",
            "اگر RDP لازم ندارید، آن را خاموش کنید.",
            "Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Terminal Server' -Name fDenyTSConnections -Value 1",
        )
    return (
        "bad",
        "Remote Desktop بدون Network Level Authentication فعال است — سطح حمله بسیار بالا",
        "RDP را خاموش کنید یا حداقل NLA را فعال کنید.",
        "Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Terminal Server' -Name fDenyTSConnections -Value 1",
    )


def _ev_net_rassist(raw, is_admin):
    ra = _state_int(raw.get("remoteAssist"))
    if ra is None:
        return "unknown", "وضعیت Remote Assistance قابل خواندن نبود", None, None
    if ra == 0:
        return "ok", "Remote Assistance غیرفعال است", None, None
    return (
        "warn",
        "Remote Assistance (دسترسی از راه دور کمک‌گیرنده) فعال است",
        "اگر استفاده نمی‌کنید، آن را خاموش کنید.",
        "Set-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Remote Assistance' -Name fAllowToGetHelp -Value 0",
    )


def _ev_net_smb1(raw, is_admin):
    s = raw.get("smb1")
    if s is None:
        return "unknown", "وضعیت SMBv1 قابل خواندن نبود (نیاز به دسترسی مدیر)", None, None
    if not s:
        return "ok", "پروتکل آسیب‌پذیر SMBv1 غیرفعال است", None, None
    return (
        "bad",
        "SMBv1 فعال است — همان حفره‌ای که WannaCry با آن منتشر شد!",
        "SMBv1 را غیرفعال کنید.",
        "Set-SmbServerConfiguration -EnableSMB1Protocol $false -Force",
    )


def _ev_net_smartscreen(raw, is_admin):
    ss = str(raw.get("smartScreen", ""))
    if not ss:
        return "warn", "وضعیت SmartScreen نامشخص است", None, None
    low = ss.lower()
    if low.startswith("on") or low.startswith("warn") or low.startswith("require"):
        return "ok", "SmartScreen فعال است", None, None
    return (
        "bad",
        "SmartScreen کاملاً خاموش است — فایل‌های مخرب بدون هشدار اجرا می‌شوند",
        "Windows Security → App & browser control → SmartScreen را روشن کنید.",
        "Set-ItemProperty 'HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Explorer' -Name SmartScreenEnabled -Value 'Warn'",
    )


# ─────────────────────────────────────────────────────────────────────────────
#  Check registry (weights sum to exactly 100)
# ─────────────────────────────────────────────────────────────────────────────
CHECKS = [
    dict(id="av_active", cat="AV", weight=8, ev=_ev_av_active),
    dict(id="av_defs", cat="AV", weight=6, ev=_ev_av_defs),
    dict(id="av_tamper", cat="AV", weight=3, ev=_ev_av_tamper),
    dict(id="av_cfa", cat="AV", weight=3, ev=_ev_av_cfa),
    dict(id="av_excl", cat="AV", weight=2, ev=_ev_av_excl),
    dict(id="fw_profiles", cat="FW", weight=9, ev=_ev_fw_profiles),
    dict(id="fw_inbound", cat="FW", weight=6, ev=_ev_fw_inbound),
    dict(id="wu_service", cat="UPD", weight=6, ev=_ev_wu_service),
    dict(id="wu_age", cat="UPD", weight=8, ev=_ev_wu_age),
    dict(id="wu_reboot", cat="UPD", weight=4, ev=_ev_wu_reboot),
    dict(id="acc_minlen", cat="ACC", weight=4, ev=_ev_acc_minlen),
    dict(id="acc_lockout", cat="ACC", weight=4, ev=_ev_acc_lockout),
    dict(id="acc_guest", cat="ACC", weight=3, ev=_ev_acc_guest),
    dict(id="acc_admin", cat="ACC", weight=2, ev=_ev_acc_admin),
    dict(id="acc_autologon", cat="ACC", weight=2, ev=_ev_acc_autologon),
    dict(id="enc_bitlocker", cat="ENC", weight=6, ev=_ev_enc_bitlocker),
    dict(id="enc_secureboot", cat="ENC", weight=4, ev=_ev_enc_secureboot),
    dict(id="enc_tpm", cat="ENC", weight=3, ev=_ev_enc_tpm),
    dict(id="enc_hvci", cat="ENC", weight=2, ev=_ev_enc_hvci),
    dict(id="net_rdp", cat="NET", weight=5, ev=_ev_net_rdp),
    dict(id="net_rassist", cat="NET", weight=2, ev=_ev_net_rassist),
    dict(id="net_smb1", cat="NET", weight=5, ev=_ev_net_smb1),
    dict(id="net_smartscreen", cat="NET", weight=3, ev=_ev_net_smartscreen),
]

CHECK_NAMES = {
    "av_active": "آنتی‌ویروس فعال",
    "av_defs": "به‌روزبودن تعاریف آنتی‌ویروس",
    "av_tamper": "محافظت Tamper Protection",
    "av_cfa": "محافظت در برابر باج‌افزار",
    "av_excl": "استثناهای آنتی‌ویروس",
    "fw_profiles": "فعالبودن فایروال",
    "fw_inbound": "مسدودسازی پیش‌فرض اتصال ورودی",
    "wu_service": "سرویس Windows Update",
    "wu_age": "تازگی آپدیت‌های نصب‌شده",
    "wu_reboot": "ری‌استارت معوقه آپدیت",
    "acc_minlen": "حداقل طول رمز عبور",
    "acc_lockout": "قفل حساب در برابر حمله رمز",
    "acc_guest": "غیرفعالبودن حساب Guest",
    "acc_admin": "غیرفعالبودن Administrator داخلی",
    "acc_autologon": "غیرفعالبودن ورود خودکار",
    "enc_bitlocker": "رمزنگاری BitLocker درایو سیستم",
    "enc_secureboot": "Secure Boot",
    "enc_tpm": "تراشه امنیتی TPM",
    "enc_hvci": "Memory Integrity (HVCI)",
    "net_rdp": "Remote Desktop",
    "net_rassist": "Remote Assistance",
    "net_smb1": "غیرفعالبودن SMBv1",
    "net_smartscreen": "SmartScreen",
}


def evaluate_checks(raw: dict, is_admin: bool) -> "list[dict]":
    """Turn raw probe JSON into a list of check verdicts."""
    results = []
    for chk in CHECKS:
        status, detail, fix, cmd = chk["ev"](raw or {}, is_admin)
        if status not in STATUS_POINTS:
            status = "unknown"
        results.append(
            dict(
                id=chk["id"],
                cat=chk["cat"],
                weight=chk["weight"],
                status=status,
                points=round(chk["weight"] * STATUS_POINTS[status], 1),
                name=CHECK_NAMES.get(chk["id"], chk["id"]),
                detail=detail or "",
                fix=fix or "",
                fix_cmd=cmd if status in ("warn", "bad") else None,
            )
        )
    return results


def compute_score(results: "list[dict]") -> dict:
    """Weighted score; ``unknown`` checks are excluded from the denominator."""
    got = sum(r["points"] for r in results)
    mx = sum(r["weight"] for r in results if r["status"] != "unknown")
    pct = round(100 * got / mx) if mx else 0
    if pct >= 85:
        grade, color = "عالی", NEON_GREEN
    elif pct >= 70:
        grade, color = "خوب", NEON_AMBER
    elif pct >= 50:
        grade, color = "متوسط", "#E67E22"
    else:
        grade, color = "ضعیف", "#E74C3C"
    return dict(got=round(got, 1), mx=mx, percent=pct, grade=grade, color=color)


def collect_raw(timeout: int = 150) -> dict:
    """Run the PowerShell probe and return the raw signal dict."""
    fd, path = tempfile.mkstemp(prefix="netmon_sec_", suffix=".json")
    os.close(fd)
    script = _PS_SCRIPT.replace("__OUTPATH__", path)
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-EncodedCommand", enc],
            timeout=timeout,
            capture_output=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("بررسی امنیتی بیش از حد طول کشید") from exc
    except FileNotFoundError as exc:
        raise RuntimeError("PowerShell پیدا نشد") from exc
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"خروجی بررسی امنیتی قابل خواندن نبود: {exc}") from exc
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


# ─────────────────────────────────────────────────────────────────────────────
#  UI mixin
# ─────────────────────────────────────────────────────────────────────────────
class SecurityAuditMixin:
    """«🔐 Security» tab — score, findings and one-click fixes."""

    def _build_security(self):
        t = self.t_sec
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(2, weight=1)

        wrap = ctk.CTkFrame(t, fg_color="transparent")
        wrap.grid(row=0, column=0, rowspan=2, sticky="nsew", padx=10, pady=10)
        wrap.grid_columnconfigure(0, weight=1)
        wrap.grid_rowconfigure(1, weight=0)
        wrap.grid_rowconfigure(2, weight=1)

        # ── header ────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(wrap, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr,
            text="🧿 ارزیاب امنیتی ویندوز",
            font=ctk.CTkFont(family=ui_family(), size=18, weight="bold"),
            text_color=NEON_CYAN,
        ).grid(row=0, column=0, sticky="w")

        btns = ctk.CTkFrame(hdr, fg_color="transparent")
        btns.grid(row=0, column=1, sticky="e")
        self.btn_sec_scan = ctk.CTkButton(
            btns, text="🔍 اسکن امنیتی", width=140, height=32,
            fg_color=NEON_BLUE, hover_color="#1A60DD",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._sec_start_scan,
        )
        self.btn_sec_scan.pack(side="left", padx=3)
        ctk.CTkButton(
            btns, text="📋 کپی گزارش", width=120, height=30,
            command=self._sec_copy_report,
        ).pack(side="left", padx=3)
        ctk.CTkButton(
            btns, text="💾 ذخیره گزارش", width=120, height=30,
            command=self._sec_save_report,
        ).pack(side="left", padx=3)

        # ── score panel ───────────────────────────────────────────────────
        sp = ctk.CTkFrame(wrap, fg_color=BG_CARD, corner_radius=12,
                          border_width=1, border_color=BORDER)
        sp.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        sp.grid_columnconfigure(1, weight=1)

        self.lbl_sec_score = ctk.CTkLabel(
            sp, text="–", width=140,
            font=ctk.CTkFont(family=mono_family(), size=50, weight="bold"),
            text_color=TEXT_MUTED,
        )
        self.lbl_sec_score.grid(row=0, column=0, rowspan=2, padx=(18, 8), pady=10)

        right = ctk.CTkFrame(sp, fg_color="transparent")
        right.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=10)
        right.grid_columnconfigure(0, weight=1)
        self.lbl_sec_grade = ctk.CTkLabel(
            right, text="آماده اسکن — دکمه «🔍 اسکن امنیتی» را بزنید",
            font=ctk.CTkFont(family=ui_family(), size=16, weight="bold"),
            text_color=TEXT_PRIMARY, anchor="w",
        )
        self.lbl_sec_grade.grid(row=0, column=0, sticky="ew")
        self.bar_sec = ctk.CTkProgressBar(right, progress_color=NEON_GREEN, height=14)
        self.bar_sec.grid(row=1, column=0, sticky="ew", pady=(6, 2))
        self.bar_sec.set(0)
        self.lbl_sec_summary = ctk.CTkLabel(
            right, text="",
            font=ctk.CTkFont(family=ui_family(), size=13),
            text_color=TEXT_MUTED, anchor="w",
        )
        self.lbl_sec_summary.grid(row=2, column=0, sticky="ew")

        # ── findings list ─────────────────────────────────────────────────
        # NOTE: fg_color must be a solid color here — a transparent
        # CTkScrollableFrame is a known customtkinter bug that breaks
        # scrolling and clips the content (every other tab uses a solid
        # BG_HEADER for its scroll areas too).
        self._sec_list = ctk.CTkScrollableFrame(
            wrap, fg_color=BG_HEADER, corner_radius=10
        )
        self._sec_list.grid(row=2, column=0, sticky="nsew")
        self._sec_list.grid_columnconfigure(0, weight=1)
        self._sec_placeholder(
            "برای شروع بررسی امنیتی، دکمه «🔍 اسکن امنیتی» را بزنید.\n"
            "(اسکن چند ثانیه طول می‌کشد و به‌صورت خودکار اجرا نمی‌شود)"
        )

        self._sec_scanning = False
        self._sec_last_results = None
        self._sec_last_score = None

    # ── scan flow ─────────────────────────────────────────────────────────
    def _sec_placeholder(self, text: str):
        for w in self._sec_list.winfo_children():
            w.destroy()
        ctk.CTkLabel(
            self._sec_list, text=text, justify="center",
            font=ctk.CTkFont(family=ui_family(), size=14),
            text_color=TEXT_MUTED,
        ).pack(pady=24)

    def _sec_start_scan(self):
        if getattr(self, "_sec_scanning", False):
            return
        self._sec_scanning = True
        self.btn_sec_scan.configure(state="disabled", text="⏳ در حال اسکن…")
        self.lbl_sec_grade.configure(text="در حال بررسی امنیت سیستم…", text_color=TEXT_PRIMARY)
        self.lbl_sec_summary.configure(text="")
        try:
            self.bar_sec.configure(mode="indeterminate")
            self.bar_sec.start()
        except Exception:
            pass
        self._sec_placeholder("🔄 در حال بررسی امنیت سیستم… (چند ثانیه)")
        threading.Thread(target=self._sec_scan_worker, daemon=True).start()

    def _sec_scan_worker(self):
        try:
            raw = collect_raw()
        except Exception as exc:
            self.after(0, lambda: self._sec_scan_failed(str(exc)))
            return
        self.after(0, lambda: self._sec_show_results(raw))

    def _sec_scan_failed(self, msg: str):
        self._sec_scanning = False
        self.btn_sec_scan.configure(state="normal", text="🔍 اسکن امنیتی")
        try:
            self.bar_sec.stop()
            self.bar_sec.configure(mode="determinate")
            self.bar_sec.set(0)
        except Exception:
            pass
        self.lbl_sec_grade.configure(text="اسکن ناموفق بود", text_color="#E74C3C")
        self._sec_placeholder(f"اسکن امنیتی انجام نشد:\n{msg}")

    def _sec_show_results(self, raw: dict):
        try:
            self.bar_sec.stop()
            self.bar_sec.configure(mode="determinate")
        except Exception:
            pass
        self.btn_sec_scan.configure(state="normal", text="🔍 اسکن امنیتی")
        self._sec_scanning = False

        is_admin = bool(getattr(self, "is_admin_mode", False))
        results = evaluate_checks(raw, is_admin)
        score = compute_score(results)
        self._sec_last_results = results
        self._sec_last_score = score

        self.lbl_sec_score.configure(
            text=f"{score['percent']}", text_color=score["color"]
        )
        self.lbl_sec_grade.configure(
            text=f"وضعیت امنیتی: {score['grade']}  ({score['got']:.0f} از {score['mx']:.0f} امتیاز ممکن)",
            text_color=score["color"],
        )
        self.bar_sec.set(score["percent"] / 100.0)
        try:
            self.bar_sec.configure(progress_color=score["color"])
        except Exception:
            pass
        n_ok = sum(1 for r in results if r["status"] == "ok")
        n_warn = sum(1 for r in results if r["status"] == "warn")
        n_bad = sum(1 for r in results if r["status"] == "bad")
        n_unk = sum(1 for r in results if r["status"] == "unknown")
        summary = f"✔ {n_ok} سالم     ⚠ {n_warn} هشدار     ✖ {n_bad} ضعف جدی"
        if n_unk:
            summary += f"     ؟ {n_unk} نامشخص"
        self.lbl_sec_summary.configure(text=summary)

        if n_unk and not is_admin:
            note = "💡 برای بررسی کامل‌تر (BitLocker، Secure Boot، TPM) برنامه را با دسترسی مدیر اجرا کنید."
        else:
            note = ""
        self._sec_render(results, note)

    def _sec_render(self, results: "list[dict]", note: str = ""):
        for w in self._sec_list.winfo_children():
            w.destroy()

        if note:
            ctk.CTkLabel(
                self._sec_list, text=note, justify="right",
                font=ctk.CTkFont(family=ui_family(), size=12),
                text_color=NEON_AMBER,
            ).pack(fill="x", padx=4, pady=(2, 8))

        for cat_key, (icon, cat_fa) in SEC_CATEGORIES.items():
            items = [r for r in results if r["cat"] == cat_key]
            if not items:
                continue
            got = sum(r["points"] for r in items)
            mx = sum(r["weight"] for r in items if r["status"] != "unknown")
            pct = round(100 * got / mx) if mx else 0

            card = ctk.CTkFrame(self._sec_list, fg_color=BG_CARD, corner_radius=10,
                                border_width=1, border_color=BORDER)
            card.pack(fill="x", padx=4, pady=6)
            head = ctk.CTkFrame(card, fg_color="transparent")
            head.pack(fill="x", padx=12, pady=(8, 0))
            head.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(
                head, text=f"{icon} {cat_fa}",
                font=ctk.CTkFont(family=ui_family(), size=15, weight="bold"),
                text_color=TEXT_PRIMARY, anchor="w",
            ).grid(row=0, column=0, sticky="w")
            ctk.CTkLabel(
                head, text=f"{got:.0f}/{mx:.0f}",
                font=ctk.CTkFont(family=mono_family(), size=14, weight="bold"),
                text_color=NEON_GREEN if pct >= 85 else (NEON_AMBER if pct >= 60 else "#E74C3C"),
            ).grid(row=0, column=1, sticky="e")

            for r in items:
                row = ctk.CTkFrame(card, fg_color="transparent")
                row.pack(fill="x", padx=12, pady=(6, 0))
                row.grid_columnconfigure(0, weight=0)
                row.grid_columnconfigure(1, weight=1)
                row.grid_columnconfigure(2, weight=0)
                ctk.CTkLabel(
                    row, text=STATUS_ICON[r["status"]], width=26,
                    font=ctk.CTkFont(family=mono_family(), size=15, weight="bold"),
                    text_color=STATUS_COLOR[r["status"]],
                ).grid(row=0, column=0, sticky="w")
                ctk.CTkLabel(
                    row, text=r["name"], anchor="w",
                    font=ctk.CTkFont(family=ui_family(), size=14),
                    text_color=TEXT_PRIMARY,
                ).grid(row=0, column=1, sticky="w")
                ctk.CTkLabel(
                    row, text=f"{r['points']:.0f}/{r['weight']}",
                    font=ctk.CTkFont(family=mono_family(), size=13),
                    text_color=STATUS_COLOR[r["status"]],
                ).grid(row=0, column=2, sticky="e")

                sub = ctk.CTkFrame(card, fg_color="transparent")
                sub.pack(fill="x", padx=30, pady=(0, 2))
                sub.grid_columnconfigure(0, weight=1)
                ctk.CTkLabel(
                    sub, text=r["detail"], anchor="e", justify="right",
                    font=ctk.CTkFont(family=ui_family(), size=13),
                    text_color=STATUS_COLOR[r["status"]],
                ).grid(row=0, column=0, sticky="ew")

                if r["status"] in ("warn", "bad") and r["fix"]:
                    fixrow = ctk.CTkFrame(card, fg_color="transparent")
                    fixrow.pack(fill="x", padx=30, pady=(0, 2))
                    fixrow.grid_columnconfigure(0, weight=1)
                    ctk.CTkLabel(
                        fixrow, text=f"🛠 راه‌حل: {r['fix']}", anchor="e", justify="right",
                        font=ctk.CTkFont(family=ui_family(), size=13),
                        text_color=TEXT_MUTED,
                    ).grid(row=0, column=0, sticky="ew")
                    if r["fix_cmd"]:
                        ctk.CTkButton(
                            fixrow, text="🔧 اصلاح خودکار", width=120, height=26,
                            fg_color=NEON_AMBER, hover_color="#B45309",
                            text_color="#111827",
                            font=ctk.CTkFont(size=11, weight="bold"),
                            command=lambda c=dict(r): self._sec_run_fix(c),
                        ).grid(row=1, column=0, sticky="e", pady=(3, 0))

    # ── fixes / reports ───────────────────────────────────────────────────
    def _sec_run_fix(self, chk: dict):
        cmd = chk.get("fix_cmd")
        if not cmd:
            return
        if not messagebox.askyesno(
            "اجرای اصلاح خودکار",
            f"{chk['name']}\n\n{chk['fix']}\n\n"
            "این دستور با دسترسی مدیر اجرا می‌شود. ادامه می‌دهید؟",
        ):
            return
        inner = (
            "Try {\n" + cmd + "\n"
            "  Write-Host ''\n  Write-Host 'انجام شد. برای اعمال کامل ممکن است ری‌استارت لازم باشد.' -ForegroundColor Green\n"
            "} Catch {\n  Write-Host $_ | Out-String -ForegroundColor Red\n"
            "}\nWrite-Host ''\nRead-Host 'برای بستن Enter بزنید'"
        )
        enc = base64.b64encode(inner.encode("utf-16-le")).decode("ascii")
        try:
            if IS_WINDOWS and _runtime_is_admin():
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-EncodedCommand", enc],
                    creationflags=subprocess.CREATE_NEW_CONSOLE,
                )
            elif IS_WINDOWS:
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command",
                     f"Start-Process powershell -Verb RunAs -ArgumentList "
                     f"'-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand','{enc}'"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            else:
                messagebox.showinfo("اجرای اصلاح", cmd)
        except Exception as exc:
            log.debug("security fix launch failed: %s", exc)
            messagebox.showerror("اجرای اصلاح", f"اجرای دستور ممکن نشد:\n{exc}")
            return
        if messagebox.askyesno("اسکن مجدد", "اصلاح اجرا شد. اسکن امنیتی دوباره انجام شود؟"):
            self.after(2500, self._sec_start_scan)

    def _sec_report_text(self) -> "str | None":
        results, score = self._sec_last_results, self._sec_last_score
        if not results or not score:
            return None
        lines = [
            f"گزارش ارزیابی امنیتی ویندوز — Network Monitor v{APP_VERSION}",
            f"تاریخ: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}",
            f"نمره کلی: {score['percent']}/100  ({score['grade']})  —  {score['got']:.0f} از {score['mx']:.0f}",
            "=" * 52,
        ]
        for cat_key, (icon, cat_fa) in SEC_CATEGORIES.items():
            items = [r for r in results if r["cat"] == cat_key]
            if not items:
                continue
            got = sum(r["points"] for r in items)
            mx = sum(r["weight"] for r in items if r["status"] != "unknown")
            lines.append("")
            lines.append(f"{icon} {cat_fa}  —  {got:.0f}/{mx:.0f}")
            for r in items:
                lines.append(
                    f"  [{STATUS_ICON[r['status']]}] {r['name']} ({r['points']:.0f}/{r['weight']})"
                )
                if r["detail"]:
                    lines.append(f"        {r['detail']}")
                if r["status"] in ("warn", "bad") and r["fix"]:
                    lines.append(f"        راه‌حل: {r['fix']}")
        return "\n".join(lines)

    def _sec_copy_report(self):
        text = self._sec_report_text()
        if not text:
            messagebox.showinfo("کپی گزارش", "هنوز اسکنی انجام نشده است.")
            return
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("کپی گزارش", "گزارش در کلیپ‌بورد کپی شد.")

    def _sec_save_report(self):
        text = self._sec_report_text()
        if not text:
            messagebox.showinfo("ذخیره گزارش", "هنوز اسکنی انجام نشده است.")
            return
        try:
            from tkinter import filedialog

            path = filedialog.asksaveasfilename(
                defaultextension=".txt",
                initialfile=f"security_report_{datetime.datetime.now():%Y%m%d_%H%M}.txt",
                filetypes=[("Text", "*.txt")],
            )
            if not path:
                return
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            messagebox.showinfo("ذخیره گزارش", f"گزارش ذخیره شد:\n{path}")
        except Exception as exc:
            messagebox.showerror("ذخیره گزارش", f"ذخیره ممکن نشد:\n{exc}")
