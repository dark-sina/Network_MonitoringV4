"""app4.tabs.tab_processes — deep process & socket inspection (req #1+#2).

Uses app4.procmon.ProcessSampler (normalized, clamped CPU — fixes the
1382% bug) plus app4.sockets for per-process connection inspection and
the instant actions menu: Terminate / Suspend / Resume / Affinity /
Inspect Connections.
"""
import psutil
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMenu, QMessageBox,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4 import procmon, sockets
from app4.strings import tr
from app4.ui_common import make_table, row_card, scroll_page, fmt_speed


class _NumItem(QTableWidgetItem):
    """Table item that sorts by the underlying number, not the label text."""

    def __init__(self, text: str, value: float):
        super().__init__(text)
        self._value = value

    def __lt__(self, other):
        if isinstance(other, _NumItem):
            return self._value < other._value
        return super().__lt__(other)


class ProcessesTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        # Shared normalized sampler (same engine feeds the Dashboard) —
        # request #1: one synchronized, thread-safe sampling source.
        self._sampler = procmon.get_sampler(interval=2.0)
        self._rows: list[dict] = []
        self._build()
        self._sampler.start()
        self._timer = QTimer(self)
        self._timer.setInterval(1500)          # UI refresh independent of sample
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._refresh()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        head, hl = row_card()
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("proc_search"))
        self.search.textChanged.connect(self._apply_filter)
        self.total_lbl = QLabel("0")
        self.total_lbl.setObjectName("Muted")
        self.cores_lbl = QLabel(
            f"{self._sampler.cores} cores — CPU% normalized (100% = all cores)")
        self.cores_lbl.setObjectName("Muted")
        self.cores_lbl.setToolTip(t("proc_cpu_hint"))
        kill = QPushButton("☠ " + t("proc_kill"))
        kill.setObjectName("Danger")
        kill.clicked.connect(self._terminate_selected)
        hl.addWidget(self.search, 1)
        hl.addWidget(self.total_lbl)
        hl.addWidget(self.cores_lbl)
        hl.addWidget(kill)
        v.addWidget(head)

        self.table = make_table(
            [t("proc_name"), "PID", t("proc_cpu"), t("proc_ram"),
             t("proc_ram_pct"), t("proc_io_read"), t("proc_io_write"),
             t("proc_conns")],
            stretch_cols=(0,))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.setSortingEnabled(True)
        v.addWidget(self.table, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── data ──────────────────────────────────────────────────────────────
    def _refresh(self):
        rows = self._sampler.snapshot()
        try:
            counts = sockets.counts_by_pid()
        except Exception:
            counts = {}
        self._sampler.attach_connection_counts(counts)
        rows = self._sampler.snapshot()
        self._rows = rows
        self.total_lbl.setText(f"{len(rows)} " + tr(self.main.lang, "proc_count"))
        self._apply_filter()

    def _apply_filter(self):
        t = lambda k: tr(self.main.lang, k)
        query = self.search.text().lower().strip()
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        for r in self._rows:
            if query and query not in r["name"].lower() \
                    and query not in str(r["pid"]):
                continue
            row_i = self.table.rowCount()
            self.table.insertRow(row_i)
            # LRM keeps "512 MB" in order inside the RTL layout.
            vals = [f"{r['name']}", str(r["pid"]), f"{r['cpu']:.1f}",
                    f"\u202a{r['ram_mb']:,.0f} MB\u202c",
                    f"{r['ram_pct']:.1f}%",
                    f"\u202a{fmt_speed(r['read_bps'])}\u202c",
                    f"\u202a{fmt_speed(r['write_bps'])}\u202c",
                    str(r["conns"])]
            numeric = {2: r["cpu"], 3: r["ram_mb"], 4: r["ram_pct"],
                       5: r["read_bps"], 6: r["write_bps"], 7: r["conns"]}
            for c, val in enumerate(vals):
                # Numeric columns sort by value: "1,024 MB" must come after
                # "999 MB", which plain text sorting gets backwards.
                it = (_NumItem(val, numeric[c]) if c in numeric
                      else QTableWidgetItem(val))
                if c in (2, 3, 4, 5, 6, 7):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row_i, c, it)
        self.table.setSortingEnabled(True)

    # ── context actions (request #2) ──────────────────────────────────────
    def _selected_pid(self) -> int | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        try:
            return int(self.table.item(row, 1).text())
        except Exception:
            return None

    def _context_menu(self, pos):
        pid = self._selected_pid()
        if pid is None:
            return
        t = lambda k: tr(self.main.lang, k)
        menu = QMenu(self)
        menu.addAction("☠ " + t("proc_kill"), self._terminate_selected)
        menu.addAction("⏸ " + t("proc_suspend"),
                       lambda: self._act(sockets.suspend, pid))
        menu.addAction("▶ " + t("proc_resume"),
                       lambda: self._act(sockets.resume, pid))
        menu.addAction("🧮 " + t("proc_affinity"), self._set_affinity)
        menu.addSeparator()
        menu.addAction("🔌 " + t("proc_inspect"),
                       lambda: self._inspect(pid))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _act(self, fn, pid: int):
        t = lambda k: tr(self.main.lang, k)
        ok, msg = fn(pid)
        if not ok:
            QMessageBox.warning(self, t("app_title"), msg)
        self._refresh()

    def _terminate_selected(self):
        t = lambda k: tr(self.main.lang, k)
        pid = self._selected_pid()
        if pid is None:
            return
        name = self.table.item(self.table.currentRow(), 0).text()
        if QMessageBox.question(self, t("app_title"),
                                f"{t('proc_kill_confirm')} {name}?") \
                != QMessageBox.Yes:
            return
        self._act(sockets.terminate, pid)

    def _set_affinity(self):
        t = lambda k: tr(self.main.lang, k)
        pid = self._selected_pid()
        if pid is None:
            return
        try:
            cur = psutil.Process(pid).cpu_affinity()
        except Exception as exc:
            QMessageBox.warning(self, t("app_title"), str(exc))
            return
        total = sockets.cpu_count()
        mask = "0" * total
        spec, ok = QMessageBox.getText(
            self, t("proc_affinity"),
            f"{t('proc_affinity_hint')} (0-{total - 1}, "
            f"{t('proc_affinity_eg')})",
            text=",".join(str(c) for c in cur))
        if not ok:
            return
        try:
            cores = _parse_cores(spec, total)
        except ValueError:
            QMessageBox.information(self, t("app_title"), t("form_incomplete"))
            return
        self._act(sockets.set_affinity, pid, cores)

    def _inspect(self, pid: int):
        t = lambda k: tr(self.main.lang, k)
        rows = sockets.by_process(pid)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{t('proc_inspect')} — PID {pid}")
        dlg.resize(760, 460)
        lay = QVBoxLayout(dlg)
        tbl = make_table(["PID", t("proc_name"), "Proto",
                          t("proc_laddr"), t("proc_raddr"), t("proc_state")],
                         stretch_cols=(3, 4))
        for r in rows:
            row_i = tbl.rowCount()
            tbl.insertRow(row_i)
            for c, val in enumerate([str(r["pid"]), r["name"], r["proto"],
                                     r["laddr"], r["raddr"],
                                     (f"{r['status']} ({r['status_fa']})"
                                      if self.main.lang != "en"
                                      else r['status'])]):
                tbl.setItem(row_i, c, QTableWidgetItem(val))
        lay.addWidget(tbl)
        close = QPushButton(tr(self.main.lang, "close"))
        close.clicked.connect(dlg.accept)
        lay.addWidget(close)
        dlg.exec()

    # ── shutdown ──────────────────────────────────────────────────────────
    def closeEvent(self, event):
        self._sampler.stop()


def _parse_cores(spec: str, total: int) -> list[int]:
    cores: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            cores.extend(range(int(a), int(b) + 1))
        else:
            cores.append(int(part))
    uniq = sorted({c for c in cores if 0 <= c < total})
    if not uniq:
        raise ValueError("empty affinity")
    return uniq
