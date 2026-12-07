"""scripts/_check_layout.py — catch pages that overflow horizontally.

Every page is wrapped in a QScrollArea, so a page-level minimumSizeHint says
nothing; the real symptom is an ACTIVE horizontal scrollbar because the inner
content is wider than the viewport (that is how the Game Boost toolbar lost
"High Performance" on the left edge in RTL).

    .venv/Scripts/python.exe scripts/_check_layout.py [width] [height]
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402


def _explain(scrolls) -> None:
    """Print what is forcing the inner content wider than the viewport."""
    for sa in scrolls:
        inner = sa.widget()
        if inner is None:
            continue
        lay = inner.layout()
        print(f"    inner: minHint={inner.minimumSizeHint().width()} "
              f"hint={inner.sizeHint().width()} w={inner.width()} "
              f"viewport={sa.viewport().width()}")
        if lay is None:
            continue
        for i in range(lay.count()):
            item = lay.itemAt(i)
            child = item.widget()
            if child is None:
                print(f"    [{i}] layout")
                continue
            text = ""
            for attr in ("text", "currentText"):
                try:
                    text = (getattr(child, attr)() or "").replace("\n", " ")
                except Exception:
                    text = ""
                if text:
                    break
            print(f"    [{i}] {type(child).__name__:<16} "
                  f"minHint={child.minimumSizeHint().width():>4} "
                  f"hint={child.sizeHint().width():>4} "
                  f"w={child.width():>4}  {text[:34]}")


def main() -> int:
    width = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 1280
    height = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 860
    explain = "explain" in sys.argv

    app = QApplication([])
    from app4 import settings as settings_mod
    # MainWindow.closeEvent saves settings; a check must never do that.
    settings_mod.save_settings = lambda *a, **k: None
    from app4.main_window import MainWindow

    restricted = "restricted" in sys.argv
    st = settings_mod.load_settings()
    st["_restricted"] = restricted
    win = MainWindow(st)
    win.resize(width, height)
    win.show()
    app.processEvents()

    print(f"window {win.width()}x{win.height()}  "
          f"page viewport ~{win.pages.width()}px")

    bad = []
    for i, key in enumerate(win.NAV_KEYS):
        win._nav(i)
        for _ in range(2):
            app.processEvents()
        page = win.pages.widget(i)
        scrolls = page.findChildren(QScrollArea)
        worst = None
        for sa in scrolls:
            bar = sa.horizontalScrollBar()
            inner = sa.widget()
            if inner is None:
                continue
            overflow = bar.maximum() > 0 and bar.isVisible()
            need = inner.width() if bar.maximum() > 0 else sa.viewport().width()
            if overflow and (worst is None or need - sa.viewport().width() >
                             worst[0] - worst[1]):
                worst = (need, sa.viewport().width())
        if worst:
            bad.append((key, worst[0], worst[1]))
            print(f"  {key:<16} content {worst[0]:>5}px / view {worst[1]}px  "
                  f"OVERFLOW +{worst[0] - worst[1]}px")
            if explain:
                _explain(scrolls)
        else:
            print(f"  {key:<16} ok")

    if restricted:
        # 3.1: admin-only actions on visible pages must be disabled, not fail.
        game = win.pages.widget(win.NAV_KEYS.index("nav_game"))
        from PySide6.QtWidgets import QPushButton
        btns = game.findChildren(QPushButton)
        off = [b for b in btns if not b.isEnabled()]
        print(f"  restricted: {len(off)}/{len(btns)} Game Boost buttons disabled")
        if len(off) < 8:
            print("  FAIL: admin-only actions are still clickable")
            bad.append(("nav_game/restricted", len(off), 8))

    win.close()
    if bad:
        print(f"\n{len(bad)} page(s) overflow horizontally")
        return 1
    print("\nOK: no page overflows horizontally")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
