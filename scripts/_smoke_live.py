"""scripts/_smoke_live.py — live end-to-end smoke test (offscreen, no clicks).

Starts the real engine, waits for live snapshots, then exercises the pieces
that only fail with real data: dashboard labels, per-app traffic rows, the
process table, history write throttling, the Game Boost catalog, theme
switching and every page's build. Exits non-zero on the first failure.

    .venv/Scripts/python.exe scripts/_smoke_live.py
"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

fails: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {name}{(' — ' + detail) if detail else ''}")
    if not ok:
        fails.append(name)


def pump(app, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.02)


def main() -> int:
    app = QApplication([])
    from app4 import settings as settings_mod
    settings_mod.save_settings = lambda *a, **k: None   # never touch real settings
    from app4.main_window import MainWindow

    st = settings_mod.load_settings()
    st["_restricted"] = False
    win = MainWindow(st)
    win.resize(1280, 860)
    win.show()
    app.processEvents()

    print("engine")
    win.start_engine()
    pump(app, 5.0)
    check("engine thread running", bool(win.engine and win.engine.isRunning()))
    snap = win.engine.last_snapshot if win.engine else None
    check("snapshot received", snap is not None)
    if snap:
        check("cpu value is a number", isinstance(snap.get("cpu_total"), (int, float)),
              str(snap.get("cpu_total")))
        check("uptime formatted", bool(snap.get("uptime")), str(snap.get("uptime")))

    print("pages")
    for i, key in enumerate(win.NAV_KEYS):
        win._nav(i)
        pump(app, 0.15)
        ok = win.pages.widget(i) is not None
        check(f"page builds: {key}", ok)

    print("per-app traffic")
    win._nav(win.NAV_KEYS.index("nav_netmon"))
    pump(app, 1.2)
    tab = win.pages.widget(win.NAV_KEYS.index("nav_netmon"))
    rows = tab._sampler.snapshot()
    check("net usage has rows", len(rows) > 0, f"{len(rows)} rows")
    check("rows carry the estimated flag", all("estimated" in r for r in rows))

    print("process table")
    win._nav(win.NAV_KEYS.index("nav_processes"))
    pump(app, 1.2)
    ptab = win.pages.widget(win.NAV_KEYS.index("nav_processes"))
    check("process table filled", ptab.table.rowCount() > 0,
          f"{ptab.table.rowCount()} rows")
    ptab.search.setText("svc")
    pump(app, 0.3)
    filtered = ptab.table.rowCount()
    check("search filters rows", filtered >= 1, f"{filtered} after filter")
    ptab.search.setText("")
    pump(app, 0.3)

    print("history throttle")
    # Use a throwaway database: a smoke test must not append fake rows to the
    # user's real traffic history.
    import tempfile
    from netmon.history_db import HistoryDB
    win.history = HistoryDB(os.path.join(tempfile.mkdtemp(), "smoke.db"))
    before = len(win.history.bandwidth_since(86400)) if win.history else 0
    snapd = {"dl": 1.0, "ul": 2.0}
    win._last_hist_write = 0.0
    win._record_history(snapd)
    win._record_history(snapd)
    win._record_history(snapd)
    after = len(win.history.bandwidth_since(86400)) if win.history else 0
    check("3 fast writes produced 1 row", after - before == 1, f"+{after - before}")

    print("game boost")
    win._nav(win.NAV_KEYS.index("nav_game"))
    pump(app, 2.0)
    gtab = win.pages.widget(win.NAV_KEYS.index("nav_game"))
    gtab._scan()                      # what the "Scan games" button does
    pump(app, 4.0)
    running = list(getattr(gtab, "_running_rows", []))
    check("running-app picker filled", len(running) > 0, f"{len(running)} apps")
    check("running rows all have an exe", all(e for _n, e, _r in running))
    exes = [e for _n, e, _r in running]
    check("picker has no duplicate exe", len(exes) == len(set(exes)))
    check("running rows carry RAM", any(r > 0 for _n, _e, r in running))
    gtab._scan_installed()
    pump(app, 6.0)
    check("installed catalog non-empty", len(gtab._catalog) > 0,
          f"{len(gtab._catalog)} entries")

    print("theme + language switch")
    win.apply_theme("light")
    check("light theme applies", bool(win.styleSheet()))
    win.apply_theme("dark")
    check("dark theme applies", bool(win.styleSheet()))

    print("shutdown")
    win.stop_engine()
    check("engine stopped", win.engine is None)
    win.close()
    pump(app, 0.3)

    print(f"\n{len(fails)} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
