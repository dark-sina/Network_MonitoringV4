"""app4.tabs.tab_history — history & reports (reads the v3 HistoryDB)."""
import datetime
import time

from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4.strings import tr


class HistoryTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()

    @property
    def _db(self):
        return getattr(self.main, "history", None)

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(14)

        head = QHBoxLayout()
        self.status = QLabel(t("hist_hint"))
        self.status.setObjectName("Muted")
        refresh = QPushButton("🔄 " + t("hist_refresh"))
        refresh.setObjectName("Primary")
        refresh.clicked.connect(self.refresh)
        head.addWidget(self.status, 1)
        head.addWidget(refresh)
        lay.addLayout(head)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(
            [t("hist_time"), t("hist_dl"), t("hist_ul"), t("hist_total"), ""])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self._last_refresh = 0.0
        # Fill immediately: the DB usually already holds rows, and an empty
        # table until the user finds the refresh button reads as "no history".
        self.refresh()

    def showEvent(self, event):
        """Re-read when the tab is opened again, but not on every switch."""
        super().showEvent(event)
        if time.time() - self._last_refresh > 30:
            self.refresh()

    def refresh(self):
        t = lambda k: tr(self.main.lang, k)
        self._last_refresh = time.time()
        db = self._db
        if db is None:
            self.status.setText("—" + t("hist_none"))
            return
        rows = db.bandwidth_since(86400)  # last 24h: (ts, dl, ul)
        self.status.setText(f"{len(rows)} " + t("hist_rows"))
        self.table.setRowCount(len(rows))
        for r, (ts, dl, ul) in enumerate(rows):
            when = datetime.datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")
            self.table.setItem(r, 0, QTableWidgetItem(when))
            self.table.setItem(r, 1, QTableWidgetItem(_fmt_bytes(dl)))
            self.table.setItem(r, 2, QTableWidgetItem(_fmt_bytes(ul)))
            self.table.setItem(r, 3, QTableWidgetItem(_fmt_bytes(dl + ul)))


def _fmt_bytes(b: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(b) < 1024 or unit == "TB":
            return f"{b:,.1f} {unit}"
        b /= 1024
    return f"{b:,.1f} TB"
