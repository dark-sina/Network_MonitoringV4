"""app4.tabs.tab_security — Windows security audit (v3.4.5 parity).

Same engine (collect_raw → evaluate_checks → compute_score from
netmon.tabs.security_audit) and the same auto-fix launcher (base64
encoded PowerShell, elevated when needed). Only the widgets are Qt.
"""
import base64
import subprocess

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QProgressBar, QPushButton, QScrollArea, QTextEdit, QVBoxLayout, QWidget,
)

from app4 import anomaly
from app4.strings import tr


class AnomalyWorker(QThread):
    done = Signal(list)

    def __init__(self, lang: str = "fa", parent=None):
        super().__init__(parent)
        self.lang = lang

    def run(self):
        self.done.emit(anomaly.run_audit(self.lang))


class FixWorker(QThread):
    done = Signal(bool, str)

    def __init__(self, kind: str, arg: str, parent=None):
        super().__init__(parent)
        self.kind, self.arg = kind, arg

    def run(self):
        try:
            ok, msg = anomaly.apply_fix(self.kind, self.arg)
        except Exception as exc:
            ok, msg = False, str(exc)
        self.done.emit(ok, msg)


class SecurityWorker(QThread):
    done = Signal(object, object)   # checks, score
    failed = Signal(str)

    def __init__(self, is_admin: bool, parent=None):
        super().__init__(parent)
        self.is_admin = is_admin

    def run(self):
        try:
            from netmon.tabs.security_audit import (
                collect_raw, evaluate_checks, compute_score)
            raw = collect_raw(timeout=120)
            checks = evaluate_checks(raw, self.is_admin)
            score = compute_score(checks)
            self.done.emit(checks, score)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


def _is_admin() -> bool:
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


class SecurityTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker: SecurityWorker | None = None
        self._checks: list | None = None
        self._score: dict | None = None
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        scroll.setWidget(inner)
        outer.addWidget(scroll)

        lay = QVBoxLayout(inner)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(12)

        # header
        head = QWidget(objectName="Card")
        hl = QHBoxLayout(head)
        self.btn = QPushButton("🔍 " + t("sec_scan"))
        self.btn.setObjectName("Primary")
        self.btn.setFixedHeight(36)
        self.btn.clicked.connect(self._scan)
        self.audit_btn = QPushButton("🛡 " + t("sec_audit"))
        self.audit_btn.setToolTip(t("sec_audit_tip"))
        self.audit_btn.clicked.connect(self._audit)
        copy_btn = QPushButton("📋 " + t("sec_copy"))
        copy_btn.clicked.connect(self._copy_report)
        save_btn = QPushButton("💾 " + t("sec_save"))
        save_btn.clicked.connect(self._save_report)
        hl.addWidget(self.btn)
        hl.addWidget(self.audit_btn)
        hl.addWidget(copy_btn)
        hl.addWidget(save_btn)
        hl.addStretch(1)
        lay.addWidget(head)

        # score card
        score_card = QWidget(objectName="Card")
        sv = QVBoxLayout(score_card)
        self.score_lbl = QLabel("—")
        self.score_lbl.setObjectName("Metric")
        self.score_bar = QProgressBar()
        self.score_bar.setRange(0, 100)
        self.score_sub = QLabel(t("sec_hint"))
        self.score_sub.setObjectName("Muted")
        self.score_sub.setWordWrap(True)
        sv.addWidget(self.score_lbl)
        sv.addWidget(self.score_bar)
        sv.addWidget(self.score_sub)
        lay.addWidget(score_card)

        self.results_lay = QVBoxLayout()
        self.results_lay.setSpacing(8)
        lay.addLayout(self.results_lay)
        lay.addStretch(1)

        self.report = QTextEdit()
        self.report.setReadOnly(True)
        self.report.hide()

    # ── anomaly audit (request #6) ───────────────────────────────────────
    def _audit(self):
        if getattr(self, "_audit_worker", None) and self._audit_worker.isRunning():
            return
        t = lambda k: tr(self.main.lang, k)
        self.score_sub.setText("⏳ " + t("sec_audit_running"))
        self._audit_worker = AnomalyWorker(self.main.lang)
        self._audit_worker.done.connect(self._audit_done)
        self._audit_worker.start()

    def _audit_done(self, findings):
        t = lambda k: tr(self.main.lang, k)
        self.score_sub.setText(
            f"🛡 {len(findings)} " + t("sec_audit_findings"))
        self._clear_findings()      # re-audit must replace, not stack, cards
        for f in findings:
            cardw = self._finding_card(f)
            self._finding_cards.append(cardw)
            self.results_lay.addWidget(cardw)

    def _clear_findings(self):
        for w in getattr(self, "_finding_cards", []):
            try:
                self.results_lay.removeWidget(w)
                w.deleteLater()
            except Exception:
                pass
        self._finding_cards = []

    def _finding_card(self, f: dict) -> QWidget:
        sev_color = {"high": "#F85149", "med": "#D97706",
                     "low": "#8B949E"}.get(f.get("severity"), "#8B949E")
        cardw = QWidget(objectName="Card")
        cardw.setStyleSheet(f"QWidget#Card {{ border-left: 3px solid {sev_color}; }}")
        v = QVBoxLayout(cardw)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(6)
        icon = {"high": "🚨", "med": "⚠️", "low": "ℹ️"}.get(
            f.get("severity"), "•")
        title = QLabel(f"{icon}  {f.get('title', '?')}")
        title.setObjectName("H2")
        title.setWordWrap(True)
        v.addWidget(title)
        detail = QLabel(f.get("detail", ""))
        detail.setWordWrap(True)
        v.addWidget(detail)
        mit = QLabel("🧭 " + f.get("mitigation", ""))
        mit.setWordWrap(True)
        mit.setObjectName("Muted")
        v.addWidget(mit)
        fix = f.get("fix")
        if fix:
            btn_row = QHBoxLayout()
            btn_row.addStretch(1)
            fix_btn = QPushButton("🔧 " + tr(self.main.lang, "sec_autofix"))
            fix_btn.setToolTip(tr(self.main.lang, "sec_autofix_tip"))
            fix_btn.clicked.connect(lambda _=False, ff=fix: self._run_anomaly_fix(ff))
            btn_row.addWidget(fix_btn)
            v.addLayout(btn_row)
        return cardw

    def _run_anomaly_fix(self, fix: tuple):
        t = lambda k: tr(self.main.lang, k)
        kind, arg = fix
        if QMessageBox.question(
                self, t("sec_fix_title"),
                t("sec_autofix_confirm").format(arg=arg)) != QMessageBox.Yes:
            return
        self._fix_worker = FixWorker(kind, arg)
        self._fix_worker.done.connect(self._anomaly_fix_done)
        self._fix_worker.start()

    def _anomaly_fix_done(self, ok: bool, msg: str):
        t = lambda k: tr(self.main.lang, k)
        if not ok and "admin" in msg.lower():
            QMessageBox.warning(self, t("app_title"), t("fw_admin_required"))
        self.score_sub.setText(("✅ " if ok else "❌ ") + msg[:120])
        if ok:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(1500, self._audit)

    # ── scan ──────────────────────────────────────────────────────────────
    def _scan(self):
        if self._worker and self._worker.isRunning():
            return
        t = lambda k: tr(self.main.lang, k)
        self.score_lbl.setText("…")
        self.score_sub.setText("⏳ " + t("sec_running"))
        self._clear_results()
        self._worker = SecurityWorker(_is_admin())
        self._worker.done.connect(self._done)
        self._worker.failed.connect(lambda e: self.score_sub.setText("❌ " + e))
        self._worker.start()

    def _clear_results(self):
        self._finding_cards = []
        while self.results_lay.count():
            item = self.results_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._checks = None
        self._score = None

    def _done(self, checks, score):
        t = lambda k: tr(self.main.lang, k)
        self._checks, self._score = checks, score
        total = int(score.get("score", 0))
        self.score_lbl.setText(f"{total} / 100")
        self.score_bar.setValue(total)
        self.score_sub.setText(
            f"✅ {len(checks)} " + tr(self.main.lang, "sec_checks_run"))
        for ch in checks:
            self.results_lay.addWidget(self._check_card(ch))

    def _check_card(self, chk: dict) -> QWidget:
        t = lambda k: tr(self.main.lang, k)
        ok = chk.get("ok", True)
        card = QWidget(objectName="Card")
        v = QVBoxLayout(card)
        v.setContentsMargins(14, 12, 14, 12)
        icon = "✅" if ok else ("⚠️" if not chk.get("fix_cmd") else "🛠️")
        title = QLabel(f"{icon}  {chk.get('name', '?')}")
        title.setObjectName("H2")
        v.addWidget(title)
        meta = QLabel(f"{chk.get('category', '')} — {chk.get('points', 0)} "
                      + t("sec_points"))
        meta.setObjectName("Muted")
        v.addWidget(meta)
        detail = chk.get("detail") or chk.get("why") or ""
        if detail:
            d = QLabel(str(detail))
            d.setWordWrap(True)
            v.addWidget(d)
        steps = chk.get("fix") or ""
        if steps and not ok:
            s = QLabel("🧭 " + str(steps))
            s.setWordWrap(True)
            v.addWidget(s)
            if chk.get("fix_cmd"):
                fix = QPushButton("🔧 " + t("sec_fix"))
                fix.clicked.connect(lambda _=False, c=dict(chk): self._run_fix(c))
                v.addWidget(fix)
        return card

    # ── auto-fix (identical launcher to v3) ───────────────────────────────
    def _run_fix(self, chk: dict):
        t = lambda k: tr(self.main.lang, k)
        cmd = chk.get("fix_cmd")
        if not cmd:
            return
        if QMessageBox.question(
                self, t("sec_fix_title"),
                f"{chk['name']}\n\n{chk.get('fix', '')}\n\n{t('sec_fix_confirm')}"
        ) != QMessageBox.Yes:
            return
        inner = (
            "Try {\n" + cmd + "\n"
            "  Write-Host ''\n  Write-Host 'انجام شد. برای اعمال کامل ممکن است ری‌استارت لازم باشد.' -ForegroundColor Green\n"
            "} Catch {\n  Write-Host $_ | Out-String -ForegroundColor Red\n"
            "}\nWrite-Host ''\nRead-Host 'برای بستن Enter بزنید'"
        )
        enc = base64.b64encode(inner.encode("utf-16-le")).decode("ascii")
        import os
        try:
            if os.name == "nt" and _is_admin():
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-EncodedCommand", enc],
                    creationflags=subprocess.CREATE_NEW_CONSOLE)
            elif os.name == "nt":
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-Command",
                     f"Start-Process powershell -Verb RunAs -ArgumentList "
                     f"'-NoProfile','-ExecutionPolicy','Bypass','-EncodedCommand','{enc}'"],
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                QMessageBox.information(self, t("sec_fix_title"), cmd)
                return
        except Exception as exc:
            QMessageBox.critical(self, t("sec_fix_title"), str(exc))
            return
        if QMessageBox.question(self, t("app_title"),
                                t("sec_rescan")) == QMessageBox.Yes:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(2500, self._scan)

    # ── report ────────────────────────────────────────────────────────────
    def _report_text(self) -> str:
        t = lambda k: tr(self.main.lang, k)
        if not self._checks or not self._score:
            return ""
        lines = [f"{t('app_title')} — {t('nav_security')} — "
                 f"{self._score.get('score', 0)}/100", ""]
        for ch in self._checks:
            icon = "✅" if ch.get("ok", True) else "⚠️"
            lines.append(f"{icon} {ch.get('name', '?')} "
                         f"({ch.get('category', '')}) — "
                         f"{ch.get('detail') or ch.get('why') or ''}")
            if ch.get("fix") and not ch.get("ok"):
                lines.append(f"   🧭 {ch['fix']}")
        return "\n".join(lines)

    def _copy_report(self):
        text = self._report_text()
        if text:
            QApplication.clipboard().setText(text)

    def _save_report(self):
        t = lambda k: tr(self.main.lang, k)
        text = self._report_text()
        if not text:
            return
        path, _ = QFileDialog.getSaveFileName(self, t("sec_save"),
                                              "security_report.txt",
                                              "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
