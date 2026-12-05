"""app4.settings — atomic JSON settings for the V4 app.

Stored at netmon_settings4.json beside the app (or exe when frozen),
mirroring the v3 persistence pattern.
"""

import json
import os
import sys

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
    "remote": {"enabled": False, "port": 8756, "pin_salt": "", "pin_hash": ""},
}


def _settings_path() -> str:
    if getattr(sys, "frozen", False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "netmon_settings4.json")


def load_settings() -> dict:
    try:
        with open(_settings_path(), encoding="utf-8") as fh:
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
