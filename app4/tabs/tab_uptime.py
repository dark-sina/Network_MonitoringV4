"""app4.tabs.tab_uptime — uptime monitor (request #11).

Cards show the current state, 24h availability, average RTT and the outage
count; the strip below paints the last 24 hours per target (green = up,
amber = partial, red = down); the table lists uptime for 24h and 30 days; the
list at the bottom is the actual outage log.

The sampler lives in ``MainWindow.uptime_engine`` so it keeps running while
other pages are open and survives a language rebuild of this tab.
"""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTableWidget,
    QVBoxLayout, QWidget,
)

from app4 import settings as settings_mod
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page


class _Timeline(QWidget):
    """24h availability strip: one row per target, one pixel per few minutes."""

    def __init__(self, tab: "UptimeTab"):
        super().__init__()
        self.tab = tab
        self.setMinimumHeight(72)
        self._series: dict[str, list[dict]] = {}
        self._order: list[str] = []

    def set_series(self, series: dict[str, list[dict]], order: list[str]):
        self._series = series
        self._order = order
        self.setMinimumHeight(max(72, 26 + 22 * max(1, len(order))))
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        up = QColor("#2EA043")
        part = QColor("#D97706")
        down = QColor("#F85149")
        empty = QColor("#30363D")
        textc = QColor("#8B949E")

        if not self._order:
            p.setPen(textc)
            p.drawText(8, h // 2 + 4, tr(self.tab.main.lang, "uptime_no_data"))
            p.end()
            return

        label_w = 120
        bars = max(10, w - label_w - 12)
        for i, key in enumerate(self._order):
            y = 8 + i * 22
            p.setPen(textc)
            p.drawText(2, y + 12, self.tab.label_of(key)[:16])
            series = self._series.get(key) or []
            if not series:
                p.fillRect(label_w, y, bars, 12, empty)
                continue
            # 24h window, 5-minute columns
            columns = 288
            step = max(1, int(len(series) / columns) or 1)
            col_w = bars / columns
            for c in range(columns):
                chunk = (series[c * step:(c + 1) * step] if step > 1
                         else ([series[c]] if c < len(series) else []))
                if not chunk:
                    color = empty
                else:
                    ok = sum(x["ok"] for x in chunk)
                    fail = sum(x["fail"] for x in chunk)
                    color = (up if fail == 0 else
                             (down if ok == 0 else part))
                p.fillRect(int(label_w + c * col_w), y,
                           max(1, int(col_w) + 1), 12, color)
        p.end()


class UptimeTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._extra: list[str] = []
        self._build()
        self._connect_engine()
        self.refresh()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        head, hl = row_card()
        self.state_lbl = QLabel(t("uptime_state_idle"))
        self.state_lbl.setObjectName("H2")
        self.target_input = QLineEdit()
        self.target_input.setPlaceholderText(t("uptime_add_ph"))
        self.target_input.returnPressed.connect(self._add_target)
        add = QPushButton("+ " + t("uptime_add"))
        add.clicked.connect(self._add_target)
        remove = QPushButton(t("uptime_remove"))
        remove.setObjectName("Danger")
        remove.clicked.connect(self._remove_target)
        self.toggle_btn = QPushButton(t("uptime_stop"))
        self.toggle_btn.clicked.connect(self._toggle)
        clear = QPushButton("🗑 " + t("uptime_clear"))
        clear.setObjectName("Danger")
        clear.clicked.connect(self._clear)
        hl.addWidget(self.state_lbl)
        hl.addStretch(1)
        hl.addWidget(self.target_input, 1)
        hl.addWidget(add)
        hl.addWidget(remove)
        hl.addWidget(self.toggle_btn)
        hl.addWidget(clear)
        v.addWidget(head)

        # summary cards
        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.card_state = self._metric(t("uptime_now"))
        self.card_uptime = self._metric(t("uptime_24h"))
        self.card_rtt = self._metric(t("uptime_avg_rtt"))
        self.card_outages = self._metric(t("uptime_outages"))
        for cw in (self.card_state, self.card_uptime, self.card_rtt,
                   self.card_outages):
            cards.addWidget(cw, 1)
        v.addLayout(cards)

        strip_card, sl = card(t("uptime_timeline"))
        self.timeline = _Timeline(self)
        sl.addWidget(self.timeline)
        legend = QLabel(t("uptime_legend"))
        legend.setObjectName("Muted")
        legend.setWordWrap(True)
        sl.addWidget(legend)
        v.addWidget(strip_card)

        table_card, tl = card(t("uptime_targets"))
        self.table = make_table(
            [t("uptime_target"), t("uptime_status"), t("uptime_last"),
             t("uptime_24h"), t("uptime_30d"), t("uptime_samples")],
            stretch_cols=(0,))
        tl.addWidget(self.table)
        v.addWidget(table_card, 1)

        out_card, ol = card(t("uptime_outage_log"))
        self.out_table = make_table(
            [t("uptime_target"), t("uptime_from"), t("uptime_to"),
             t("uptime_duration")], stretch_cols=(0,))
        self.out_table.setMinimumHeight(120)
        ol.addWidget(self.out_table)
        self.hint = QLabel(t("uptime_hint"))
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        ol.addWidget(self.hint)
        v.addWidget(out_card, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

        self._timer = QTimer(self)
        self._timer.setInterval(5000)
        self._timer.timeout.connect(self.refresh)
        self._timer.start()

    def _metric(self, label: str) -> QWidget:
        w = QWidget(objectName="Card")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        title = QLabel(label)
        title.setObjectName("Muted")
        value = QLabel("—")
        value.setObjectName("Metric")
        lay.addWidget(title)
        lay.addWidget(value)
        w._value = value                     # noqa: SLF001 - tiny holder
        return w

    # ── engine wiring ─────────────────────────────────────────────────────
    def _connect_engine(self):
        engine = getattr(self.main, "uptime_engine", None)
        if engine is not None:
            engine.tick.connect(self._on_tick)
            engine.alert.connect(self._on_alert)

    def _on_tick(self, states: dict):
        self._states = states
        self.refresh()

    def _on_alert(self, down: bool, key: str):
        t = lambda k: tr(self.main.lang, k)
        name = self.label_of(key)
        text = t("uptime_alert_down").format(target=name) if down else \
            t("uptime_alert_up").format(target=name)
        try:
            self.main.notifications.log(text)
        except Exception:
            pass
        icon = getattr(self.main, "_tray_icon", None)
        if icon is not None:
            try:
                icon.notify(t("uptime_alert_title"), text)
            except Exception:
                pass

    # ── helpers ───────────────────────────────────────────────────────────
    def label_of(self, key: str) -> str:
        if key == "gateway":
            return tr(self.main.lang, "uptime_gateway")
        if key == "dns":
            return tr(self.main.lang, "uptime_dns")
        return key

    def _store(self):
        return getattr(self.main, "uptime_store", None)

    def _targets(self) -> list[str]:
        return (getattr(self.main, "uptime_engine", None).targets
                if getattr(self.main, "uptime_engine", None) else [])

    # ── actions ───────────────────────────────────────────────────────────
    def _add_target(self):
        t = lambda k: tr(self.main.lang, k)
        host = self.target_input.text().strip()
        if not host:
            return
        if host in ("gateway", "dns") or host in self._targets():
            self.target_input.clear()
            return
        hosts = self.main.settings.setdefault("uptime_targets", [])
        if host not in hosts:
            hosts.append(host)
            settings_mod.save_settings(self.main.settings)
        engine = getattr(self.main, "uptime_engine", None)
        if engine is not None:
            engine.set_targets(self._targets() + [host])
        self.target_input.clear()
        self.refresh()

    def _remove_target(self):
        t = lambda k: tr(self.main.lang, k)
        row = self.table.currentRow()
        keys = self._row_keys()
        if row < 0 or row >= len(keys):
            return
        key = keys[row]
        if key in ("gateway", "dns"):
            QMessageBox.information(self, t("app_title"), t("uptime_auto_target"))
            return
        hosts = self.main.settings.setdefault("uptime_targets", [])
        if key in hosts:
            hosts.remove(key)
            settings_mod.save_settings(self.main.settings)
        engine = getattr(self.main, "uptime_engine", None)
        if engine is not None:
            engine.set_targets(self._targets())
        self.refresh()

    def _toggle(self):
        engine = getattr(self.main, "uptime_engine", None)
        if engine is None:
            return
        running = self.main.settings.get("uptime_enabled", True)
        self.main.settings["uptime_enabled"] = not running
        settings_mod.save_settings(self.main.settings)
        if running:
            engine.stop()
        else:
            engine.start()
        self.refresh()

    def _clear(self):
        t = lambda k: tr(self.main.lang, k)
        if QMessageBox.question(
                self, t("app_title"), t("uptime_clear_confirm")) != QMessageBox.Yes:
            return
        store = self._store()
        if store is not None:
            try:
                store.clear()
            except Exception:
                pass
        self.refresh()

    # ── data → UI ─────────────────────────────────────────────────────────
    def _row_keys(self) -> list[str]:
        keys: list[str] = []
        engine = getattr(self.main, "uptime_engine", None)
        if engine is not None:
            try:
                keys = [k for k in engine.keys()]
            except Exception:
                keys = []
        if not keys:
            states = getattr(self, "_states", {}) or {}
            keys = list(states.keys())
        return keys

    def refresh(self):
        t = lambda k: tr(self.main.lang, k)
        store = self._store()
        engine = getattr(self.main, "uptime_engine", None)
        running = bool(engine and engine.isRunning())
        self.toggle_btn.setText(t("uptime_stop") if running else t("uptime_start"))

        keys = self._row_keys()
        states = getattr(self, "_states", {}) or {}
        if not states and engine is not None:
            states = getattr(engine, "last_states", {}) or {}

        # cards
        down = [k for k in keys if states.get(k, {}).get("ok") is False]
        up = [k for k in keys if states.get(k, {}).get("ok") is True]
        if down:
            self.state_lbl.setText(f"🔴 {t('uptime_state_down')} — {down[0]}")
            self.card_state._value.setText("🔴")           # noqa: SLF001
        elif up:
            self.state_lbl.setText(f"🟢 {t('uptime_state_up')}")
            self.card_state._value.setText("🟢")           # noqa: SLF001
        else:
            self.state_lbl.setText(t("uptime_state_idle"))
            self.card_state._value.setText("—")            # noqa: SLF001

        summary_all = {"ok": 0, "samples": 0, "rtt_sum": 0.0, "rtt_n": 0}
        outages: list[dict] = []
        rows = []
        series: dict[str, list[dict]] = {}
        for key in keys:
            s24 = store.summary(key, 24) if store else {}
            s30 = store.summary(key, 24 * 30) if store else {}
            series[key] = store.series(key, 24) if store else []
            st = states.get(key, {})
            ok = st.get("ok")
            rtt = st.get("rtt")
            rows.append([
                self.label_of(key),
                "🟢" if ok is True else ("🔴" if ok is False else "…"),
                "—" if rtt is None else f"{rtt:.1f}",
                "—" if not s24 or s24.get("uptime") is None else
                f"{s24['uptime']:.1f}%",
                "—" if not s30 or s30.get("uptime") is None else
                f"{s30['uptime']:.1f}%",
                str(s24.get("samples", 0)) if s24 else "0",
            ])
            if s24 and s24.get("samples"):
                summary_all["ok"] += s24["ok"]
                summary_all["samples"] += s24["samples"]
            if s24 and s24.get("avg_rtt") is not None:
                summary_all["rtt_sum"] += s24["avg_rtt"] * s24["samples"]
                summary_all["rtt_n"] += s24["samples"]
            if store:
                outages.extend(store.outages(key, 24))

        total = summary_all["samples"]
        self.card_uptime._value.setText(                       # noqa: SLF001
            "—" if not total else f"{100.0 * summary_all['ok'] / total:.1f}%")
        self.card_rtt._value.setText(                          # noqa: SLF001
            "—" if not summary_all["rtt_n"] else
            f"{summary_all['rtt_sum'] / summary_all['rtt_n']:.1f} ms")
        self.card_outages._value.setText(str(len(outages)))    # noqa: SLF001

        self._fill(self.table, rows)
        self.timeline.set_series(series, keys)

        outages.sort(key=lambda o: o["start"], reverse=True)
        out_rows = []
        for o in outages[:60]:
            out_rows.append([
                self.label_of(o["target"]),
                _clock(o["start"]), _clock(o["end"]),
                _duration(o["seconds"], self.main.lang),
            ])
        self._fill(self.out_table, out_rows)

    @staticmethod
    def _fill(table: QTableWidget, rows: list[list[str]]):
        table.setRowCount(len(rows))
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                item = table.item(r, c)
                if item is None:
                    from PySide6.QtWidgets import QTableWidgetItem
                    item = QTableWidgetItem(str(value))
                    table.setItem(r, c, item)
                else:
                    item.setText(str(value))

    def closeEvent(self, event):
        self._timer.stop()
        engine = getattr(self.main, "uptime_engine", None)
        if engine is not None:
            try:
                engine.tick.disconnect(self._on_tick)
                engine.alert.disconnect(self._on_alert)
            except Exception:
                pass
        super().closeEvent(event)


def _clock(ts: float) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")


def _duration(seconds: int, lang: str) -> str:
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m"
    return f"{seconds // 3600}h {(seconds % 3600) // 60}m"
