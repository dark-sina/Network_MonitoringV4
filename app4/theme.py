"""app4.theme — unified design-token + Qt Palette + QSS theme engine (v4).

Fixes the "random black/white flash" class of bugs: every widget class —
including popups (QMenu, QComboBox dropdown, tooltips) and dialogs — is
pinned to the active palette both via QPalette (the ground truth Qt uses
when no stylesheet rule matches) and via explicit QSS rules (which win
when they exist). No widget ever falls through to the OS default look.

Design tokens mirror the v3.4.5 neon/eye-friendly palette.
"""
from PySide6.QtGui import QColor, QPalette
from PySide6.QtCore import Qt

# ─── Design tokens (dark / light) — mirrors netmon.ui_theme v3.4.5 ─────────
_DARK = {
    "root": "#0C1117", "sidebar": "#0F1419", "card": "#161B22",
    "header": "#0D1117", "border": "#30363D", "text": "#E6EAEF",
    "muted": "#8B949E", "accent": "#0891B2", "accent_hover": "#0BA5C4",
    "green": "#2EA043", "red": "#EF4444", "amber": "#D97706",
    "purple": "#A855F7", "input": "#10161F", "selection": "#123B4A",
    "menu": "#161B22", "tooltip_bg": "#1C2430", "tooltip_fg": "#E6EAEF",
    "window_stroke": "#30363D", "disabled": "#56606B",
}
_LIGHT = {
    "root": "#D4DDE8", "sidebar": "#CDD5E3", "card": "#E8EEF8",
    "header": "#C5CED9", "border": "#A8B5D1", "text": "#2C3E50",
    "muted": "#7A8FA3", "accent": "#0891B2", "accent_hover": "#0AA0C0",
    "green": "#2EA043", "red": "#DC2626", "amber": "#D97706",
    "purple": "#A855F7", "input": "#EDF2FA", "selection": "#BFECF6",
    "menu": "#F2F6FC", "tooltip_bg": "#FFF8E1", "tooltip_fg": "#2C3E50",
    "window_stroke": "#A8B5D1", "disabled": "#8fa0b5",
}
PALETTES = {"dark": _DARK, "light": _LIGHT}


def palette_colors(name: str) -> dict:
    return PALETTES.get(name, _DARK)


def build_qpalette(name: str) -> QPalette:
    """Ground-truth palette so popups/dialogs never render black/white."""
    p = palette_colors(name)
    pal = QPalette()
    pal.setColor(QPalette.Window, QColor(p["root"]))
    pal.setColor(QPalette.WindowText, QColor(p["text"]))
    pal.setColor(QPalette.Base, QColor(p["input"]))
    pal.setColor(QPalette.AlternateBase, QColor(p["card"]))
    pal.setColor(QPalette.Text, QColor(p["text"]))
    pal.setColor(QPalette.Button, QColor(p["card"]))
    pal.setColor(QPalette.ButtonText, QColor(p["text"]))
    pal.setColor(QPalette.ToolTipBase, QColor(p["tooltip_bg"]))
    pal.setColor(QPalette.ToolTipText, QColor(p["tooltip_fg"]))
    pal.setColor(QPalette.Highlight, QColor(p["accent"]))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    pal.setColor(QPalette.PlaceholderText, QColor(p["muted"]))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(p["disabled"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(p["disabled"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(p["disabled"]))
    return pal


def build_qss(theme_name: str = "dark") -> str:
    p = palette_colors(theme_name)
    return f"""
* {{
    font-family: "Segoe UI", "Vazirmatn", "Tahoma";
    font-size: 13px;
    color: {p['text']};
    selection-background-color: {p['selection']};
    selection-color: {p['text']};
}}
QMainWindow, QDialog, QWidget#Root {{ background: {p['root']}; }}
QWidget {{ background: transparent; }}
QLabel {{ background: transparent; }}
QLabel#H1 {{ font-size: 20px; font-weight: 700; }}
QLabel#H2 {{ font-size: 15px; font-weight: 600; }}
QLabel#H3 {{ font-size: 13px; font-weight: 600; }}
QLabel#Glyph {{ font-size: 22px; }}
QLabel#Muted {{ color: {p['muted']}; }}
QFrame#GuideItem {{
    background: {p['root']}; border: 1px solid {p['border']};
    border-radius: 8px;
}}
QFrame#Stat {{
    background: {p['root']}; border: 1px solid {p['border']};
    border-radius: 8px;
}}
QLabel#Metric {{ font-size: 26px; font-weight: 700; color: {p['accent']}; }}
QLabel#NavGroup {{
    color: {p['accent']}; font-size: 11px; font-weight: 700;
    padding: 10px 12px 2px 12px;
}}

/* ── Sidebar ─────────────────────────────────────────── */
QWidget#Sidebar {{ background: {p['sidebar']}; border-left: 1px solid {p['border']}; }}
QPushButton#Nav {{
    text-align: right; padding: 8px 14px; border: none; border-radius: 8px;
    background: transparent; color: {p['muted']}; font-size: 14px;
}}
QPushButton#Nav:hover {{ background: {p['card']}; color: {p['text']}; }}
QPushButton#Nav:checked {{
    background: {p['card']}; color: {p['accent']}; font-weight: 700;
    border-right: 3px solid {p['accent']};
}}

/* ── Cards / frames ──────────────────────────────────── */
QFrame#Card, QWidget#Card {{
    background: {p['card']}; border: 1px solid {p['border']}; border-radius: 10px;
}}

/* ── Onboarding tour (request #8) ────────────────────── */
QWidget#TourCard {{
    background: {p['card']};
    border: 2px solid {p['accent']};
    border-radius: 14px;
}}
QLabel#TourDots {{
    color: {p['accent']}; font-size: 11px; font-weight: 700;
    letter-spacing: 4px; padding: 2px 4px;
}}
QLabel#TourText {{
    font-size: 13px; color: {p['text']}; line-height: 150%;
}}

/* ── Buttons ─────────────────────────────────────────── */
QPushButton {{
    background: {p['card']}; border: 1px solid {p['border']};
    border-radius: 8px; padding: 7px 14px; color: {p['text']};
}}
QPushButton:hover {{ border-color: {p['accent']}; color: {p['accent']}; }}
QPushButton#Primary {{ background: {p['accent']}; border: none; color: #FFFFFF; font-weight: 600; }}
QPushButton#Primary:hover {{ background: {p['accent_hover']}; color: #FFFFFF; }}
QPushButton#Danger {{ background: transparent; border: 1px solid {p['red']}; color: {p['red']}; }}
QPushButton#Danger:hover {{ background: {p['red']}; color: #FFFFFF; }}
QPushButton:checked {{ border-color: {p['accent']}; color: {p['accent']}; font-weight: 600; }}
QPushButton:disabled {{ color: {p['disabled']}; border-color: {p['border']}; background: {p['card']}; }}

/* ── Inputs ──────────────────────────────────────────── */
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QTimeEdit {{
    background: {p['input']}; border: 1px solid {p['border']};
    border-radius: 8px; padding: 7px 10px; color: {p['text']};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {p['accent']}; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {p['menu']}; border: 1px solid {p['border']};
    selection-background-color: {p['selection']}; color: {p['text']};
}}
QCheckBox, QRadioButton {{ background: transparent; spacing: 6px; }}
QCheckBox::indicator, QRadioButton::indicator {{ width: 16px; height: 16px; }}

/* ── Menus & tooltips (anti black/white flash) ───────── */
QMenu {{
    background: {p['menu']}; color: {p['text']};
    border: 1px solid {p['border']}; border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['selection']}; color: {p['accent']}; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 4px 8px; }}
QToolTip {{
    background: {p['tooltip_bg']}; color: {p['tooltip_fg']};
    border: 1px solid {p['border']}; border-radius: 6px; padding: 6px 8px;
}}

/* ── Tables / lists / trees ──────────────────────────── */
QTableWidget, QTableView, QListWidget, QTreeWidget {{
    background: {p['card']}; border: 1px solid {p['border']}; border-radius: 8px;
    gridline-color: {p['border']}; color: {p['text']};
    alternate-background-color: {p['input']};
}}
QHeaderView::section {{
    background: {p['header']}; color: {p['text']};
    border: none; border-bottom: 1px solid {p['border']};
    padding: 7px; font-weight: 600;
}}
QTableCornerButton::section {{ background: {p['header']}; border: none; }}
QListWidget::item {{ padding: 7px; border-radius: 6px; }}
QListWidget::item:selected {{ background: {p['selection']}; color: {p['text']}; }}

/* ── Progress ────────────────────────────────────────── */
QProgressBar {{
    background: {p['input']}; border: 1px solid {p['border']};
    border-radius: 6px; height: 12px; text-align: center;
    font-size: 10px; color: {p['muted']};
}}
QProgressBar::chunk {{ background: {p['accent']}; border-radius: 5px; }}

/* ── Scrollbars ──────────────────────────────────────── */
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; border-radius: 5px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['border']}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}

QTextEdit, QPlainTextEdit {{
    background: {p['input']}; border: 1px solid {p['border']}; border-radius: 8px;
    color: {p['text']}; font-family: "Cascadia Mono", "Consolas", monospace; font-size: 12px;
}}
QStatusBar {{ background: {p['header']}; color: {p['muted']}; }}
QSplitter::handle {{ background: {p['border']}; width: 2px; }}
"""


def build_qss_and_palette(theme_name: str):
    """Convenience: (qss_string, QPalette) for app.applyStyleSheet/setPalette."""
    return build_qss(theme_name), build_qpalette(theme_name)


# keep old import sites working (tests reference theme.build_qss)
_QT_COLOR_ROLES = None  # reserved
