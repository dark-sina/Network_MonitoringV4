"""app4.tabs.tab_diag — parallel, streaming diagnostics tab (request #3).

Results stream into the report live as each probe completes (gateway,
DNS, handshake, TLS, loss/jitter, MTU, bottleneck) — the UI never blocks
waiting for the whole suite. Total run time ≈ the slowest probe (a few
seconds) instead of the old sequential 30–60 s chain.
"""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout,
    QWidget,
)

from app4 import diagnostics as diag
from app4.strings import tr
from app4.ui_common import card, row_card, scroll_page

# stable display order (completion order is nondeterministic)
_ORDER = {"gateway": 0, "dns": 1, "handshake": 2, "tls": 3,
          "loss": 4, "mtu": 5, "bottleneck": 6}


class DiagWorker(QThread):
    """Streams (check_id, result) pairs to the tab as probes complete."""
    item = Signal(str, dict)     # check_id, result
    done = Signal()

    def __init__(self, target: str, lang: str = "fa", parent=None):
        super().__init__(parent)
        self.target = target
        self.lang = lang
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        for cid, res in diag.run_all(self.target, lang=self.lang):
            if self._stop:
                break
            self.item.emit(cid, dict(res))
        self.done.emit()


class DiagTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: DiagWorker | None = None
        self._results: dict[str, dict] = {}
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        head, hl = row_card()
        self.target = QLineEdit("1.1.1.1")
        self.target.setPlaceholderText(t("diag_target"))
        run = QPushButton("🩺 " + t("diag_run"))
        run.setObjectName("Primary")
        run.clicked.connect(self._run)
        self.status = QLabel(t("diag_hint"))
        self.status.setObjectName("Muted")
        hl.addWidget(self.target, 1)
        hl.addWidget(run)
        v.addWidget(head)

        res, rl = card(t("diag_results"))
        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.setMinimumHeight(340)
        rl.addWidget(self.report)
        v.addWidget(res, 1)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── run / stream ──────────────────────────────────────────────────────
    def _run(self):
        t = lambda k: tr(self.main.lang, k)
        if self._worker and self._worker.isRunning():
            return
        target = self.target.text().strip() or "1.1.1.1"
        self._results = {}
        self.report.setPlainText("⏳ " + t("diag_running"))
        self.status.setText("⚡ " + t("diag_parallel_hint"))
        self._worker = DiagWorker(target, self.main.lang)
        self._worker.item.connect(self._on_item)
        self._worker.done.connect(self._done)
        self._worker.start()

    def _on_item(self, cid: str, res: dict):
        self._results[cid] = dict(res)
        self._render()
        self.status.setText(
            f"⚡ {len(self._results)}/{len(_ORDER)} "
            + tr(self.main.lang, "diag_parallel_hint"))

    def _done(self):
        t = lambda k: tr(self.main.lang, k)
        self.status.setText("✅ " + t("diag_done"))

    # ── report rendering ──────────────────────────────────────────────
    def _render(self):
        t = lambda k: tr(self.main.lang, k)
        lines: list[str] = []

        gw = self._results.get("gateway", {})
        lines.append("── 🚪 " + t("diag_gateway") + " ────────────")
        if gw.get("ok"):
            lines.append(
                f"{gw.get('gateway', '—')} — avg {gw.get('avg')} ms, "
                f"{t('diag_loss')}: {gw.get('loss_pct', 0)}%")
        else:
            lines.append("— " + (gw.get("detail") or ""))

        dns = self._results.get("dns", {})
        lines.append("")
        lines.append("── 🌐 DNS ────────────")
        if dns.get("ok"):
            for p in dns.get("per", []):
                lines.append(f"{p['host']} → {p.get('ip', '—')} "
                             f"({p.get('ms', '—')} ms)")
            lines.append(f"avg {dns.get('avg')} ms")
        else:
            lines.append("— " + (dns.get("detail") or ""))

        hs = self._results.get("handshake", {})
        lines.append("")
        lines.append("── 🤝 TCP " + t("diag_handshake") + " ────────────")
        if hs.get("per"):
            for r in hs["per"]:
                mark = "✅" if r.get("ok") else "❌"
                ms = r.get("ms")
                lines.append(f"{mark} port {r['port']}: "
                             + (f"{ms} ms" if ms is not None
                                else r.get("err", "failed")))
        else:
            lines.append("— " + (hs.get("detail") or ""))

        tls = self._results.get("tls", {})
        lines.append("")
        lines.append("── 🔐 TLS ────────────")
        lines.append(tls.get("detail") or "—")

        loss = self._results.get("loss", {})
        lines.append("")
        lines.append("── 📶 " + t("diag_profile") + " ────────────")
        if loss.get("ok"):
            lines.append(f"{t('diag_sent')}: {loss['sent']}  "
                         f"{t('diag_recv')}: {loss['recv']}  "
                         f"{t('diag_loss')}: {loss['loss_pct']}%")
            lines.append(f"min {loss['min']} | avg {loss['avg']} | "
                         f"max {loss['max']} ms")
            jr = loss.get("jitter") or 0
            badge = "✅" if jr < 8 else ("⚠️" if jr < 15 else "❌")
            lines.append(f"{t('diag_jitter')}: {jr} ms {badge}")
        else:
            lines.append(t("diag_no_reply"))

        mtu = self._results.get("mtu", {})
        lines.append("")
        lines.append("── 📦 MTU ────────────")
        lines.append((f"MTU: {mtu['mtu']} B  ({mtu['detail']})"
                      if mtu.get("ok")
                      else f"MTU: — ({mtu.get('detail', '…')})"))

        bottle = self._results.get("bottleneck", {})
        lines.append("")
        lines.append("── 🧭 " + t("diag_bottleneck") + " ────────────")
        lines.append(f"{bottle.get('verdict', '…')}  "
                     f"{bottle.get('detail', '')}")
        self.report.setPlainText("\n".join(lines))
