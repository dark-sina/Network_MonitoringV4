"""app4.wifi_manager — advanced Wi-Fi management (request #4).

Parses ``netsh wlan`` output (English + Persian Windows). Pure functions;
UI workers wrap these.

* ``interfaces()``  — state, SSID, BSSID, radio type, band, channel,
  signal %, approximate dBm, auth/encryption, tx/rx rate.
* ``networks()``    — nearby APs (SSID, BSSID, ch, band, signal, auth).
* ``connect(ssid, profile)`` / ``disconnect()`` — quick actions.
* ``export_profile(ssid, path)`` — Wireless XML profile export.
* ``import_profile(path)`` — add a profile from XML.
* ``reset_adapter()`` — disable/enable cycle via netsh (admin).
"""
import os
import re
import subprocess

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _run(cmd: list[str], timeout: int = 15) -> tuple[bool, str]:
    try:
        res = subprocess.run(cmd, capture_output=True, text=True,
                             timeout=timeout, creationflags=CREATE_NO_WINDOW)
        return res.returncode == 0, (res.stdout or "") + (res.stderr or "")
    except Exception as exc:
        return False, str(exc)


def _pct_to_dbm(pct: int) -> int:
    """Standard (good-enough) ASP → dBm approximation."""
    return max(-100, min(-40, int(pct / 2) - 100))


def _band_from_channel(ch: int | None) -> str:
    if ch is None:
        return "—"
    if ch <= 14:
        return "2.4 GHz"
    if ch <= 196:
        return "5 GHz"
    return "6 GHz"


def interfaces() -> list[dict]:
    ok, out = _run(["netsh", "wlan", "show", "interfaces"])
    if not ok:
        return []
    result: list[dict] = []
    cur: dict = {}
    for raw in out.splitlines():
        line = raw.strip()
        if ":" not in line:
            continue
        # netsh pads the label ("Name                   : Wi-Fi"), so the
        # old startswith("Name:") check never matched and the table was empty.
        k, v = (x.strip() for x in line.split(":", 1))
        if k in ("Name", "نام"):
            if cur:
                result.append(cur)
            cur = {"name": v}
            continue
        if not cur:
            continue
        if "Description" in k or "توضیحات" in k:
            cur["desc"] = v
        elif "State" in k or "وضعیت" in k:
            cur["state"] = v
        elif "BSSID" in k:
            cur["bssid"] = v
        elif "SSID" in k:
            cur["ssid"] = v
        elif "Radio type" in k or "نوع رادیو" in k:
            cur["radio"] = v
        elif "Channel" in k and "باند" not in k and "کانال" not in k:
            cur["channel"] = int(v.split()[0]) if v.split() else None
            if cur["channel"] is None:
                cur.pop("channel")
        elif "Signal" in k or "سیگنال" in k:
            m = re.search(r"(\d+)\s*%", v)
            if m:
                pct = int(m.group(1))
                cur["signal_pct"] = pct
                cur["dbm"] = _pct_to_dbm(pct)
        elif "Authentication" in k or "احراز" in k:
            cur["auth"] = v
        elif "Encryption" in k or "رمزنگاری" in k:
            cur["cipher"] = v
        elif ("Receive rate" in k or "دریافت" in k) and v.split():
            cur["rx"] = v.split()[0]
        elif ("Transmit rate" in k or "ارسال" in k) and v.split():
            cur["tx"] = v.split()[0]
    if cur:
        result.append(cur)
    for r in result:
        r.setdefault("band", _band_from_channel(r.get("channel")))
        r.setdefault("signal_pct", 0)
        r.setdefault("dbm", -100)
    return result


def networks() -> list[dict]:
    ok, out = _run(["netsh", "wlan", "show", "networks", "mode=bssid"],
                   timeout=20)
    nets: list[dict] = []
    if not ok:
        return nets
    cur: dict = {}
    for raw in out.splitlines():
        line = raw.strip()
        if line.startswith("SSID ") and ":" in line:
            if cur:
                nets.append(cur)
                cur = {}
            cur["ssid"] = line.split(":", 1)[1].strip() or "(hidden)"
        elif line.startswith("BSSID") and ":" in line and cur:
            cur["bssid"] = line.split(":", 1)[1].strip()
        elif cur and ":" in line:
            k, v = (x.strip() for x in line.split(":", 1))
            if k.startswith("Authentication"):
                cur["auth"] = v
            elif k.startswith("Encryption"):
                cur["cipher"] = v
            elif k.startswith("Signal"):
                import re
                m = re.search(r"(\d+)\s*%", v)
                if m:
                    pct = int(m.group(1))
                    cur["signal_pct"] = pct
                    cur["dbm"] = _pct_to_dbm(pct)
            elif k.startswith("Channel"):
                try:
                    cur["channel"] = int(v.split()[0])
                except Exception:
                    pass
        elif line.startswith("BSSID") and cur:
            pass
    if cur and cur.get("ssid"):
        nets.append(cur)
    for n in nets:
        n.setdefault("band", _band_from_channel(n.get("channel")))
        n.setdefault("signal_pct", 0)
        # security audit flag (request #4): WPA2/WPA3 = good, WEP/open = bad
        auth = (n.get("auth") or "").upper()
        n["security_ok"] = "WPA" in auth  # WPA2/WPA3 match; OPEN/WEP don't
    nets.sort(key=lambda n: -n.get("signal_pct", 0))
    return nets


def connect(ssid: str, profile: str | None = None) -> tuple[bool, str]:
    profile = profile or ssid
    return _run(["netsh", "wlan", "connect", f"name={profile}",
                 f"ssid={ssid}"], timeout=25)


def disconnect() -> tuple[bool, str]:
    return _run(["netsh", "wlan", "disconnect"], timeout=15)


def profiles() -> list[str]:
    ok, out = _run(["netsh", "wlan", "show", "profiles"])
    names: list[str] = []
    if ok:
        for line in out.splitlines():
            if ":" in line and ("All User Profile" in line or "پروفایل" in line):
                names.append(line.split(":", 1)[1].strip())
    return names


def export_profile(ssid: str, dest_dir: str = ".") -> tuple[bool, str]:
    """Export the profile XML (key=clear needs admin)."""
    return _run(["netsh", "wlan", "export", "profile", f"name={ssid}",
                 f"folder={dest_dir}"], timeout=20)


def import_profile(path: str) -> tuple[bool, str]:
    return _run(["netsh", "wlan", "add", "profile",
                 f"filename={path}", "user=all"], timeout=20)


def reset_adapter(interface: str | None = None) -> tuple[bool, str]:
    """Disable + enable the adapter (admin). Uses wlan interface name."""
    if os.name != "nt":
        return False, "windows only"
    iface = interface
    if not iface:
        ifs = interfaces()
        iface = ifs[0]["name"] if ifs else "Wi-Fi"
    ok1, o1 = _run(["netsh", "interface", "set", "interface",
                    f"name={iface}", "admin=disabled"], timeout=20)
    import time
    time.sleep(1.5)
    ok2, o2 = _run(["netsh", "interface", "set", "interface",
                    f"name={iface}", "admin=enabled"], timeout=20)
    return (ok1 and ok2), f"reset {iface}: disable={ok1} enable={ok2}"
