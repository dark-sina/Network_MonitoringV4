"""app4.ui_common — shared Qt building blocks for every tab.

Small helpers so all tabs look and behave the same: cards, scroll pages,
tables, formatted labels and byte/speed formatting.
"""
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QTableWidget, QVBoxLayout, QWidget


def card(title: str = "") -> tuple[QWidget, QVBoxLayout]:
    """Standard rounded card; returns (card_widget, its_layout)."""
    w = QFrame(objectName="Card")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    if title:
        lbl = QLabel(title)
        lbl.setObjectName("H2")
        lay.addWidget(lbl)
    return w, lay


def row_card() -> tuple[QWidget, QHBoxLayout]:
    """Single-row horizontal card (toolbars / forms)."""
    w = QFrame(objectName="Card")
    lay = QHBoxLayout(w)
    lay.setContentsMargins(16, 12, 16, 12)
    lay.setSpacing(10)
    return w, lay


def scroll_page(inner: QWidget) -> QWidget:
    """Wrap a page content in a scroll area.

    Descriptive labels (by convention ``objectName == "Muted"``) are switched
    to word-wrap here, once, for every page: a long hint sentence otherwise
    reports its full text as minimum width, which forces the page wider than
    the viewport and clips the left edge in RTL on narrow windows.
    """
    for lbl in inner.findChildren(QLabel):
        if lbl.objectName() == "Muted":
            lbl.setWordWrap(True)
            if lbl.minimumWidth() == 0:
                lbl.setMinimumWidth(120)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    page = QWidget()
    lay = QVBoxLayout(page)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.addWidget(scroll)
    return page


def make_table(columns: list[str], stretch_cols: tuple[int, ...] = (0,),
               single_select: bool = True) -> QTableWidget:
    """Standard read-only table with sane sizing."""
    from PySide6.QtWidgets import QAbstractItemView, QHeaderView
    t = QTableWidget(0, len(columns))
    t.setHorizontalHeaderLabels(columns)
    t.verticalHeader().setVisible(False)
    t.setEditTriggers(QAbstractItemView.NoEditTriggers)
    t.setSelectionBehavior(QAbstractItemView.SelectRows)
    if single_select:
        t.setSelectionMode(QAbstractItemView.SingleSelection)
    header = t.horizontalHeader()
    for c in stretch_cols:
        header.setSectionResizeMode(c, QHeaderView.Stretch)
    header.setStretchLastSection(False)
    return t


def fill_row(table: QTableWidget, row: int, values) -> None:
    from PySide6.QtWidgets import QTableWidgetItem
    table.setRowCount(max(table.rowCount(), row + 1))
    for c, v in enumerate(values):
        table.setItem(row, c, QTableWidgetItem("" if v is None else str(v)))


def fmt_speed(v: float) -> str:
    for unit in ("B/s", "KB/s", "MB/s", "GB/s"):
        if v < 1024 or unit == "GB/s":
            return f"{v:,.1f} {unit}"
        v /= 1024
    return f"{v:,.1f} GB/s"


def fmt_bytes(b: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(b) < 1024 or unit == "TB":
            return f"{b:,.1f} {unit}"
        b /= 1024
    return f"{b:,.1f} TB"
