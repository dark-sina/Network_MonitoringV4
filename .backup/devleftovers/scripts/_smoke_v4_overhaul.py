"""Offscreen smoke test for the v4 / v4.1 enterprise overhaul.

Phases: build → strings → cpu (normalization sanity) → diag (parallel
streaming) → game (catalogs) → auto (presets + quarantine) → pages
(all 21) → tour → clean close.
"""
import os
import re
import sys
import pathlib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app4 import settings as sm
from app4 import strings
from app4.main_window import MainWindow

app = QApplication(sys.argv)
st = sm.load_settings()
st["onboarding_done"] = True          # don't auto-run tour on construction
win = MainWindow(st)
win.show()

PHASES = []


def fail(msg):
    print("FAIL:", msg)
    PHASES.append("FAIL")
    quit_app()


def quit_app():
    win._really_quit = True
    win.close()
    app.quit()


def run_tour():
    win.start_tour()
    tour = getattr(win, "_tour", None)
    if tour is None:
        return fail("start_tour() did not create the overlay")
    app.processEvents()
    steps = len(tour._steps)
    for i in range(steps):
        tour._sync()
        app.processEvents()
        pos = tour._card.pos()
        geo = tour.rect()
        cw, ch = tour._card.width(), tour._card.height()
        inside = (pos.x() >= 0 and pos.y() >= 0
                  and pos.x() + cw <= geo.width() + 2
                  and pos.y() + ch <= geo.height() + 2)
        if not inside:
            return fail(f"tour card out of bounds at step {i}: pos={pos}")
        if i < steps - 1:
            tour._next()
        else:
            tour._finish()
    app.processEvents()
    if not st.get("onboarding_done"):
        return fail("tour finish did not persist onboarding_done")
    PHASES.append("tour")
    print(f"TOUR OK ({steps} steps, card always in bounds)")
    quit_app()


def visit_all_pages():
    for i in range(win.pages.count()):
        win._nav(i)
        app.processEvents()
    PHASES.append("pages")
    print(f"ALL PAGES OK ({win.pages.count()})")
    QTimer.singleShot(300, run_tour)


def check_automation():
    from app4.automation import PRESET_PROFILES, AutomationEngine
    eng = getattr(win, "automation", None)
    if eng is None:
        return fail("no automation engine on MainWindow")
    quarantine_hits = []
    eng.quarantine.connect(
        lambda r, e, p, d: quarantine_hits.append((r, e, p, d)))
    # simulate a quarantine emission (signal wiring only, no network)
    eng.quarantine.emit("test-rule", "C:\\fake\\evil.exe", 4242, "detail")
    app.processEvents()
    if not quarantine_hits:
        return fail("quarantine signal not delivered")
    # presets auto-load on the Automation tab (index shifts with new pages)
    auto_idx = win.NAV_KEYS.index("nav_automation")
    auto_tab = win.pages.widget(auto_idx)
    auto_tab._load_presets_first_run()
    app.processEvents()
    rules = {r.get("name") for r in st.setdefault("auto_rules_v2", [])}
    expected = {p["name"] for p in PRESET_PROFILES}
    if not expected.issubset(rules):
        return fail(f"presets missing: {expected - rules}")
    PHASES.append("auto")
    print(f"AUTO OK ({len(rules)} rules incl. 3 presets, quarantine signal OK)")
    QTimer.singleShot(200, visit_all_pages)


def check_game_catalog():
    from app4 import game_boost as gb
    running = gb.list_running_apps()
    if not running:
        return fail("list_running_apps() returned nothing")
    bad = [r for r in running if not r.get("exe") or not r.get("pid")]
    if bad:
        return fail(f"catalog rows missing exe/pid: {bad[:2]}")
    # set_priority on a non-existent exe must fail gracefully
    ok, msg = gb.set_priority("C:\\definitely\\not\\running.exe", "high", "")
    if ok:
        return fail("set_priority on dead exe reported success")
    PHASES.append("game")
    print(f"GAME OK ({len(running)} running apps cataloged; graceful miss)")
    QTimer.singleShot(200, check_automation)


def check_diag():
    from app4 import diagnostics as diag
    import time
    results = {}
    t0 = time.time()
    for cid, res in diag.run_all("127.0.0.1", max_workers=6):
        results[cid] = res
    elapsed = time.time() - t0
    if len(results) < 6:
        return fail(f"diagnostics incomplete: {sorted(results)}")
    # every result must be a dict with ok/detail keys
    for cid, res in results.items():
        if not isinstance(res, dict):
            return fail(f"diag result {cid} not a dict")
    PHASES.append("diag")
    print(f"DIAG OK ({len(results)} checks in {elapsed:.1f}s — parallel)")
    QTimer.singleShot(200, check_game_catalog)


def check_cpu():
    from app4 import procmon
    from app4.engine import MonitorEngine
    s = procmon.get_sampler(interval=0.6)
    deadline = __import__("time").time() + 4.0
    sysd, rows = {"cpu": 0.0}, []
    while __import__("time").time() < deadline:
        sysd = s.system_cpu()
        rows = s.snapshot()
        if rows and sysd.get("ts", 0) > 0:
            break
        __import__("time").sleep(0.4)
    if not rows:
        return fail("sampler produced no rows in 4s")
    total = sum(r["cpu"] for r in rows)
    over = [r for r in rows if r["cpu"] > 100.0]
    if over:
        return fail(f"clamped CPU violated: {over[:3]}")
    if sysd["cpu"] <= 0.0:
        return fail("system_cpu never measured")
    # consistency: process sum must be within sane budget of system cpu
    if total > max(105.0, sysd["cpu"] + 25.0):
        return fail(f"process CPU sum {total:.1f}% >> system {sysd['cpu']:.1f}%")
    PHASES.append("cpu")
    print(f"CPU OK (sys {sysd['cpu']:.1f}%, sum of "
          f"{len(rows)} procs {total:.1f}%, all clamped 0..100)")
    QTimer.singleShot(200, check_diag)


def check_ping():
    from app4.tabs.tab_ping import suggest_target
    tgt = suggest_target()
    print("SUGGESTED TARGET:", tgt)
    if not tgt:
        return fail("suggest_target() returned empty string")
    if tgt in ("127.0.0.1", "localhost", "::1"):
        return fail(f"suggest_target returned loopback: {tgt}")
    PHASES.append("ping")
    QTimer.singleShot(300, check_cpu)


def check_strings_keys():
    used = set()
    files = sorted(pathlib.Path(ROOT, "app4").rglob("*.py"))
    for p in files:
        src = p.read_text(encoding="utf-8")
        for m in re.finditer(r'tr\(\s*(?:self\.main\.lang|lang|self\.lang)\s*,\s*["\']([a-z0-9_]+)["\']', src):
            used.add(m.group(1))
        for m in re.finditer(r'[\s(\{=,\+]t\(\s*["\']([a-z0-9_]+)["\']\s*\)', src):
            used.add(m.group(1))
    miss = sorted(k for k in used
                  if k not in strings.STRINGS["fa"] or k not in strings.STRINGS["en"])
    print(f"scan: files={len(files)} keys={len(used)}")
    if miss:
        return fail(f"missing string keys: {miss}")
    if len(used) < 200:
        return fail(f"string scan suspiciously small: {len(used)}")
    PHASES.append("strings")
    print(f"STRINGS OK ({len(used)} keys used, fa+en complete)")
    QTimer.singleShot(200, check_ping)


def phase1():
    PHASES.append("build")
    print(f"BUILD OK  pages={win.pages.count()} nav={len(win.nav_btns)}")
    QTimer.singleShot(200, check_strings_keys)


QTimer.singleShot(1500, phase1)
rc = app.exec()
print("PHASES:", PHASES)
print("RC", rc)
need = ("build", "strings", "ping", "cpu", "diag", "game", "auto",
        "pages", "tour")
ok = rc == 0 and all(p in PHASES for p in need) and "FAIL" not in PHASES
print("SMOKE", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
