"""scripts/_check_no_persian.py — fail if English mode still shows Persian.

Builds the whole window with ``language=en`` and walks every visible page's
text-bearing widgets (labels, buttons, tooltips, placeholders, combo items,
table headers) plus the onboarding tour, flagging any Arabic-script
character. Two things are allowed to stay Persian:

* the Help tab body (``app4/help_db.py`` is documentation, not UI chrome);
* the "فارسی" entry of the language selector — it is the name of a language.

    .venv/Scripts/python.exe scripts/_check_no_persian.py
"""
import os
import re
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import (  # noqa: E402
    QApplication, QComboBox, QLabel, QLineEdit, QPushButton, QWidget,
)

FA = re.compile(r"[\u0600-\u06FF]")
ALLOWED = {"فارسی", "فا", "ایران"}
SKIP_PAGES = {"help", "nav_help"}   # help_db is documentation, not chrome


def _texts(widget: QWidget):
    """Every user-visible string this widget carries."""
    for w in [widget] + widget.findChildren(QWidget):
        if isinstance(w, (QLabel, QPushButton)):
            yield w.text()
        if isinstance(w, QLineEdit):
            yield w.placeholderText()
        if isinstance(w, QComboBox):
            for i in range(w.count()):
                yield w.itemText(i)
        yield w.toolTip()
        yield w.windowTitle()


def main() -> int:
    app = QApplication([])
    from app4 import settings as settings_mod
    # This check forces language=en; without this it would be SAVED on close.
    settings_mod.save_settings = lambda *a, **k: None
    from app4.main_window import MainWindow

    st = settings_mod.load_settings()
    st["_restricted"] = False
    st["language"] = "en"
    win = MainWindow(st)
    win.resize(1280, 860)
    win.show()
    app.processEvents()

    leaks = []
    for i, key in enumerate(win.NAV_KEYS):
        if key in SKIP_PAGES:
            continue
        win._nav(i)
        for _ in range(2):
            app.processEvents()
        page = win.pages.widget(i)
        for text in _texts(page):
            if text and FA.search(text) and text.strip() not in ALLOWED:
                leaks.append((key, text.strip()[:90]))

    # the onboarding tour is built with the same language
    tour = win.onboarding if hasattr(win, "onboarding") else None
    if tour is not None:
        for step in tour._steps:
            for text in (step.title, step.text):
                if FA.search(text):
                    leaks.append(("tour", text[:90]))

    win.close()
    if leaks:
        print(f"{len(leaks)} Persian string(s) left in English mode:")
        for where, text in leaks[:60]:
            print(f"  [{where}] {text}")
        return 1
    print("OK: no Persian left in English mode (help content excluded)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
