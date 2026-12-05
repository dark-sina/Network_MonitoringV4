"""
netmon.ui_theme
────────────────
Design tokens (colors) and typography (font family resolution) shared
by every screen in the app.
"""
from netmon._base import *

# ─── Design tokens ────────────────────────────────────────────────────────
BG_ROOT = ("#D4DDE8", "#0C1117")
BG_SIDEBAR = ("#CDD5E3", "#0F1419")
BG_CARD = ("#E8EEF8", "#161B22")
BG_HEADER = ("#C5CED9", "#0D1117")
BORDER = ("#A8B5D1", "#30363D")

TEXT_PRIMARY = ("#2C3E50", "#E6EAEF")
TEXT_MUTED = ("#7A8FA3", "#8B949E")

NEON_CYAN = "#0891B2"
NEON_PINK = "#E84C89"
NEON_GREEN = "#2EA043"
NEON_AMBER = "#D97706"
NEON_PURPLE = "#A855F7"
NEON_BLUE = "#3B82F6"

ctk.set_appearance_mode("dark")

# ─── Typography ───────────────────────────────────────────────────────────
# Modern, eye-friendly font stack:
#   • UI text (titles, headings, labels): Segoe UI (native Windows 11 font)
#   • Data (tables, numbers, logs, charts): Cascadia Mono → Consolas → Courier New
# Both are resolved ONCE against the fonts actually installed on this machine.
FONT_UI = None
FONT_MONO = None


def ui_family() -> str:
    """Best available modern UI font (resolved once, cached)."""
    global FONT_UI
    if FONT_UI is not None:
        return FONT_UI
    FONT_UI = "Segoe UI"
    try:
        import tkinter as _tk
        from tkinter import font as _tkfont

        root = _tk._default_root
        if root is not None:
            fams = set(_tkfont.families())
            for fam in (
                "Segoe UI",
                "Segoe UI Variable Text",
                "Helvetica Neue",
                "DejaVu Sans",
                "Helvetica",
            ):
                if fam in fams:
                    FONT_UI = fam
                    break
    except Exception:
        pass
    return FONT_UI


def mono_family() -> str:
    """Best available monospace font for data (resolved once, cached)."""
    global FONT_MONO
    if FONT_MONO is not None:
        return FONT_MONO
    FONT_MONO = "Courier New"
    try:
        import tkinter as _tk
        from tkinter import font as _tkfont

        root = _tk._default_root
        if root is not None:
            fams = set(_tkfont.families())
            for fam in ("Cascadia Mono", "Consolas", "Courier New"):
                if fam in fams:
                    FONT_MONO = fam
                    break
    except Exception:
        pass
    return FONT_MONO


__all__ = [n for n in list(globals()) if not n.startswith("__")]
