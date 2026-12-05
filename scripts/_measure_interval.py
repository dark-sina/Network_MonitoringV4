"""scripts/_measure_interval.py — measure the engine's real tick interval.

The engine claims "≈ interval, never busier than that". This runs it for a
few seconds and prints the gaps between snapshots, so the claim is measured
instead of assumed.

    .venv/Scripts/python.exe scripts/_measure_interval.py [seconds] [interval]
"""
import os
import statistics
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import QCoreApplication, QTimer  # noqa: E402

from app4 import engine as engine_mod  # noqa: E402


def main() -> int:
    run_for = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
    interval = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0

    app = QCoreApplication([])
    eng = engine_mod.MonitorEngine(interval=interval)
    stamps: list[float] = []
    eng.snapshot.connect(lambda *_a: stamps.append(time.monotonic()))
    eng.start()

    done = {"v": False}
    QTimer.singleShot(int(run_for * 1000), lambda: done.update(v=True))
    while not done["v"]:
        app.processEvents()
        time.sleep(0.02)
    eng.stop()
    eng.wait(2000)

    if len(stamps) < 3:
        print(f"only {len(stamps)} snapshots in {run_for}s — engine too slow to judge")
        return 1
    gaps = [b - a for a, b in zip(stamps, stamps[1:])]
    print(f"interval={interval}s  snapshots={len(stamps)}  window={run_for}s")
    print(f"  gap min={min(gaps):.3f}s  mean={statistics.fmean(gaps):.3f}s  "
          f"max={max(gaps):.3f}s")
    print(f"  effective rate={len(stamps) / (stamps[-1] - stamps[0]):.2f}/s "
          f"(target {1 / interval:.2f}/s)")
    worst = max(gaps) / interval
    print(f"  worst gap / interval = {worst:.2f}x")
    return 0 if worst <= 2.0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
