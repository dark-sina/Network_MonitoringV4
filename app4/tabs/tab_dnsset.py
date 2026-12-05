"""app4.tabs.tab_dnsset — "Set DNS" tab: presets, custom IPv4/IPv6,
benchmark, flush and instant verification (uses app4.dns_manager)."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from app4 import dns_manager as dm
from app4.strings import tr
from app4.ui_common import card, make_table, row_card, scroll_page


class BenchWorker(QThread):
    done = Signal(list)

    def run(self):
        self.done.emit(dm.benchmark())


class ApplyWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, fn, args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            ok, msg = self.fn(*self.args)
        except Exception as exc:
            ok, msg = False, str(exc)
        self.done.emit(ok, msg)


class DnsSetTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()
        self._populate_adapters()
        self._verify()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        # current status
        st, sl = card(t("dns_current"))
        self.status_lbl = QLabel("…")
        self.status_lbl.setObjectName("Muted")
        self.status_lbl.setWordWrap(True)
        row = QHBoxLayout()
        self.adapter_box = QComboBox()
        self.adapter_box.setMinimumWidth(260)
        self.adapter_box.currentIndexChanged.connect(self._adapter_changed)
        refresh = QPushButton("🔄 " + t("dns_verify"))
        refresh.clicked.connect(self._verify)
        flush = QPushButton("🧹 " + t("dns_flush"))
        flush.clicked.connect(self._flush)
        reset = QPushButton("↩ " + t("dns_reset"))
        reset.setObjectName("Danger")
        reset.clicked.connect(self._reset)
        row.addWidget(self.adapter_box)
        row.addWidget(refresh); row.addWidget(flush)
        row.addStretch(1); row.addWidget(reset)
        sl.addWidget(self.status_lbl)
        sl.addLayout(row)
        v.addWidget(st)

        # presets
        pc, pl = card(t("dns_presets"))
        prow = QHBoxLayout()
        self.preset_box = QComboBox()
        for p in dm.DNS_PRESETS:
            self.preset_box.addItem(f"{p['name']} — {p['note']}")
        self.preset_box.setMinimumWidth(340)
        apply_btn = QPushButton("✅ " + t("dns_apply"))
        apply_btn.setObjectName("Primary")
        apply_btn.clicked.connect(self._apply_preset)
        prow.addWidget(self.preset_box, 1)
        prow.addWidget(apply_btn)
        pl.addLayout(prow)
        v.addWidget(pc)

        # custom
        cc, cl = card(t("dns_custom"))
        form = QFormLayout()
        self.v4_1 = QLineEdit(); self.v4_1.setPlaceholderText("1.1.1.1")
        self.v4_2 = QLineEdit(); self.v4_2.setPlaceholderText("1.0.0.1")
        self.v6_1 = QLineEdit(); self.v6_1.setPlaceholderText("2606:4700:4700::1111")
        self.v6_2 = QLineEdit(); self.v6_2.setPlaceholderText("2606:4700:4700::1001")
        form.addRow("IPv4 #1", self.v4_1)
        form.addRow("IPv4 #2", self.v4_2)
        form.addRow("IPv6 #1", self.v6_1)
        form.addRow("IPv6 #2", self.v6_2)
        cl.addLayout(form)
        custom_apply = QPushButton("✅ " + t("dns_apply_custom"))
        custom_apply.setObjectName("Primary")
        custom_apply.clicked.connect(self._apply_custom)
        cl.addWidget(custom_apply)
        v.addWidget(cc)

        # benchmark
        bc, bl = card(t("dns_bench"))
        brow = QHBoxLayout()
        run_btn = QPushButton("⏱ " + t("dns_bench_run"))
        run_btn.setObjectName("Primary")
        run_btn.clicked.connect(self._bench)
        self.bench_status = QLabel(t("dns_bench_hint"))
        self.bench_status.setObjectName("Muted")
        brow.addWidget(run_btn)
        brow.addWidget(self.bench_status, 1)
        bl.addLayout(brow)
        self.bench_table = make_table(
            [t("dns_server"), t("dns_ip"), t("dns_ms"), t("dns_loss")],
            stretch_cols=(0,))
        bl.addWidget(self.bench_table)
        v.addWidget(bc, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── adapters (request #4: auto-detect active adapter on launch) ─────────
    def _populate_adapters(self):
        """Fill the adapter dropdown and pre-select the active default-route
        adapter, so "Set DNS" targets the right NIC without manual picking."""
        self.adapter_box.blockSignals(True)
        try:
            self.adapter_box.clear()
            try:
                adapters = dm.list_adapters()
            except Exception:
                adapters = []
            try:
                active = dm.active_adapter()
            except Exception:
                active = ""
            # Guarantee the active adapter is present and listed first.
            if active and active not in adapters:
                adapters.insert(0, active)
            if not adapters and active:
                adapters = [active]
            for name in adapters:
                label = f"{name}  ⭐" if name and name == active else name
                self.adapter_box.addItem(label, name)
            self._adapter = active or (adapters[0] if adapters else "")
            if active:
                idx = self.adapter_box.findData(active)
                if idx >= 0:
                    self.adapter_box.setCurrentIndex(idx)
        finally:
            self.adapter_box.blockSignals(False)

    def _selected_adapter(self) -> str:
        """The adapter the user picked, falling back to the active one."""
        data = self.adapter_box.currentData()
        if data:
            return data
        return getattr(self, "_adapter", "") or dm.active_adapter()

    # ── actions ───────────────────────────────────────────────────────────
    def _verify(self):
        t = lambda k: tr(self.main.lang, k)
        cur = dm.current_dns(self._selected_adapter())
        adapter = cur.get("adapter") or "—"
        v4 = ", ".join(cur["ipv4"]) or t("dns_dhcp")
        v6 = ", ".join(cur["ipv6"]) or "—"
        self.status_lbl.setText(
            f"🔌 {t('dns_adapter')}: <b>{adapter}</b><br>"
            f"IPv4: <b>{v4}</b><br>IPv6: <b>{v6}</b>")

    def _flush(self):
        t = lambda k: tr(self.main.lang, k)
        ok, msg = dm.flush_dns_cache()
        self.status_lbl.setText(("✅ " if ok else "❌ ") + msg)
        self._verify()

    def _reset(self):
        t = lambda k: tr(self.main.lang, k)
        if QMessageBox.question(self, t("app_title"),
                                t("dns_reset_confirm")) != QMessageBox.Yes:
            return
        self._worker = ApplyWorker(dm.reset_dns, (self._selected_adapter(),))
        self._worker.done.connect(self._applied)
        self._worker.start()

    def _apply_preset(self):
        t = lambda k: tr(self.main.lang, k)
        p = dm.DNS_PRESETS[self.preset_box.currentIndex()]
        if QMessageBox.question(
                self, t("app_title"),
                t("dns_apply_confirm").format(name=p["name"])) != QMessageBox.Yes:
            return
        self._worker = ApplyWorker(dm.set_dns,
                                   (self._selected_adapter(), p["ipv4"], p["ipv6"]))
        self._worker.done.connect(self._applied)
        self._worker.start()

    def _apply_custom(self):
        t = lambda k: tr(self.main.lang, k)
        v4 = [x.strip() for x in (self.v4_1.text(), self.v4_2.text()) if x.strip()]
        v6 = [x.strip() for x in (self.v6_1.text(), self.v6_2.text()) if x.strip()]
        if not v4 and not v6:
            QMessageBox.information(self, t("app_title"), t("form_incomplete"))
            return
        self._worker = ApplyWorker(dm.set_dns,
                                   (self._selected_adapter(), v4, v6))
        self._worker.done.connect(self._applied)
        self._worker.start()

    def _adapter_changed(self):
        self._adapter = self.adapter_box.currentData() or ""
        self._verify()

    def _applied(self, ok: bool, msg: str):
        t = lambda k: tr(self.main.lang, k)
        if not ok and "admin" in msg.lower() or "مدیر" in msg:
            QMessageBox.warning(self, t("app_title"), msg)
        self.status_lbl.setText(("✅ " if ok else "❌ ") + msg)
        self._verify()

    def _bench(self):
        t = lambda k: tr(self.main.lang, k)
        self.bench_status.setText("⏳ …")
        self._bench_worker = BenchWorker()
        self._bench_worker.done.connect(self._bench_done)
        self._bench_worker.start()

    def _bench_done(self, rows):
        t = lambda k: tr(self.main.lang, k)
        self.bench_table.setRowCount(0)
        for r in rows:
            from PySide6.QtWidgets import QTableWidgetItem
            row_i = self.bench_table.rowCount()
            self.bench_table.insertRow(row_i)
            ms = "—" if r["ms"] is None else f"{r['ms']:,.0f}"
            vals = [r["name"], r["ip"], ms, r["loss"]]
            for c, val in enumerate(vals):
                self.bench_table.setItem(row_i, c, QTableWidgetItem(str(val)))
        best = rows[0] if rows else None
        if best and best["ms"] is not None:
            self.bench_status.setText(
                f"🏆 {t('dns_best')}: {best['name']} ({best['ip']}) — {best['ms']} ms")
        else:
            self.bench_status.setText("❌ " + t("dns_bench_fail"))
