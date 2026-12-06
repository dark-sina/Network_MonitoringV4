"""app4.settings — atomic JSON settings for the V4 app.

User state (window geometry, notification channels, the remote-panel PIN
hash) always lives in the per-user profile:

    %APPDATA%\\NetworkMonitor4\\netmon_settings4.json

That holds for a source checkout and for the packaged exe alike, so both see
the same settings and an install/upgrade can never wipe them. An existing
``netmon_settings4.json`` next to the code or next to the executable is
migrated on first load, so nobody loses their PIN, channels or window size.
"""

import json
import os
import shutil
import sys

APP_DIR_NAME = "NetworkMonitor4"
SETTINGS_NAME = "netmon_settings4.json"

DEFAULTS = {
    "language": "fa",
    "theme": "dark",
    "interval": 2.0,
    "autostart_monitor": True,
    "channels": [],
    "auto_game_mode": True,
    "auto_rules": [],
    "ping_hosts": [],            # persisted Ping Monitor hosts (like v3)
    "notify_events": {
        "cpu": 90,
        "ram": 90,
        "notify_on_error": True,
        "notify_status_summary": False,
    },
    "window": {"w": 1180, "h": 720, "maximized": False},
    "last_tab": "dashboard",
    # allow_lan=False keeps the panel on 127.0.0.1: opt-in, not opt-out.
    "uptime_targets": [],
    "uptime_enabled": True,
    # VPN / DNS-leak monitor: exit-IP change and leak alerts.
    "vpn_check_enabled": True,
    "vpn_alert_ip": True,
    "vpn_last_ip": "",
    "remote": {"enabled": False, "port": 8756, "pin_salt": "", "pin_hash": "",
               "allow_lan": False},
}


def _code_dir() -> str:
    return os.path.dirname(os.path.abspath(__file__))


def _user_dir() -> str:
    root = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(root, APP_DIR_NAME)
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        return _code_dir()          # last resort: keep the app working
    return path


def _settings_path() -> str:
    return os.path.join(_user_dir(), SETTINGS_NAME)


def _legacy_paths() -> list[str]:
    """Where older builds kept the file — checked once for migration."""
    paths: list[str] = []
    try:
        if getattr(sys, "frozen", False):
            exe_dir = os.path.dirname(sys.executable)
            paths.append(os.path.join(exe_dir, SETTINGS_NAME))
            paths.append(os.path.join(exe_dir, "_internal", SETTINGS_NAME))
    except Exception:
        pass
    paths.append(os.path.join(_code_dir(), SETTINGS_NAME))
    return paths


def _migrate_if_needed(path: str) -> None:
    """Copy an old settings file into the profile once, then leave it alone."""
    if os.path.exists(path):
        return
    for legacy in _legacy_paths():
        if os.path.abspath(legacy) == os.path.abspath(path):
            continue
        if not os.path.exists(legacy):
            continue
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            shutil.copy2(legacy, path)
            return
        except Exception:
            continue


def load_settings() -> dict:
    path = _settings_path()
    _migrate_if_needed(path)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = {}
    # Deep-merge so new default keys appear for existing users.
    merged = json.loads(json.dumps(DEFAULTS))  # deep copy
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k].update(v)
        else:
            merged[k] = v

    # Backwards compatibility: a config that already had the web panel enabled
    # was reachable from the LAN (the old default). Grandfather it so the phone
    # keeps working; a fresh config stays loopback-only until the user opts in.
    try:
        raw_remote = data.get("remote") if isinstance(data, dict) else None
        if isinstance(raw_remote, dict) and raw_remote.get("enabled") \
                and "allow_lan" not in raw_remote:
            merged.setdefault("remote", {})["allow_lan"] = True
    except Exception:
        pass
    return merged


def save_settings(settings: dict) -> bool:
    path = _settings_path()
    tmp = f"{path}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(settings, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except Exception:
        return False
