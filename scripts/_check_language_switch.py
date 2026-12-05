"""scripts/_check_language_switch.py — headless regression check.

Verifies the two fixes that cannot be seen by compiling:
  1. a snapshot still reaches the dashboard after the language rebuild
     (the engine used to stay wired to the destroyed page), and
  2. every onboarding step resolves to its page by NAV key, in normal and
     restricted mode.

Runs offscreen, opens no window:
    .venv/Scripts/python.exe scripts/_check_language_switch.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402


def snap(cpu=42.0):
    return dict(cpu_total=cpu, ram_used=55.0, dl=1024.0, ul=2048.0,
                cpu_cores=[1.0, 2.0], ram_total_gb=16.0, uptime="1 ساعت",
                host="host", host_ip="1.2.3.4", time="12:00:00",
                top=[("proc", 1.0, 2.0, 1)])


def main() -> int:
    app = QApplication([])
    from app4 import settings as settings_mod
    settings_mod.save_settings = lambda *a, **k: None   # never touch real settings
    from app4.main_window import MainWindow
    from app4.onboarding import OnboardingOverlay

    failures = []

    for restricted in (False, True):
        st = settings_mod.load_settings()
        st["_restricted"] = restricted
        win = MainWindow(st)
        try:
            win._on_snapshot(snap(42.0))
            before = win.dashboard._metric["cpu"]["value"].text()
            win.apply_language("en")
            win._on_snapshot(snap(77.0))
            after = win.dashboard._metric["cpu"]["value"].text()
            mode = "restricted" if restricted else "admin"
            print(f"[{mode}] cpu before={before!r} after={after!r} "
                  f"pages={len(win.NAV_KEYS)}")
            if "77" not in after:
                failures.append(f"[{mode}] dashboard froze after language switch")

            ov = OnboardingOverlay(win, st)
            for i, step in enumerate(ov._steps):
                target = step.finder()
                if target is None:
                    failures.append(f"[{mode}] tour step {i} {step.title}: no page")
                else:
                    key = win.NAV_KEYS[win.pages.indexOf(target)] \
                        if win.pages.indexOf(target) >= 0 else None
                    print(f"[{mode}] step {i} {step.title} -> {key}")
            ov.deleteLater()
        finally:
            win.close()

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print(" -", f)
        return 1
    print("\nOK: dashboard survives language switch, all tour steps resolve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
