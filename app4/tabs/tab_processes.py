"""app4.tabs.tab_processes — deep process & socket inspection.

Data comes from the shared ``app4.procmon`` sampler (normalized CPU, one
sampling window for the whole app) and ``app4.sockets``.

What this page gets right that a naive implementation does not:

* **Rows are updated in place.** Rebuilding the table every second used to
  drop the selection, reset the scroll position and make rows jump around
  while reading them. Now the items persist per PID and only their text
  changes; sorting happens when you click a header (and at most every few
  seconds after that), never on every sample.
* **Filtering hides rows** instead of rebuilding them, with a short debounce.
* **Socket counts come from a worker thread** — ``net_connections`` is cheap
  but not free, and the GUI thread never blocks on it.
* **System processes cannot be killed** and the affinity dialog uses the
  real Qt API (the old code called a ``QMessageBox.getText`` that does not
  exist, so that action always raised AttributeError).
* Closing the page no longer stops the shared sampler — that stopped the
  Dashboard and Game Boost too, and happened on every language switch.
"""
import os
import subprocess
import time

import psutil
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
    QMessageBox, QPushButton, QTableWidgetItem, QVBoxLayout, QWidget,
)

from app4 import procmon, sockets
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page, fmt_speed

# Task Manager's own "you probably should not kill this" list. Explorer is
# allowed (people restart it deliberately) but everything here is not.
CRITICAL_NAMES = {
    "system", "registry", "memory compression", "secure system",
    "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe",
    "services.exe", "lsass.exe", "fontdrvhost.exe",
}

PRIORITIES = [
    (getattr(psutil, "IDLE_PRIORITY_CLASS", None), "Idle"),
    (getattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS", None), "Below normal"),
    (getattr(psutil, "NORMAL_PRIORITY_CLASS", None), "Normal"),
    (getattr(psutil, "ABOVE_NORMAL_PRIORITY_CLASS", None), "Above normal"),
    (getattr(psutil, "HIGH_PRIORITY_CLASS", None), "High"),
    (getattr(psutil, "REALTIME_PRIORITY_CLASS", None), "Realtime"),
]


class _NumItem(QTableWidgetItem):
    """Table item that sorts by the underlying number, not the label text."""

    def __init__(self, text: str, value: float):
        super().__init__(text)
        self._value = value

    def __lt__(self, other):
        if isinstance(other, _NumItem):
            if self._value != other._value:
                return self._value < other._value
            # name/state columns all carry 0: fall back to the text so
            # clicking their header still sorts them.
            return self.text() < other.text()
        return super().__lt__(other)


class _ConnWorker(QThread):
    """One pass of socket counting off the GUI thread.

    ``net_connections`` needs administrator rights on Windows; without them
    every process would silently show 0 connections, so the failure is
    reported and the page says so instead.
    """

    done = Signal(object, object)     # counts, error

    def run(self):
        try:
            self.done.emit(sockets.counts_by_pid(strict=True), None)
        except psutil.AccessDenied:
            self.done.emit({}, "admin")
        except Exception as exc:
            self.done.emit({}, str(exc))


class ProcessesTab(QWidget):
    COL_NAME, COL_PID, COL_CPU, COL_RAM, COL_RAM_PCT, COL_READ, \
        COL_WRITE, COL_CONNS, COL_STATE = range(9)

    def __init__(self, main):
        super().__init__()
        self.main = main
        # Shared normalized sampler (same engine feeds the Dashboard).
        self._sampler = procmon.get_sampler(interval=2.0)
        self._sampler.start()
        self._rows: list[dict] = []
        self._by_pid: dict[int, dict] = {}
        self._items: dict[int, list[QTableWidgetItem]] = {}
        self._counts: dict[int, int] = {}
        self._conns_error: str | None = None
        self._conn_worker: _ConnWorker | None = None
        self._sort_col: int | None = None
        self._sort_order = Qt.DescendingOrder
        self._last_sort = 0.0
        self._sel_pid: int | None = None
        self._build()
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self._refresh)
        self._timer.start()
        self._filter_timer = QTimer(self)
        self._filter_timer.setSingleShot(True)
        self._filter_timer.setInterval(180)
        self._filter_timer.timeout.connect(self._apply_hidden)
        self._refresh()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.card_procs = self._metric(t("proc_total"), "0")
        self.card_cpu = self._metric(t("proc_cpu_total"), "0%")
        self.card_ram = self._metric(t("proc_ram_total"), "0")
        self.card_net = self._metric(t("proc_net_active"), "0")
        for cw in (self.card_procs, self.card_cpu, self.card_ram,
                   self.card_net):
            stats.addWidget(cw, 1)
        v.addLayout(stats)

        head, hl = row_card()
        self.search = QLineEdit()
        self.search.setPlaceholderText(t("proc_search"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._start_filter)
        self.only_net = QCheckBox(t("proc_only_net"))
        self.only_net.toggled.connect(self._apply_hidden)
        self.conns_hint = QLabel("")
        self.conns_hint.setObjectName("Muted")
        self.conns_hint.setVisible(False)
        self.cores_lbl = QLabel(
            f"{self._sampler.cores} cores — CPU% normalized (100% = all cores)")
        self.cores_lbl.setObjectName("Muted")
        self.cores_lbl.setToolTip(t("proc_cpu_hint"))
        kill = QPushButton("☠ " + t("proc_kill"))
        kill.setObjectName("Danger")
        kill.clicked.connect(self._terminate_selected)
        hl.addWidget(self.search, 1)
        hl.addWidget(self.only_net)
        hl.addWidget(self.conns_hint)
        hl.addWidget(self.cores_lbl)
        hl.addWidget(kill)
        v.addWidget(head)

        self.table = make_table(
            [t("proc_name"), "PID", t("proc_cpu"), t("proc_ram"),
             t("proc_ram_pct"), t("proc_io_read"), t("proc_io_write"),
             t("proc_conns"), t("proc_state")],
            stretch_cols=(0,))
        self.table.setSortingEnabled(True)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.doubleClicked.connect(
            lambda: self._inspect(self._selected_pid()))
        header = self.table.horizontalHeader()
        header.setSortIndicatorShown(True)
        header.sortIndicatorChanged.connect(self._sort_changed)
        self.table.itemSelectionChanged.connect(self._selection_changed)
        v.addWidget(self.table, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    def _metric(self, label: str, initial: str) -> QWidget:
        w, lay = card()
        title = QLabel(label)
        title.setObjectName("Muted")
        value = QLabel(initial)
        value.setObjectName("Metric")
        lay.addWidget(title)
        lay.addWidget(value)
        w._value = value                     # noqa: SLF001 - tiny holder
        return w

    # ── data ──────────────────────────────────────────────────────────────
    def _refresh(self):
        rows = self._sampler.snapshot()
        self._rows = rows
        self._by_pid = {r["pid"]: r for r in rows}
        self._start_conn_worker()
        for r in rows:
            r["conns"] = self._counts.get(r["pid"], 0)
        self._update_stats(rows)
        self._sync(rows)
        self._apply_hidden()
        self._maybe_sort()

    def _start_conn_worker(self):
        if self._conn_worker is not None and self._conn_worker.isRunning():
            return
        w = _ConnWorker(self)
        w.done.connect(self._on_counts)
        self._conn_worker = w
        w.start()

    def _on_counts(self, counts: object, error: object):
        self._counts = dict(counts or {})
        self._conns_error = error
        if error:
            self.conns_hint.setText(tr(self.main.lang, "proc_conns_admin"))
            self.conns_hint.setVisible(True)
            self.only_net.setEnabled(False)
            self.only_net.setChecked(False)
        else:
            self.conns_hint.setVisible(False)
            self.only_net.setEnabled(True)
        for pid, r in self._by_pid.items():
            r["conns"] = counts.get(pid, 0)
        self._update_stats(self._rows)
        self._sync(self._rows)
        self._apply_hidden()

    def _update_stats(self, rows: list[dict]):
        self.card_procs._value.setText(str(len(rows)))          # noqa: SLF001
        try:
            cpu = float(self._sampler.system_cpu().get("cpu") or 0.0)
        except Exception:
            cpu = min(100.0, sum(r["cpu"] for r in rows))
        self.card_cpu._value.setText(f"{cpu:.0f}%")              # noqa: SLF001
        try:
            vm = psutil.virtual_memory()
            ram_text = f"{vm.percent:.0f}% — {vm.used / 1024 ** 3:.1f} GB"
        except Exception:
            ram_text = f"{sum(r['ram_mb'] for r in rows) / 1024:.1f} GB"
        self.card_ram._value.setText(ram_text)                   # noqa: SLF001
        self.card_net._value.setText(                            # noqa: SLF001
            "—" if self._conns_error else
            str(sum(1 for r in rows if r["conns"])))

    def _display_values(self, r: dict) -> list[tuple[str, float]]:
        paused = r.get("state") == "stopped"
        return [
            (r["name"] + ("  ⏸" if paused else ""), 0),
            (str(r["pid"]), r["pid"]),
            (f"{r['cpu']:.1f}", r["cpu"]),
            (f"\u202a{r['ram_mb']:,.0f} MB\u202c", r["ram_mb"]),
            (f"{r['ram_pct']:.1f}%", r["ram_pct"]),
            (f"\u202a{fmt_speed(r['read_bps'])}\u202c", r["read_bps"]),
            (f"\u202a{fmt_speed(r['write_bps'])}\u202c", r["write_bps"]),
            (str(r["conns"]), r["conns"]),
            ("⏸" if paused else "●", 0),
        ]

    def _sync(self, rows: list[dict]):
        table = self.table
        live = {r["pid"]: r for r in rows}
        # remove gone processes first (bottom-up so indices stay valid)
        gone = [pid for pid in self._items if pid not in live]
        for pid in sorted(gone, key=lambda p: table.row(self._items[p][0]),
                          reverse=True):
            table.removeRow(table.row(self._items[pid][0]))
            del self._items[pid]
        for pid, r in live.items():
            items = self._items.get(pid)
            if items is None:
                row = table.rowCount()
                table.insertRow(row)
                items = []
                for col in range(9):
                    it = _NumItem("", 0.0)
                    it.setTextAlignment(
                        Qt.AlignRight | Qt.AlignVCenter
                        if col not in (self.COL_NAME, self.COL_STATE)
                        else Qt.AlignLeft | Qt.AlignVCenter)
                    table.setItem(row, col, it)
                    items.append(it)
                self._items[pid] = items
            for col, (text, value) in enumerate(self._display_values(r)):
                it = items[col]
                it._value = value                       # noqa: SLF001
                if it.text() != text:
                    it.setText(text)
                if col == self.COL_STATE:
                    st = (r.get("state") or "").lower()
                    color = {"running": "#3fb950", "sleeping": "#8b949e",
                             "stopped": "#d29922", "zombie": "#f85149",
                             "disk sleep": "#8b949e"}.get(st, "#c9d1d9")
                    it.setForeground(QColor(color))
        self._reselect()

    def _reselect(self):
        if self._sel_pid is None:
            return
        items = self._items.get(self._sel_pid)
        if items is None:
            self._sel_pid = None
            return
        row = self.table.row(items[0])
        if row >= 0 and not self.table.selectionModel().isRowSelected(
                row, self.table.rootIndex()):
            self.table.selectRow(row)

    # ── filtering and sorting ─────────────────────────────────────────────
    def _start_filter(self):
        self._filter_timer.start()

    def _apply_hidden(self):
        query = self.search.text().strip().lower()
        only_net = self.only_net.isChecked()
        table = self.table
        for pid, items in self._items.items():
            r = self._by_pid.get(pid)
            if r is None:
                continue
            hide = bool(query) and query not in r["name"].lower() \
                and query not in str(pid)
            if only_net and not r["conns"]:
                hide = True
            table.setRowHidden(table.row(items[0]), hide)

    def _sort_changed(self, col: int, order):
        self._sort_col = col
        self._sort_order = order
        self._sort_now()

    def _sort_now(self):
        if self._sort_col is None:
            return
        self._sel_pid = self._selected_pid() or self._sel_pid
        self.table.sortItems(self._sort_col, self._sort_order)
        self._last_sort = time.time()
        self._reselect()      # sorting moves rows; keep the selection on its pid

    def _maybe_sort(self):
        # Do not reshuffle rows on every sample: only when the user picked a
        # column, and at most every 4 seconds.
        if self._sort_col is None:
            return
        if time.time() - self._last_sort >= 4.0:
            self._sort_now()

    # ── selection and actions ─────────────────────────────────────────────
    def _selection_changed(self):
        pid = self._selected_pid()
        if pid is not None:
            self._sel_pid = pid

    def _selected_pid(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        row = rows[0].row() if rows else self.table.currentRow()
        if row < 0 or self.table.isRowHidden(row):
            return None
        try:
            return int(self.table.item(row, self.COL_PID).text())
        except Exception:
            return None

    def _selected_row(self) -> dict | None:
        pid = self._selected_pid()
        return self._by_pid.get(pid) if pid is not None else None

    def _protected(self, pid: int, name: str) -> bool:
        if pid in (0, 4) or pid == os.getpid():
            return True
        return (name or "").strip().lower() in CRITICAL_NAMES

    def _context_menu(self, pos):
        row = self._selected_row()
        if row is None:
            return
        pid, name = row["pid"], row["name"]
        t = lambda k: tr(self.main.lang, k)
        menu = QMenu(self)
        menu.addAction("☠ " + t("proc_kill"), self._terminate_selected)
        menu.addAction("⏸ " + t("proc_suspend"),
                       lambda: self._act(sockets.suspend, pid))
        menu.addAction("▶ " + t("proc_resume"),
                       lambda: self._act(sockets.resume, pid))
        menu.addAction("🧮 " + t("proc_affinity"), self._set_affinity)
        prio = menu.addMenu("⚡ " + t("proc_priority"))
        for value, label in PRIORITIES:
            if value is None:
                continue
            prio.addAction(label, lambda v=value: self._set_priority(pid, v))
        menu.addSeparator()
        menu.addAction("🔌 " + t("proc_inspect"), lambda: self._inspect(pid))
        path = row.get("exe") or ""
        if path and os.path.exists(path):
            menu.addAction("📁 " + t("proc_open_path"),
                           lambda: self._open_path(path))
        menu.addAction("📋 " + t("proc_copy"),
                       lambda: self._copy_details(row))
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def _act(self, fn, pid: int):
        t = lambda k: tr(self.main.lang, k)
        ok, msg = fn(pid)
        if not ok:
            QMessageBox.warning(self, t("app_title"), msg)
        self._refresh()

    def _terminate_selected(self):
        t = lambda k: tr(self.main.lang, k)
        row = self._selected_row()
        if row is None:
            return
        if self._protected(row["pid"], row["name"]):
            QMessageBox.information(self, t("app_title"),
                                    t("proc_protected"))
            return
        if row["name"].lower() == "explorer.exe":
            if QMessageBox.question(
                    self, t("app_title"),
                    t("proc_kill_confirm") + " explorer.exe") \
                    != QMessageBox.Yes:
                return
            sockets.terminate(row["pid"])      # Windows restarts it
            return
        if QMessageBox.question(
                self, t("app_title"),
                f"{t('proc_kill_confirm')} {row['name']}?") != QMessageBox.Yes:
            return
        self._act(sockets.terminate, row["pid"])

    def _set_affinity(self):
        from PySide6.QtWidgets import QInputDialog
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
        spec, ok = QInputDialog.getText(
            self, t("proc_affinity"), t("proc_affinity_hint"),
            text=",".join(str(c) for c in cur))
        if not ok:
            return
        try:
            cores = _parse_cores(spec, total)
        except ValueError:
            QMessageBox.information(self, t("app_title"), t("form_incomplete"))
            return
        self._act(sockets.set_affinity, pid, cores)

    def _set_priority(self, pid: int, value):
        t = lambda k: tr(self.main.lang, k)
        try:
            psutil.Process(pid).nice(value)
        except psutil.AccessDenied:
            QMessageBox.warning(self, t("app_title"), t("proc_admin_needed"))
        except Exception as exc:
            QMessageBox.warning(self, t("app_title"), str(exc))

    def _open_path(self, path: str):
        try:
            subprocess.Popen(["explorer", "/select,", path])
        except Exception:
            pass

    def _copy_details(self, row: dict):
        text = "\n".join([
            f"{row['name']}  PID {row['pid']}",
            f"CPU {row['cpu']:.1f}%  RAM {row['ram_mb']:,.0f} MB "
            f"({row['ram_pct']:.1f}%)",
            f"read {fmt_speed(row['read_bps'])}  write {fmt_speed(row['write_bps'])}",
            f"connections {row['conns']}",
            row.get("exe") or "",
        ])
        QApplication.clipboard().setText(text)

    def _inspect(self, pid: int | None):
        if pid is None:
            return
        t = lambda k: tr(self.main.lang, k)
        rows = sockets.by_process(pid)
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{t('proc_inspect')} — PID {pid}")
        dlg.resize(760, 460)
        lay = QVBoxLayout(dlg)
        tbl = make_table([t("proc_name"), "PID", "Proto",
                          t("proc_laddr"), t("proc_raddr"), t("proc_state")],
                         stretch_cols=(3, 4))
        for r in rows:
            row_i = tbl.rowCount()
            tbl.insertRow(row_i)
            status = (f"{r['status']} ({r['status_fa']})"
                      if self.main.lang != "en" else r["status"])
            for c, val in enumerate([r['name'], str(r['pid']), r['proto'],
                                     r['laddr'], r['raddr'], status]):
                tbl.setItem(row_i, c, QTableWidgetItem(val))
        if not rows:
            lay.addWidget(QLabel(t("proc_conns") + ": 0"))
        lay.addWidget(tbl)
        close = QPushButton(tr(self.main.lang, "close"))
        close.clicked.connect(dlg.accept)
        lay.addWidget(close)
        dlg.exec()

    # ── shutdown ──────────────────────────────────────────────────────────
    def closeEvent(self, event):
        # Never stop the shared sampler: the Dashboard and Game Boost use the
        # same instance, and this page is rebuilt on every language switch.
        self._timer.stop()
        self._filter_timer.stop()
        w = self._conn_worker
        if w is not None and w.isRunning():
            try:
                w.done.disconnect()
            except Exception:
                pass
            w.wait(2000)
        super().closeEvent(event)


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
