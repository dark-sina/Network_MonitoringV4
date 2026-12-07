"""Build the single-file Windows installer (dist/NetworkMonitor-Setup-<ver>.exe).

Steps
─────
1. read the version from ``app4/__init__.py`` (single source of truth);
2. run PyInstaller with ``network_monitor4.spec`` (skipped with --skip-build);
3. run Inno Setup's ``ISCC.exe`` on ``installer/NetworkMonitor.iss``.

Usage
─────
    .venv\\Scripts\\python.exe scripts\\make_installer.py
    .venv\\Scripts\\python.exe scripts\\make_installer.py --skip-build

The output name is fixed: ``netmon/updater.py`` looks for exactly
``NetworkMonitor-Setup-<version>.exe`` among the release assets.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ISS = os.path.join(ROOT, "installer", "NetworkMonitor.iss")
PYPROJECT_BUILD = os.path.join(ROOT, "dist", "NetworkMonitor4", "NetworkMonitor4.exe")

ISCC_CANDIDATES = [
    os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
    r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    r"C:\Program Files\Inno Setup 6\ISCC.exe",
]


def app_version() -> str:
    path = os.path.join(ROOT, "app4", "__init__.py")
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r'APP4_VERSION\s*=\s*"([^"]+)"', line.strip())
            if m:
                return m.group(1)
    raise SystemExit("could not read APP4_VERSION from app4/__init__.py")


def find_iscc() -> str:
    for cand in ISCC_CANDIDATES:
        if os.path.isfile(cand):
            return cand
    raise SystemExit(
        "Inno Setup not found. Install it with:\n"
        "    winget install --id JRSoftware.InnoSetup -e --source winget"
    )


def run(cmd: list[str]) -> int:
    print("+", " ".join(cmd), flush=True)
    return subprocess.call(cmd, cwd=ROOT)


def main() -> int:
    skip_build = "--skip-build" in sys.argv[1:]
    ver = app_version()
    print(f"Network Monitor {ver}")

    if not skip_build:
        t0 = time.time()
        code = run([sys.executable, "-m", "PyInstaller", "--noconfirm",
                    "network_monitor4.spec"])
        print(f"PyInstaller: {code} ({time.time() - t0:.0f}s)")
        if code:
            return code
    elif not os.path.isfile(PYPROJECT_BUILD):
        raise SystemExit("dist/NetworkMonitor4 is missing — run without --skip-build")

    # Remove runtime data the app may have written into the build dir so it is
    # never shipped to users (logs, history DB, rules, settings).
    build_dir = os.path.join(ROOT, "dist", "NetworkMonitor4")
    for name in ("netmon.log", "netmon.log.1", "netmon.log.2", "netmon.log.3",
                 "netmon_history.db", "automation_rules.json",
                 "custom_game_servers.json", "netmon_settings.json"):
        p = os.path.join(build_dir, name)
        try:
            if os.path.isfile(p):
                os.remove(p)
        except OSError:
            pass
    # Also strip any stray __pycache__ / .pyc under the build.
    for dirpath, dirnames, filenames in os.walk(build_dir):
        for d in list(dirnames):
            if d == "__pycache__":
                import shutil
                shutil.rmtree(os.path.join(dirpath, d), ignore_errors=True)
                dirnames.remove(d)
        for f in filenames:
            if f.endswith(".pyc"):
                try:
                    os.remove(os.path.join(dirpath, f))
                except OSError:
                    pass

    iscc = find_iscc()
    t0 = time.time()
    code = run([iscc, "/Qp", f"/DAppVer={ver}", ISS])
    print(f"ISCC: {code} ({time.time() - t0:.0f}s)")
    if code:
        return code

    out = os.path.join(ROOT, "dist", f"NetworkMonitor-Setup-{ver}.exe")
    if not os.path.isfile(out):
        raise SystemExit(f"installer not produced: {out}")
    size = os.path.getsize(out) / (1024 * 1024)
    print(f"\nOK  {os.path.relpath(out, ROOT)}  ({size:.0f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
